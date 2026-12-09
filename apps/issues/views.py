from django.db import IntegrityError, transaction
from django.db.models import Count, IntegerField, OuterRef, Subquery, Sum
from django.db.models.functions import Coalesce
from rest_framework import generics, permissions, status, views
from rest_framework.response import Response

from apps.games.models import Game
from apps.users.permissions import IsAdmin
from . import steam
from .models import Issue, GameSuggestion, TranslationDonation, TranslationRequest, TranslationVote
from .serializers import IssueSerializer, GameSuggestionSerializer

REQUESTS_PAGE_SIZE = 20
MIN_SEARCH_LENGTH = 2
VALID_STATUSES = {value for value, _ in TranslationRequest.STATUS_CHOICES}
MIN_DONATION_GOAL = 1000
MAX_DONATION_GOAL = 100_000_000


class IssueCreateView(generics.CreateAPIView):
    serializer_class = IssueSerializer
    permission_classes = [permissions.AllowAny]
    throttle_scope = 'feedback'


class SuggestionCreateView(generics.CreateAPIView):
    serializer_class = GameSuggestionSerializer
    permission_classes = [permissions.AllowAny]
    throttle_scope = 'feedback'


def site_games_by_steam_id():
    """Site games keyed by the Steam app ids in their store links."""
    games = {}
    for game in Game.objects.only('id', 'slug', 'title', 'subtitle_status', 'official_store_links'):
        for app_id in steam.steam_app_ids_of(game):
            games[app_id] = game
    return games


def game_summary(game):
    if not game:
        return None
    return {'slug': game.slug, 'title': game.title, 'subtitleStatus': game.subtitle_status}


def serialize_request(item, *, votes, has_voted, donated=0, rank=None, include_admin=False):
    goal = item.donation_goal or 0
    percent = min(100, round((donated * 100) / goal)) if goal > 0 else 0
    data = {
        'id': item.id,
        'steamAppId': item.steam_app_id,
        'title': item.title,
        'imageUrl': item.image_url,
        'status': item.status,
        'votes': votes,
        'hasVoted': has_voted,
        'donationGoal': goal,
        'donatedAmount': donated,
        'donationPercent': percent,
        'isFunded': bool(goal > 0 and donated >= goal),
        'rank': rank,
        'game': game_summary(item.game),
        'createdAt': item.created_at.isoformat(),
    }
    if include_admin:
        data['adminNote'] = item.admin_note
    return data


def serialize_donation(donation):
    return {
        'id': donation.id,
        'requestId': donation.request_id,
        'donorName': donation.donor_name or (donation.user.display_name if donation.user_id else '') or 'Anonim homiy',
        'donorEmail': donation.donor_email or (donation.user.email if donation.user_id else ''),
        'amount': donation.amount,
        'source': donation.source,
        'note': donation.note,
        'createdAt': donation.created_at.isoformat(),
    }


def donated_total_subquery():
    return Coalesce(
        Subquery(
            TranslationDonation.objects.filter(request=OuterRef('pk'))
            .values('request')
            .annotate(total=Sum('amount'))
            .values('total')[:1],
            output_field=IntegerField(),
        ),
        0,
    )


def donated_amount(item):
    return TranslationDonation.objects.filter(request=item).aggregate(total=Coalesce(Sum('amount'), 0))['total'] or 0


def sync_funded_status(item, total=None):
    """Automatically promote open requests to accepted when their donation goal is reached."""
    if total is None:
        total = donated_amount(item)
    if item.donation_goal > 0 and total >= item.donation_goal and item.status == TranslationRequest.STATUS_OPEN:
        item.status = TranslationRequest.STATUS_ACCEPTED
        item.save(update_fields=['status'])
    return total


def voted_request_ids(user, request_ids):
    if not user.is_authenticated:
        return set()
    return set(
        TranslationVote.objects.filter(user=user, request_id__in=request_ids).values_list('request_id', flat=True)
    )


def vote_count(item):
    return TranslationVote.objects.filter(request=item).count()


class TranslationRequestListView(views.APIView):
    """The public ranking, most voted first. `status` is active (open + accepted), one status, or all."""

    permission_classes = [permissions.AllowAny]

    def get(self, request):
        qs = TranslationRequest.objects.select_related('game').annotate(
            vote_total=Count('votes'),
            donated_total=donated_total_subquery(),
        )

        status_param = request.query_params.get('status', 'active')
        if status_param == 'active':
            qs = qs.filter(status__in=[TranslationRequest.STATUS_OPEN, TranslationRequest.STATUS_ACCEPTED])
        elif status_param in VALID_STATUSES:
            qs = qs.filter(status=status_param)
        elif status_param != 'all':
            return Response({'error': 'Noto‘g‘ri holat.'}, status=status.HTTP_400_BAD_REQUEST)

        search = request.query_params.get('search', '').strip()
        if search:
            qs = qs.filter(title__icontains=search)

        qs = qs.order_by('-vote_total', 'created_at', 'id')
        try:
            page = max(int(request.query_params.get('page', 1)), 1)
        except ValueError:
            page = 1
        offset = (page - 1) * REQUESTS_PAGE_SIZE
        count = qs.count()
        items = list(qs[offset:offset + REQUESTS_PAGE_SIZE])

        voted = voted_request_ids(request.user, [item.id for item in items])
        include_admin = bool(request.user.is_authenticated and request.user.is_admin)
        results = [
            serialize_request(
                item,
                votes=item.vote_total,
                has_voted=item.id in voted,
                donated=item.donated_total,
                # A position in a filtered list is not the game's place in the ranking.
                rank=None if search else offset + index + 1,
                include_admin=include_admin,
            )
            for index, item in enumerate(items)
        ]
        return Response({
            'count': count,
            'page': page,
            'pageSize': REQUESTS_PAGE_SIZE,
            'hasMore': offset + len(items) < count,
            'results': results,
        })


