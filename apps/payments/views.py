import hashlib
import hmac
import secrets
import string
import urllib.parse
from decimal import Decimal, InvalidOperation
from django.conf import settings
from django.db import transaction
from django.utils import timezone
from rest_framework import views, status, permissions
from rest_framework.response import Response

from apps.games.models import Game
from apps.issues import steam
from apps.issues.models import TranslationDonation, TranslationRequest
from apps.issues.views import site_games_by_steam_id, sync_funded_status
from apps.licenses.models import License
from .models import Order, Gift
from .serializers import OrderSerializer, GiftSerializer, PublicGiftSerializer

MIN_DONATION_AMOUNT = 1000
MAX_DONATION_AMOUNT = 50_000_000

ORDER_ID_ALPHABET = string.ascii_uppercase + string.digits
ORDER_ID_LENGTH = 20
GIFT_CODE_ALPHABET = 'ABCDEFGHJKLMNPQRSTUVWXYZ23456789'
MAX_CLICK_INT = 2_147_483_647


def generate_gift_code():
    """Human-readable unique gift code like SG-8K4M-9P2X (~1.1 trillion combinations)."""
    for _ in range(10):
        part1 = ''.join(secrets.choice(GIFT_CODE_ALPHABET) for _ in range(4))
        part2 = ''.join(secrets.choice(GIFT_CODE_ALPHABET) for _ in range(4))
        code = f"SG-{part1}-{part2}"
        if not Gift.objects.filter(code=code).exists():
            return code
    return f"SG-{secrets.token_hex(4).upper()}"


def click_price(game, edition='subtitle'):
    """Price in so'm with the same precedence as the site, or None when free."""
    if edition == 'dubbing':
        val = game.dubbing_price or ''
        digits = ''.join(c for c in val if c.isdigit())
        if digits and int(digits) > 0:
            return int(digits)
        return 15000 if game.is_dubbing_paid else None

    for value in (game.subtitle_price, game.price):
        digits = ''.join(c for c in (value or '') if c.isdigit())
        if digits and int(digits) > 0:
            return int(digits)
    return 15000 if game.is_paid else None


def generate_order_id():
    """Random id sent to Click as merchant_trans_id; it carries no user or game data."""
    return ''.join(secrets.choice(ORDER_ID_ALPHABET) for _ in range(ORDER_ID_LENGTH))


