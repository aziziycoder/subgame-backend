import os
import uuid
from pathlib import Path

from django.conf import settings
from django.core.files.storage import FileSystemStorage, default_storage
from django.db.models import Q
from django.http import FileResponse, HttpResponse, HttpResponseRedirect
from django.utils.text import get_valid_filename
from rest_framework import generics, permissions, status, views
from rest_framework.exceptions import NotFound
from rest_framework.parsers import MultiPartParser
from rest_framework.response import Response
from apps.licenses.models import License
from apps.users.permissions import IsAdmin
from .models import Game, Slider
from .serializers import GameSerializer, SliderSerializer


def _get_user_licensed_editions(user) -> set:
    if not user or not user.is_authenticated or getattr(user, 'is_admin', False):
        return set()
    return set(
        License.objects.filter(user=user, status='active').values_list('game_id', 'edition')
    )


class GameListView(generics.ListAPIView):
    serializer_class = GameSerializer
    permission_classes = [permissions.AllowAny]
    pagination_class = None  # Return all for catalog filtering or provide custom

    def get_serializer_context(self):
        context = super().get_serializer_context()
        context['licensed_editions'] = _get_user_licensed_editions(self.request.user)
        return context

    def get_queryset(self):
        qs = Game.objects.prefetch_related('variants').all().order_by('-created_at', 'title')
        genre = self.request.query_params.get('genre')
        search = self.request.query_params.get('search')
        status_filter = self.request.query_params.get('status')

        if genre and genre != 'Barchasi':
            qs = qs.filter(genres__icontains=genre)
        if status_filter and status_filter != 'Barchasi':
            qs = qs.filter(subtitle_status=status_filter)
        if search:
            qs = qs.filter(
                Q(title__icontains=search) |
                Q(developer__icontains=search) |
                Q(short_description__icontains=search)
            )
        return qs


class GameDetailView(generics.RetrieveAPIView):
    serializer_class = GameSerializer
    permission_classes = [permissions.AllowAny]
    lookup_field = 'slug'

    def get_serializer_context(self):
        context = super().get_serializer_context()
        context['licensed_editions'] = _get_user_licensed_editions(self.request.user)
        return context

    def get_object(self):
        slug_or_id = self.kwargs['slug']
        obj = Game.objects.prefetch_related('variants').filter(Q(slug=slug_or_id) | Q(id=slug_or_id)).first()
        if not obj:
            raise NotFound('O‘yin topilmadi.')
        return obj


class GameDownloadView(views.APIView):
    """
    Authenticated & license-verified download gateway for game subtitles and dubbing.
    Uses Nginx X-Accel-Redirect for protected local files in production.
    """
    permission_classes = [permissions.AllowAny]

    def get(self, request, slug):
        edition = (request.query_params.get('edition') or 'subtitle').strip().lower()
        if edition not in ('subtitle', 'dubbing'):
            return Response({'error': 'Noto‘g‘ri edition parametri.'}, status=status.HTTP_400_BAD_REQUEST)
        variant_key = (request.query_params.get('variant') or '').strip().lower()

        game = Game.objects.prefetch_related('variants').filter(Q(slug=slug) | Q(id=slug)).first()
        if not game:
            raise NotFound('O‘yin topilmadi.')

        is_paid_edition = game.is_dubbing_paid if edition == 'dubbing' else game.is_paid
        if is_paid_edition:
            if not request.user or not request.user.is_authenticated:
                return Response(
                    {'error': 'Pullik faylni yuklab olish uchun tizimga kiring.'},
                    status=status.HTTP_401_UNAUTHORIZED,
                )
            if not getattr(request.user, 'is_admin', False):
                has_license = License.objects.filter(
                    user=request.user,
                    game=game,
                    edition=edition,
                    status='active',
                ).exists()
                if not has_license:
                    return Response(
                        {'error': 'Ushbu o‘yin uchun faol litsenziya topilmadi.'},
                        status=status.HTTP_403_FORBIDDEN,
                    )

        raw_url = ''
        if edition == 'dubbing':
            raw_url = game.dubbing_download_url or ''
        elif variant_key:
            variant = next((v for v in game.variants.all() if v.key.lower() == variant_key), None)
            if not variant:
                raise NotFound('Variant topilmadi.')
            raw_url = variant.subtitle_download_url or ''
        else:
            raw_url = game.subtitle_download_url or ''

        if not raw_url:
            raise NotFound('Yuklab olish fayli topilmadi.')

        if raw_url.startswith('protected://'):
            rel_path = raw_url[len('protected://'):].lstrip('/')
            protected_root = Path(settings.PROTECTED_MEDIA_ROOT).resolve()
            target_path = (protected_root / rel_path).resolve()
            if not str(target_path).startswith(str(protected_root) + os.sep) or not target_path.is_file():
                raise NotFound('Fayl serverda topilmadi.')

            filename = get_valid_filename(target_path.name)
            if settings.DEBUG:
                response = FileResponse(open(target_path, 'rb'), as_attachment=True, filename=filename)
                response['Cache-Control'] = 'private, no-store'
                return response

            response = HttpResponse()
            response['Content-Type'] = 'application/octet-stream'
            response['Content-Disposition'] = f'attachment; filename="{filename}"'
            response['X-Accel-Redirect'] = f'/protected_media/{rel_path}'
            response['Cache-Control'] = 'private, no-store'
            return response

        response = HttpResponseRedirect(raw_url)
        response['Cache-Control'] = 'private, no-store'
        return response