class SteamGameSearchView(views.APIView):
    """Steam search, with each result marked as already on the site, already requested, or new."""

    permission_classes = [permissions.AllowAny]
    throttle_scope = 'steam_search'

    def get(self, request):
        query = request.query_params.get('q', '').strip()
        if len(query) < MIN_SEARCH_LENGTH:
            return Response({'results': []})
        try:
            found = steam.search_games(query[:100])
        except steam.SteamUnavailable:
            return Response(
                {'error': 'Steam qidiruvi hozir javob bermayapti. Birozdan keyin qayta urinib ko‘ring.'},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )

        app_ids = [item['steamAppId'] for item in found]
        site_games = site_games_by_steam_id()
        requests_by_app = {
            item.steam_app_id: item
            for item in TranslationRequest.objects.filter(steam_app_id__in=app_ids)
            .select_related('game')
            .annotate(vote_total=Count('votes'), donated_total=donated_total_subquery())
        }
        voted = voted_request_ids(request.user, [item.id for item in requests_by_app.values()])

        results = []
        for item in found:
            existing = requests_by_app.get(item['steamAppId'])
            results.append({
                **item,
                'siteGame': game_summary(site_games.get(item['steamAppId'])),
                'request': serialize_request(
                    existing,
                    votes=existing.vote_total,
                    has_voted=existing.id in voted,
                    donated=existing.donated_total,
                ) if existing else None,
            })
        return Response({'results': results})


class TranslationVoteView(views.APIView):
    """POST votes for a Steam game, creating its request on the first vote."""

    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        try:
            app_id = int(request.data.get('steamAppId'))
            if app_id <= 0:
                raise ValueError
        except (TypeError, ValueError):
            return Response({'error': 'Steam ID noto‘g‘ri.'}, status=status.HTTP_400_BAD_REQUEST)

        site_game = site_games_by_steam_id().get(app_id)
        if site_game:
            return Response(
                {'error': 'Bu o‘yin saytda allaqachon bor.', 'game': game_summary(site_game)},
                status=status.HTTP_400_BAD_REQUEST,
            )

        item = TranslationRequest.objects.select_related('game').filter(steam_app_id=app_id).first()
        if item is None:
            try:
                details = steam.get_game(app_id)
            except steam.SteamUnavailable:
                return Response(
                    {'error': 'Steam hozir javob bermayapti. Birozdan keyin qayta urinib ko‘ring.'},
                    status=status.HTTP_503_SERVICE_UNAVAILABLE,
                )
            if details is None:
                return Response({'error': 'Steam’da bunday o‘yin topilmadi.'}, status=status.HTTP_400_BAD_REQUEST)
            # Two first votes for the same game can arrive at the same moment.
            item, _ = TranslationRequest.objects.get_or_create(
                steam_app_id=app_id,
                defaults={'title': details['title'], 'image_url': details['imageUrl'], 'created_by': request.user},
            )
        elif item.status in (TranslationRequest.STATUS_REJECTED, TranslationRequest.STATUS_DONE):
            return Response({'error': 'Bu o‘yin uchun ovoz berish yopilgan.'}, status=status.HTTP_400_BAD_REQUEST)

        try:
            with transaction.atomic():
                _, created = TranslationVote.objects.get_or_create(request=item, user=request.user)
        except IntegrityError:
            created = False

        return Response(
            serialize_request(item, votes=vote_count(item), has_voted=True, donated=donated_amount(item)),
            status=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
        )


class TranslationUnvoteView(views.APIView):
    """DELETE takes the user's vote back. An open request left with no votes or donations disappears."""

    permission_classes = [permissions.IsAuthenticated]

    def delete(self, request, pk):
        item = TranslationRequest.objects.select_related('game').filter(pk=pk).first()
        if item is None:
            return Response({'error': 'Taklif topilmadi.'}, status=status.HTTP_404_NOT_FOUND)

        TranslationVote.objects.filter(request=item, user=request.user).delete()
        votes = vote_count(item)
        donated = donated_amount(item)
        if votes == 0 and donated == 0 and item.status == TranslationRequest.STATUS_OPEN:
            item.delete()
            return Response({'deleted': True, 'request': None})
        return Response({
            'deleted': False,
            'request': serialize_request(item, votes=votes, has_voted=False, donated=donated),
        })