class CreateOrderView(views.APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        raw_game_id = request.data.get('gameId') or request.data.get('gameSlug')
        req_edition = request.data.get('edition')
        is_gift = bool(request.data.get('isGift', False))
        gift_recipient_name = str(request.data.get('giftRecipientName') or '').strip()[:100]
        gift_message = str(request.data.get('giftMessage') or '').strip()[:300]

        edition = 'dubbing' if (req_edition == 'dubbing' or str(raw_game_id).endswith('__dub')) else 'subtitle'
        lookup_id = str(raw_game_id)[:-5] if str(raw_game_id).endswith('__dub') else str(raw_game_id)
        target_user = request.user

        game = Game.objects.filter(id=lookup_id).first() or Game.objects.filter(slug=lookup_id).first()
        if not game:
            return Response({'error': 'O‘yin topilmadi.'}, status=status.HTTP_404_NOT_FOUND)

        if not settings.CLICK_SERVICE_ID or not settings.CLICK_MERCHANT_ID:
            return Response({'error': 'Click to‘lovi hozircha sozlanmagan.'}, status=status.HTTP_503_SERVICE_UNAVAILABLE)

        if not is_gift and License.objects.filter(user=target_user, game=game, edition=edition, status='active').exists():
            return Response({'error': 'Bu paket uchun sizda faol litsenziya bor.'}, status=status.HTTP_409_CONFLICT)

        # The price always comes from the game record, never from the client.
        amount = click_price(game, edition=edition)
        if amount is None:
            return Response({'error': 'Bu paket bepul, to‘lov talab qilinmaydi.'}, status=status.HTTP_400_BAD_REQUEST)

        # Gift orders always get a fresh order_id so a user can buy multiple gifts for the same game.
        if is_gift:
            order_id = generate_order_id()
        else:
            # Retrying a checkout keeps its unpaid order. Orders in the old {user}__{slug} format are left alone.
            existing_order = Order.objects.filter(
                user=target_user, game=game, edition=edition, is_gift=False
            ).exclude(status='paid').exclude(
                order_id__contains='__'
            ).order_by('-created_at').first()
            order_id = existing_order.order_id if existing_order else generate_order_id()

        order, _ = Order.objects.update_or_create(
            order_id=order_id,
            defaults={
                'user': target_user,
                'game': game,
                'edition': edition,
                'user_email': target_user.email,
                'game_title': f"{game.title} (Dublyaj)" if edition == 'dubbing' else game.title,
                'game_slug': game.slug,
                'amount': amount,
                'currency': 'UZS',
                'status': 'pending',
                'payment_provider': 'click',
                'is_gift': is_gift,
                'gift_recipient_name': gift_recipient_name if is_gift else '',
                'gift_message': gift_message if is_gift else '',
            }
        )

        if is_gift:
            return_url = f"https://subgame.uz/gifts?payment=success&orderId={order_id}"
        else:
            return_url = f"https://subgame.uz/games/{game.slug}?payment=success&orderId={order_id}"
        click_url = (
            f"https://my.click.uz/services/pay?"
            f"service_id={settings.CLICK_SERVICE_ID}&"
            f"merchant_id={settings.CLICK_MERCHANT_ID}&"
            f"amount={amount}&"
            f"transaction_param={order_id}&"
            f"return_url={urllib.parse.quote(return_url)}"
        )

        return Response({
            'orderId': order.order_id,
            'amount': amount,
            'clickUrl': click_url,
            'isSandbox': False
        })


class CreateDonationOrderView(views.APIView):
    """Creates a Click checkout order to donate toward a game's translation goal."""
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        if not settings.CLICK_SERVICE_ID or not settings.CLICK_MERCHANT_ID:
            return Response({'error': 'Click to‘lovi hozircha sozlanmagan.'}, status=status.HTTP_503_SERVICE_UNAVAILABLE)

        try:
            amount = int(request.data.get('amount'))
            if amount < MIN_DONATION_AMOUNT or amount > MAX_DONATION_AMOUNT:
                raise ValueError
        except (TypeError, ValueError):
            return Response(
                {'error': f'Donat summasi {MIN_DONATION_AMOUNT:,} dan {MAX_DONATION_AMOUNT:,} so‘mgacha bo‘lishi kerak.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        request_id = request.data.get('requestId')
        steam_app_id = request.data.get('steamAppId')
        tr_req = None

        if request_id is not None:
            tr_req = TranslationRequest.objects.select_related('game').filter(pk=request_id).first()
            if not tr_req:
                return Response({'error': 'O‘yin taklifi topilmadi.'}, status=status.HTTP_404_NOT_FOUND)
        elif steam_app_id is not None:
            try:
                app_id = int(steam_app_id)
                if app_id <= 0:
                    raise ValueError
            except (TypeError, ValueError):
                return Response({'error': 'Steam ID noto‘g‘ri.'}, status=status.HTTP_400_BAD_REQUEST)

            if site_games_by_steam_id().get(app_id):
                return Response({'error': 'Bu o‘yin saytda allaqachon bor.'}, status=status.HTTP_400_BAD_REQUEST)

            tr_req = TranslationRequest.objects.select_related('game').filter(steam_app_id=app_id).first()
            if tr_req is None:
                try:
                    details = steam.get_game(app_id)
                except steam.SteamUnavailable:
                    return Response(
                        {'error': 'Steam hozir javob bermayapti. Birozdan keyin qayta urinib ko‘ring.'},
                        status=status.HTTP_503_SERVICE_UNAVAILABLE,
                    )
                if details is None:
                    return Response({'error': 'Steam’da bunday o‘yin topilmadi.'}, status=status.HTTP_400_BAD_REQUEST)
                tr_req, _ = TranslationRequest.objects.get_or_create(
                    steam_app_id=app_id,
                    defaults={'title': details['title'], 'image_url': details['imageUrl'], 'created_by': request.user},
                )
        else:
            return Response({'error': 'O‘yin tanlanmagan.'}, status=status.HTTP_400_BAD_REQUEST)

        if tr_req.status in (TranslationRequest.STATUS_DONE, TranslationRequest.STATUS_REJECTED):
            return Response({'error': 'Bu o‘yin uchun donat yig‘ish yopilgan.'}, status=status.HTTP_400_BAD_REQUEST)

        order_id = generate_order_id()
        order = Order.objects.create(
            order_id=order_id,
            user=request.user,
            game=None,
            translation_request=tr_req,
            is_donation=True,
            edition='donation',
            user_email=request.user.email,
            game_title=f"Donat: {tr_req.title}"[:255],
            game_slug=f"steam-{tr_req.steam_app_id}"[:120],
            amount=amount,
            currency='UZS',
            status='pending',
            payment_provider='click',
        )

        return_url = f"https://subgame.uz/suggestions?donation=success&orderId={order_id}&requestId={tr_req.id}"
        click_url = (
            f"https://my.click.uz/services/pay?"
            f"service_id={settings.CLICK_SERVICE_ID}&"
            f"merchant_id={settings.CLICK_MERCHANT_ID}&"
            f"amount={amount}&"
            f"transaction_param={order_id}&"
            f"return_url={urllib.parse.quote(return_url)}"
        )

        return Response({
            'orderId': order.order_id,
            'requestId': tr_req.id,
            'amount': amount,
            'clickUrl': click_url,
            'isSandbox': False,
        })


class AdminOrderListView(views.APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        if not request.user.is_admin:
            return Response({'error': 'Ruxsat berilmagan.'}, status=status.HTTP_403_FORBIDDEN)
        return Response(OrderSerializer(Order.objects.all(), many=True).data)


class ClickWebhookView(views.APIView):
    """
    Official Click Merchant Webhook
    Handles Action 0 (Prepare) and Action 1 (Complete)
    """
    permission_classes = [permissions.AllowAny]

    def post(self, request):
        data = request.data
        click_trans_id = str(data.get('click_trans_id', ''))
        service_id = str(data.get('service_id', ''))
        click_paydoc_id = str(data.get('click_paydoc_id', ''))
        merchant_trans_id = str(data.get('merchant_trans_id', ''))
        try:
            amount = Decimal(str(data.get('amount', '')))
            action = int(data.get('action', -1))
            error = int(data.get('error', 0))
        except (TypeError, ValueError, InvalidOperation):
            return Response({'error': -8, 'error_note': 'Error in request from click'}, status=status.HTTP_200_OK)
        if action == -1:
            if request.path.rstrip('/').endswith('prepare'):
                action = 0
            elif request.path.rstrip('/').endswith('complete'):
                action = 1
        error_note = str(data.get('error_note', ''))
        sign_time = str(data.get('sign_time', ''))
        sign_string = str(data.get('sign_string', '')).lower()
        merchant_prepare_id = str(data.get('merchant_prepare_id', ''))

        # 1. Service ID & Signature Verification
        secret = settings.CLICK_SECRET_KEY
        configured_service_id = str(settings.CLICK_SERVICE_ID or '').strip()
        if not secret or (configured_service_id and service_id != configured_service_id):
            return Response({'error': -1, 'error_note': 'SIGN CHECK FAILED!'}, status=status.HTTP_200_OK)

        raw_amt_str = str(data.get('amount', ''))
        if action == 0:
            expected_sign = hashlib.md5(
                f"{click_trans_id}{service_id}{secret}{merchant_trans_id}{raw_amt_str}{action}{sign_time}".encode('utf-8')
            ).hexdigest().lower()
        else:
            expected_sign = hashlib.md5(
                f"{click_trans_id}{service_id}{secret}{merchant_trans_id}{merchant_prepare_id}{raw_amt_str}{action}{sign_time}".encode('utf-8')
            ).hexdigest().lower()

        if not hmac.compare_digest(sign_string, expected_sign):
            return Response({'error': -1, 'error_note': 'SIGN CHECK FAILED!'}, status=status.HTTP_200_OK)

        # 2. Find Order inside an atomic row lock to prevent concurrent Prepare/Complete races.
        with transaction.atomic():
            order = Order.objects.select_for_update().filter(order_id=merchant_trans_id).first()

            if not order:
                return Response({'error': -5, 'error_note': 'User or Order does not exist'}, status=status.HTTP_200_OK)

            if amount != Decimal(order.amount):
                return Response({'error': -2, 'error_note': 'Incorrect parameter amount'}, status=status.HTTP_200_OK)

            # 3. Action 0: PREPARE
            if action == 0:
                if order.status == 'paid':
                    return Response({'error': -4, 'error_note': 'Already paid'}, status=status.HTTP_200_OK)

                order.status = 'prepared'
                order.click_trans_id = click_trans_id
                order.click_paydoc_id = click_paydoc_id
                order.click_prepare_id = order.click_prepare_id or secrets.randbelow(MAX_CLICK_INT) + 1
                order.save(update_fields=['status', 'click_trans_id', 'click_paydoc_id', 'click_prepare_id', 'updated_at'])

                return Response({
                    'click_trans_id': int(click_trans_id) if click_trans_id.isdigit() else click_trans_id,
                    'merchant_trans_id': merchant_trans_id,
                    'merchant_prepare_id': order.click_prepare_id,
                    'error': 0,
                    'error_note': 'Success'
                }, status=status.HTTP_200_OK)

            # 4. Action 1: COMPLETE
            if action == 1:
                if order.status == 'paid':
                    # A retry of the completed transaction must not fail; anything else is a second payment.
                    if order.click_trans_id != click_trans_id:
                        return Response({'error': -4, 'error_note': 'Already paid'}, status=status.HTTP_200_OK)
                    return Response({
                        'click_trans_id': int(click_trans_id) if click_trans_id.isdigit() else click_trans_id,
                        'merchant_trans_id': merchant_trans_id,
                        'merchant_confirm_id': order.click_prepare_id,
                        'error': 0,
                        'error_note': 'Success'
                    }, status=status.HTTP_200_OK)

                if str(order.click_prepare_id) != merchant_prepare_id:
                    return Response({'error': -6, 'error_note': 'Transaction does not exist'}, status=status.HTTP_200_OK)

                if order.status == 'cancelled':
                    return Response({'error': -9, 'error_note': 'Transaction cancelled'}, status=status.HTTP_200_OK)

                if error < 0:
                    order.status = 'cancelled'
                    order.error_note = error_note
                    order.save(update_fields=['status', 'error_note', 'updated_at'])
                    return Response({'error': -9, 'error_note': 'Transaction cancelled'}, status=status.HTTP_200_OK)

                order.status = 'paid'
                order.paid_amount = int(amount)
                order.click_trans_id = click_trans_id
                order.click_paydoc_id = click_paydoc_id
                order.paid_at = timezone.now()
                order.save(update_fields=[
                    'status', 'paid_amount', 'click_trans_id', 'click_paydoc_id', 'paid_at', 'updated_at',
                ])

                if order.is_donation and order.translation_request_id:
                    tr_req = TranslationRequest.objects.select_for_update().filter(pk=order.translation_request_id).first()
                    if tr_req:
                        TranslationDonation.objects.get_or_create(
                            order=order,
                            defaults={
                                'request': tr_req,
                                'user': order.user,
                                'donor_name': order.user.display_name or order.user.email.split('@')[0],
                                'donor_email': order.user.email,
                                'amount': int(amount),
                                'source': TranslationDonation.SOURCE_CLICK,
                                'note': 'Click orqali donat',
                            }
                        )
                        sync_funded_status(tr_req)
                elif order.is_gift:
                    # Create a claimable gift voucher instead of binding the license to the buyer
                    Gift.objects.get_or_create(
                        order=order,
                        defaults={
                            'code': generate_gift_code(),
                            'sender': order.user,
                            'sender_name': order.user.display_name or order.user.email.split('@')[0],
                            'sender_email': order.user.email,
                            'recipient_name': order.gift_recipient_name,
                            'message': order.gift_message,
                            'game': order.game,
                            'game_title': order.game_title,
                            'game_slug': order.game.slug,
                            'edition': getattr(order, 'edition', 'subtitle'),
                            'status': 'active',
                        }
                    )
                else:
                    # Automatically grant or update license!
                    # If dubbing was purchased, also grant the subtitle license automatically.
                    editions_to_grant = ['dubbing', 'subtitle'] if getattr(order, 'edition', 'subtitle') == 'dubbing' else ['subtitle']
                    for ed in editions_to_grant:
                        existing_license = License.objects.filter(user=order.user, game=order.game, edition=ed).first()
                        default_id = f"{order.user.id}_{order.game.id}__dub" if ed == 'dubbing' else f"{order.user.id}_{order.game.id}"
                        license_id = existing_license.id if existing_license else default_id
                        License.objects.update_or_create(
                            id=license_id,
                            defaults={
                                'user': order.user,
                                'game': order.game,
                                'edition': ed,
                                'user_email': order.user.email,
                                'user_name': order.user.display_name,
                                'user_photo': order.user.photo_url,
                                'game_title': f"{order.game.title} (Dublyaj)" if ed == 'dubbing' else order.game.title,
                                'game_slug': order.game.slug,
                                'status': 'active',
                                'payment_provider': 'click',
                                'payment_ref': click_trans_id,
                                'paid_amount': int(amount) if ed == getattr(order, 'edition', 'subtitle') else 0,
                            }
                        )

                return Response({
                    'click_trans_id': int(click_trans_id) if click_trans_id.isdigit() else click_trans_id,
                    'merchant_trans_id': merchant_trans_id,
                    'merchant_confirm_id': order.click_prepare_id,
                    'error': 0,
                    'error_note': 'Success'
                }, status=status.HTTP_200_OK)

        return Response({'error': -3, 'error_note': 'Action not found'}, status=status.HTTP_200_OK)


class MyGiftsListView(views.APIView):
    """Returns gifts purchased by the authenticated user."""
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        gifts = Gift.objects.select_related('game', 'order').filter(sender=request.user).order_by('-created_at')
        return Response(GiftSerializer(gifts, many=True).data)


class GiftDetailView(views.APIView):
    """Public preview of a gift voucher by code."""
    permission_classes = [permissions.AllowAny]

    def get(self, request, code):
        normalized = str(code or '').strip().upper()
        gift = Gift.objects.select_related('game').filter(code=normalized).first()
        if not gift:
            return Response({'error': 'Sovg‘a kodi topilmadi.'}, status=status.HTTP_404_NOT_FOUND)
        return Response(PublicGiftSerializer(gift, context={'request': request}).data)


class ClaimGiftView(views.APIView):
    """Atomically claims a gift code and binds the game license(s) to the authenticated user."""
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, code):
        normalized = str(code or '').strip().upper()
        recipient = request.user

        with transaction.atomic():
            gift = Gift.objects.select_for_update().select_related('game', 'order').filter(code=normalized).first()
            if not gift:
                return Response({'error': 'Sovg‘a kodi topilmadi.'}, status=status.HTTP_404_NOT_FOUND)

            if gift.status == 'claimed':
                if gift.claimed_by_id == recipient.id:
                    return Response(
                        {'error': 'Siz bu sovg‘ani allaqachon qabul qilgansiz.'},
                        status=status.HTTP_409_CONFLICT
                    )
                return Response(
                    {'error': 'Bu sovg‘a allaqachon boshqa foydalanuvchi tomonidan qabul qilingan.'},
                    status=status.HTTP_409_CONFLICT
                )

            if gift.status != 'active':
                return Response({'error': 'Bu sovg‘a kodi faol emas.'}, status=status.HTTP_400_BAD_REQUEST)

            if License.objects.filter(user=recipient, game=gift.game, edition=gift.edition, status='active').exists():
                return Response(
                    {'error': 'Sizda bu o‘yin litsenziyasi allaqachon mavjud. Sovg‘a saqlanib qoldi — uni boshqa do‘stingizga ulashishingiz mumkin!'},
                    status=status.HTTP_409_CONFLICT
                )

            editions_to_grant = ['dubbing', 'subtitle'] if gift.edition == 'dubbing' else ['subtitle']
            paid_amt = gift.order.paid_amount if gift.order_id else 0

            for ed in editions_to_grant:
                existing_license = License.objects.filter(user=recipient, game=gift.game, edition=ed).first()
                default_id = f"{recipient.id}_{gift.game.id}__dub" if ed == 'dubbing' else f"{recipient.id}_{gift.game.id}"
                license_id = existing_license.id if existing_license else default_id
                License.objects.update_or_create(
                    id=license_id,
                    defaults={
                        'user': recipient,
                        'game': gift.game,
                        'edition': ed,
                        'user_email': recipient.email,
                        'user_name': recipient.display_name,
                        'user_photo': recipient.photo_url,
                        'game_title': f"{gift.game.title} (Dublyaj)" if ed == 'dubbing' else gift.game.title,
                        'game_slug': gift.game.slug,
                        'status': 'active',
                        'payment_provider': 'gift',
                        'payment_ref': gift.code,
                        'paid_amount': paid_amt if ed == gift.edition else 0,
                        'granted_by': f"gift:{gift.sender_email}",
                    }
                )

            gift.status = 'claimed'
            gift.claimed_by = recipient
            gift.claimed_by_email = recipient.email
            gift.claimed_by_name = recipient.display_name or recipient.email.split('@')[0]
            gift.claimed_at = timezone.now()
            gift.save(update_fields=['status', 'claimed_by', 'claimed_by_email', 'claimed_by_name', 'claimed_at'])

        return Response({
            'success': True,
            'message': f"{gift.game_title} litsenziyasi hisobingizga muvaffaqiyatli biriktirildi!",
            'gift': PublicGiftSerializer(gift, context={'request': request}).data,
        })
