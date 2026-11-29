from django.conf import settings
from rest_framework import serializers
from .models import Game, Slider, SubtitleVariant


def _build_protected_download_url(game_slug: str, edition: str, variant_key: str = '') -> str:
    base = f"{settings.PUBLIC_API_URL.rstrip('/')}/api/v1/games/{game_slug}/download/?edition={edition}"
    if variant_key:
        base += f"&variant={variant_key}"
    return base


class SubtitleVariantSerializer(serializers.ModelSerializer):
    id = serializers.IntegerField(required=False)
    subtitleVersion = serializers.CharField(source='subtitle_version', required=False, allow_blank=True, default='v1.0.0')
    subtitleSize = serializers.CharField(source='subtitle_size', required=False, allow_blank=True, default='')
    subtitleDownloadUrl = serializers.CharField(source='subtitle_download_url', max_length=1000, required=False, allow_blank=True, default='')
    targetFileName = serializers.CharField(source='target_file_name', required=False, allow_blank=True, default='')
    targetRelativeDir = serializers.CharField(source='target_relative_dir', required=False, allow_blank=True, default='')
    defaultExeName = serializers.CharField(source='default_exe_name', required=False, allow_blank=True, default='')
    sortOrder = serializers.IntegerField(source='sort_order', required=False, default=0)
    detectFilesPresent = serializers.JSONField(source='detect_files_present', required=False, default=list)
    detectFilesAbsent = serializers.JSONField(source='detect_files_absent', required=False, default=list)
    detectFileSizes = serializers.JSONField(source='detect_file_sizes', required=False, default=dict)

    class Meta:
        model = SubtitleVariant
        fields = [
            'id', 'key', 'label', 'subtitleVersion', 'subtitleSize',
            'subtitleDownloadUrl', 'targetFileName', 'targetRelativeDir',
            'defaultExeName', 'sortOrder', 'detectFilesPresent',
            'detectFilesAbsent', 'detectFileSizes'
        ]