class SliderListView(generics.ListAPIView):
    serializer_class = SliderSerializer
    permission_classes = [permissions.AllowAny]
    pagination_class = None
    queryset = Slider.objects.filter(is_active=True).order_by('order')



class AdminSliderListCreateView(generics.ListCreateAPIView):
    serializer_class = SliderSerializer
    permission_classes = [IsAdmin]
    pagination_class = None
    queryset = Slider.objects.all().order_by('order')


class AdminSliderDetailView(generics.RetrieveUpdateDestroyAPIView):
    serializer_class = SliderSerializer
    permission_classes = [IsAdmin]
    lookup_field = 'id'
    queryset = Slider.objects.all()

    def put(self, request, *args, **kwargs):
        return self.partial_update(request, *args, **kwargs)


# Explicit allowlist of permitted upload extensions.
ALLOWED_PUBLIC_EXTENSIONS = {'.jpg', '.jpeg', '.png', '.webp', '.gif', '.avif', '.ico'}
ALLOWED_PROTECTED_EXTENSIONS = {
    '.zip', '.rar', '.7z', '.tar', '.gz', '.enc', '.pak', '.pc',
    '.txt', '.json', '.bin', '.dat', '.asi', '.dll', '.exe', '',
}
PROTECTED_UPLOAD_FOLDERS = {'subtitles', 'dubbing', 'patches', 'protected'}


class AdminFileUploadView(views.APIView):
    permission_classes = [IsAdmin]
    parser_classes = [MultiPartParser]

    def post(self, request):
        upload = request.FILES.get('file')
        if not upload:
            return Response({'error': 'Fayl yuborilmadi.'}, status=status.HTTP_400_BAD_REQUEST)

        name = get_valid_filename(os.path.basename(upload.name))
        ext = os.path.splitext(name)[1].lower()
        folder = get_valid_filename(request.data.get('folder') or 'general')

        raw_protected = str(request.data.get('protected', '')).strip().lower()
        is_protected = raw_protected in ('true', '1', 'yes') or folder.lower() in PROTECTED_UPLOAD_FOLDERS

        if is_protected:
            if ext not in ALLOWED_PROTECTED_EXTENSIONS:
                return Response({'error': 'Bu turdagi faylni yuklash mumkin emas.'}, status=status.HTTP_400_BAD_REQUEST)
            protected_storage = FileSystemStorage(location=settings.PROTECTED_MEDIA_ROOT)
            saved_path = protected_storage.save(f'uploads/{folder}/{uuid.uuid4().hex[:12]}/{name}', upload)
            return Response({
                'url': f'protected://{saved_path}',
                'name': name,
                'size': upload.size,
                'protected': True,
            }, status=status.HTTP_201_CREATED)

        if ext not in ALLOWED_PUBLIC_EXTENSIONS:
            return Response({'error': 'Ommaviy papkaga faqat rasm fayllarini yuklash mumkin.'}, status=status.HTTP_400_BAD_REQUEST)

        # The random segment keeps published links stable when a new version has the same name.
        saved_path = default_storage.save(f'uploads/{folder}/{uuid.uuid4().hex[:12]}/{name}', upload)

        return Response({
            'url': f"{settings.PUBLIC_API_URL.rstrip('/')}{settings.MEDIA_URL}{saved_path}",
            'name': name,
            'size': upload.size,
            'protected': False,
        }, status=status.HTTP_201_CREATED)


class AdminGameCreateUpdateView(
    generics.ListCreateAPIView,
    generics.RetrieveUpdateDestroyAPIView,
):
    serializer_class = GameSerializer
    permission_classes = [IsAdmin]
    pagination_class = None
    lookup_field = 'id'
    queryset = Game.objects.prefetch_related('variants').all().order_by('-created_at', 'title')

    def get_serializer_context(self):
        context = super().get_serializer_context()
        context['include_all_downloads'] = True
        return context

    def get(self, request, *args, **kwargs):
        if 'id' in kwargs:
            return self.retrieve(request, *args, **kwargs)
        return self.list(request, *args, **kwargs)

    def get_object(self):
        id_or_slug = self.kwargs.get('id')
        obj = Game.objects.prefetch_related('variants').filter(Q(id=id_or_slug) | Q(slug=id_or_slug)).first()
        if not obj:
            raise NotFound('O‘yin topilmadi.')
        return obj

    def put(self, request, *args, **kwargs):
        return self.partial_update(request, *args, **kwargs)

    def patch(self, request, *args, **kwargs):
        return self.partial_update(request, *args, **kwargs)