class AdminTranslationRequestView(views.APIView):
    """PATCH status, linked game, donation goal and note; DELETE removes the request with its votes."""

    permission_classes = [IsAdmin]

    def patch(self, request, pk):
        item = TranslationRequest.objects.select_related('game').filter(pk=pk).first()
        if item is None:
            return Response({'error': 'Taklif topilmadi.'}, status=status.HTTP_404_NOT_FOUND)

        update_fields = []
        if 'status' in request.data:
            if request.data['status'] not in VALID_STATUSES:
                return Response({'error': 'Noto‘g‘ri holat.'}, status=status.HTTP_400_BAD_REQUEST)
            item.status = request.data['status']
            update_fields.append('status')
        if 'gameSlug' in request.data:
            slug = request.data['gameSlug']
            if slug:
                game = Game.objects.filter(slug=slug).first()
                if game is None:
                    return Response({'error': 'Bunday o‘yin saytda yo‘q.'}, status=status.HTTP_400_BAD_REQUEST)
                item.game = game
            else:
                item.game = None
            update_fields.append('game')
        if 'donationGoal' in request.data:
            try:
                goal = int(request.data['donationGoal'])
                if goal < MIN_DONATION_GOAL or goal > MAX_DONATION_GOAL:
                    raise ValueError
            except (TypeError, ValueError):
                return Response(
                    {'error': f'Donat limiti {MIN_DONATION_GOAL:,} dan {MAX_DONATION_GOAL:,} so‘mgacha bo‘lishi kerak.'},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            item.donation_goal = goal
            update_fields.append('donation_goal')
        if 'adminNote' in request.data:
            item.admin_note = str(request.data['adminNote'] or '')
            update_fields.append('admin_note')

        if update_fields:
            item.save(update_fields=update_fields)

        total_donated = donated_amount(item)
        if 'donationGoal' in request.data and 'status' not in request.data:
            sync_funded_status(item, total_donated)

        return Response(
            serialize_request(
                item,
                votes=vote_count(item),
                has_voted=False,
                donated=total_donated,
                include_admin=True,
            )
        )

    def delete(self, request, pk):
        deleted, _ = TranslationRequest.objects.filter(pk=pk).delete()
        if not deleted:
            return Response({'error': 'Taklif topilmadi.'}, status=status.HTTP_404_NOT_FOUND)
        return Response(status=status.HTTP_204_NO_CONTENT)


class AdminTranslationDonationListCreateView(views.APIView):
    """GET donations for a request; POST adds an external/manual donation from admin panel."""

    permission_classes = [IsAdmin]

    def get(self, request, pk):
        item = TranslationRequest.objects.filter(pk=pk).first()
        if item is None:
            return Response({'error': 'Taklif topilmadi.'}, status=status.HTTP_404_NOT_FOUND)
        donations = TranslationDonation.objects.select_related('user').filter(request=item).order_by('-created_at')
        return Response({
            'donations': [serialize_donation(d) for d in donations],
            'donatedAmount': donated_amount(item),
            'donationGoal': item.donation_goal,
        })

    def post(self, request, pk):
        with transaction.atomic():
            # Do not select_related the nullable `game` FK inside select_for_update():
            # PostgreSQL rejects FOR UPDATE on the nullable side of a LEFT OUTER JOIN.
            item = TranslationRequest.objects.select_for_update().filter(pk=pk).first()
            if item is None:
                return Response({'error': 'Taklif topilmadi.'}, status=status.HTTP_404_NOT_FOUND)

            try:
                amount = int(request.data.get('amount'))
                if amount < 1000 or amount > MAX_DONATION_GOAL:
                    raise ValueError
            except (TypeError, ValueError):
                return Response(
                    {'error': 'Donat summasi kamida 1 000 so‘m bo‘lishi kerak.'},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            donor_name = str(request.data.get('donorName') or '').strip()[:120]
            note = str(request.data.get('note') or '').strip()[:255] or 'Admin orqali qo‘shilgan donat'

            donation = TranslationDonation.objects.create(
                request=item,
                donor_name=donor_name or 'Tashqi homiy',
                amount=amount,
                source=TranslationDonation.SOURCE_MANUAL,
                note=note,
            )
            total_donated = sync_funded_status(item)

        return Response({
            'donation': serialize_donation(donation),
            'request': serialize_request(
                item,
                votes=vote_count(item),
                has_voted=False,
                donated=total_donated,
                include_admin=True,
            ),
        }, status=status.HTTP_201_CREATED)


class AdminTranslationDonationDeleteView(views.APIView):
    """DELETE removes a donation entry and returns the updated request totals."""

    permission_classes = [IsAdmin]

    def delete(self, request, donation_id):
        with transaction.atomic():
            donation = TranslationDonation.objects.select_related('request', 'request__game').filter(pk=donation_id).first()
            if donation is None:
                return Response({'error': 'Donat topilmadi.'}, status=status.HTTP_404_NOT_FOUND)
            item = donation.request
            donation.delete()
            total_donated = donated_amount(item)

        return Response({
            'request': serialize_request(
                item,
                votes=vote_count(item),
                has_voted=False,
                donated=total_donated,
                include_admin=True,
            ),
        })