class GameSerializer(serializers.ModelSerializer):
    isPaid = serializers.BooleanField(source='is_paid', read_only=True)
    isDubbingPaid = serializers.BooleanField(source='is_dubbing_paid', read_only=True)
    # Images may be site-relative paths, so they are not validated as absolute URLs.
    cover = serializers.CharField(max_length=1000, required=False, allow_blank=True)
    cardImage = serializers.CharField(source='card_image', required=False, allow_blank=True)
    heroImage = serializers.CharField(source='hero_image', required=False, allow_blank=True)
    gameplayVideoUrl = serializers.CharField(source='gameplay_video_url', required=False, allow_blank=True)
    torrentUrl = serializers.CharField(source='torrent_url', required=False, allow_blank=True)
    shortDescription = serializers.CharField(source='short_description', required=False, allow_blank=True)
    fullDescription = serializers.CharField(source='full_description', required=False, allow_blank=True)
    releaseYear = serializers.IntegerField(source='release_year', required=False)
    officialStoreLinks = serializers.JSONField(source='official_store_links', required=False)
    priceNote = serializers.CharField(source='price_note', required=False, allow_blank=True)
    subtitleStatus = serializers.CharField(source='subtitle_status', required=False, allow_blank=True)
    subtitleLanguage = serializers.CharField(source='subtitle_language', required=False, allow_blank=True)
    subtitleVersion = serializers.CharField(source='subtitle_version', required=False, allow_blank=True)
    subtitleLastUpdated = serializers.CharField(source='subtitle_last_updated', required=False, allow_blank=True)
    subtitleCompatibility = serializers.CharField(source='subtitle_compatibility', required=False, allow_blank=True)
    subtitleFormat = serializers.CharField(source='subtitle_format', required=False, allow_blank=True)
    subtitleSize = serializers.CharField(source='subtitle_size', required=False, allow_blank=True)
    subtitleDownloadUrl = serializers.CharField(source='subtitle_download_url', required=False, allow_blank=True)
    subtitlePrice = serializers.CharField(source='subtitle_price', required=False, allow_blank=True)
    subtitleTranslationType = serializers.CharField(source='subtitle_translation_type', required=False, allow_blank=True)
    hasDubbing = serializers.BooleanField(source='has_dubbing', required=False)
    dubbingStatus = serializers.CharField(source='dubbing_status', required=False, allow_blank=True)
    dubbingLanguage = serializers.CharField(source='dubbing_language', required=False, allow_blank=True)
    dubbingVersion = serializers.CharField(source='dubbing_version', required=False, allow_blank=True)
    dubbingLastUpdated = serializers.CharField(source='dubbing_last_updated', required=False, allow_blank=True)
    dubbingSize = serializers.CharField(source='dubbing_size', required=False, allow_blank=True)
    dubbingDownloadUrl = serializers.CharField(source='dubbing_download_url', required=False, allow_blank=True)
    dubbingPrice = serializers.CharField(source='dubbing_price', required=False, allow_blank=True)
    dubbingType = serializers.CharField(source='dubbing_type', required=False, allow_blank=True)
    dubbingFormat = serializers.CharField(source='dubbing_format', required=False, allow_blank=True)
    installationGuide = serializers.JSONField(source='installation_guide', required=False)
    knownIssues = serializers.JSONField(source='known_issues', required=False)
    minimumRequirements = serializers.JSONField(source='minimum_requirements', required=False)
    recommendedRequirements = serializers.JSONField(source='recommended_requirements', required=False)
    isFeatured = serializers.BooleanField(source='is_featured', required=False)
    defaultExeName = serializers.CharField(source='default_exe_name', required=False, allow_blank=True)
    targetFileName = serializers.CharField(source='target_file_name', required=False, allow_blank=True)
    targetRelativeDir = serializers.CharField(source='target_relative_dir', required=False, allow_blank=True)
    keyPrefix = serializers.CharField(source='key_prefix', required=False, allow_blank=True)
    variants = SubtitleVariantSerializer(many=True, required=False)
    createdAt = serializers.DateTimeField(source='created_at', read_only=True)
    updatedAt = serializers.DateTimeField(source='updated_at', read_only=True)

    class Meta:
        model = Game
        fields = [
            'id', 'slug', 'title', 'cover', 'cardImage', 'heroImage',
            'gameplayVideoUrl', 'torrentUrl', 'screenshots',
            'shortDescription', 'fullDescription', 'releaseYear',
            'developer', 'publisher', 'genres', 'platforms',
            'officialStoreLinks', 'price', 'priceNote', 'isPaid', 'isDubbingPaid',
            'subtitleStatus', 'subtitleLanguage', 'subtitleVersion',
            'subtitleLastUpdated', 'subtitleCompatibility', 'subtitleFormat',
            'subtitleSize', 'subtitleDownloadUrl', 'subtitlePrice',
            'subtitleTranslationType', 'hasDubbing', 'dubbingStatus',
            'dubbingLanguage', 'dubbingVersion', 'dubbingLastUpdated',
            'dubbingSize', 'dubbingDownloadUrl', 'dubbingPrice',
            'dubbingType', 'dubbingFormat', 'installationGuide', 'knownIssues',
            'minimumRequirements', 'recommendedRequirements',
            'isFeatured', 'tags', 'defaultExeName', 'targetFileName',
            'targetRelativeDir', 'keyPrefix', 'variants', 'createdAt', 'updatedAt'
        ]
        extra_kwargs = {'price': {'required': False, 'allow_blank': True}}

    def to_representation(self, instance):
        data = super().to_representation(instance)

        # Admin management views receive raw stored URLs so edits preserve them.
        if self.context.get('include_all_downloads', False):
            return data

        request = self.context.get('request')
        user = getattr(request, 'user', None) if request else None
        is_admin = bool(user and user.is_authenticated and getattr(user, 'is_admin', False))
        licensed_editions = self.context.get('licensed_editions', set())

        can_download_subtitle = (
            is_admin
            or (not instance.is_paid)
            or ((instance.id, 'subtitle') in licensed_editions)
        )
        can_download_dubbing = (
            is_admin
            or (not instance.is_dubbing_paid)
            or ((instance.id, 'dubbing') in licensed_editions)
        )

        if not can_download_subtitle:
            data['subtitleDownloadUrl'] = ''
            for variant in data.get('variants') or []:
                variant['subtitleDownloadUrl'] = ''
        else:
            if (data.get('subtitleDownloadUrl') or '').startswith('protected://'):
                data['subtitleDownloadUrl'] = _build_protected_download_url(instance.slug, 'subtitle')
            for variant in data.get('variants') or []:
                if (variant.get('subtitleDownloadUrl') or '').startswith('protected://'):
                    variant['subtitleDownloadUrl'] = _build_protected_download_url(
                        instance.slug, 'subtitle', variant.get('key', '')
                    )

        if not can_download_dubbing:
            data['dubbingDownloadUrl'] = ''
        elif (data.get('dubbingDownloadUrl') or '').startswith('protected://'):
            data['dubbingDownloadUrl'] = _build_protected_download_url(instance.slug, 'dubbing')

        return data

    def _sync_variants(self, game, variants_data):
        keep_keys = []
        for idx, item in enumerate(variants_data):
            data = dict(item)
            data.pop('id', None)
            key = (data.get('key') or f'variant-{idx + 1}').strip().lower()
            data['key'] = key
            if 'sort_order' not in data:
                data['sort_order'] = idx
            SubtitleVariant.objects.update_or_create(
                game=game,
                key=key,
                defaults=data,
            )
            keep_keys.append(key)
        game.variants.exclude(key__in=keep_keys).delete()

    def create(self, validated_data):
        variants_data = validated_data.pop('variants', None)
        game = super().create(validated_data)
        if variants_data is not None:
            self._sync_variants(game, variants_data)
        return game

    def update(self, instance, validated_data):
        # Primary keys are immutable; saving a changed id would duplicate the row.
        validated_data.pop('id', None)
        variants_data = validated_data.pop('variants', None)
        game = super().update(instance, validated_data)
        if variants_data is not None:
            self._sync_variants(game, variants_data)
        return game


class SliderSerializer(serializers.ModelSerializer):
    headlinePrefix = serializers.CharField(source='headline_prefix', required=False, allow_blank=True)
    headlineHighlight = serializers.CharField(source='headline_highlight', required=False, allow_blank=True)
    headlineSuffix = serializers.CharField(source='headline_suffix', required=False, allow_blank=True)
    bgImage = serializers.CharField(source='bg_image', max_length=1000, required=False, allow_blank=True)
    cardImage = serializers.CharField(source='card_image', max_length=1000, required=False, allow_blank=True)
    cardTag = serializers.CharField(source='card_tag', required=False, allow_blank=True)
    highlightTag = serializers.CharField(source='highlight_tag', required=False, allow_blank=True)
    cardDescription = serializers.CharField(source='card_description', required=False, allow_blank=True)
    isActive = serializers.BooleanField(source='is_active', required=False)
    createdAt = serializers.DateTimeField(source='created_at', read_only=True)

    class Meta:
        model = Slider
        fields = [
            'id', 'slug', 'title', 'badge', 'headlinePrefix', 'headlineHighlight',
            'headlineSuffix', 'description', 'bgImage', 'cardImage', 'cardTag',
            'highlightTag', 'version', 'cardDescription', 'order', 'isActive', 'createdAt'
        ]

    def update(self, instance, validated_data):
        validated_data.pop('id', None)
        return super().update(instance, validated_data)
