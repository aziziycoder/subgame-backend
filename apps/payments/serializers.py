from rest_framework import serializers
from .models import Order, Gift


class OrderSerializer(serializers.ModelSerializer):
    orderId = serializers.CharField(source='order_id', read_only=True)
    userId = serializers.CharField(source='user_id', read_only=True)
    userEmail = serializers.CharField(source='user_email', read_only=True)
    gameId = serializers.CharField(source='game_id', read_only=True)
    gameTitle = serializers.CharField(source='game_title', read_only=True)
    gameSlug = serializers.CharField(source='game_slug', read_only=True)
    isGift = serializers.BooleanField(source='is_gift', read_only=True)
    isDonation = serializers.BooleanField(source='is_donation', read_only=True)
    translationRequestId = serializers.IntegerField(source='translation_request_id', read_only=True)
    createdAt = serializers.DateTimeField(source='created_at', read_only=True)

    class Meta:
        model = Order
        fields = [
            'orderId', 'userId', 'userEmail', 'gameId', 'gameTitle',
            'gameSlug', 'edition', 'isGift', 'isDonation', 'translationRequestId',
            'amount', 'currency', 'status', 'createdAt'
        ]


class GiftSerializer(serializers.ModelSerializer):
    orderId = serializers.CharField(source='order_id', read_only=True)
    gameId = serializers.CharField(source='game_id', read_only=True)
    gameTitle = serializers.CharField(source='game_title', read_only=True)
    gameSlug = serializers.CharField(source='game_slug', read_only=True)
    gameCover = serializers.SerializerMethodField()
    gameCardImage = serializers.SerializerMethodField()
    senderName = serializers.CharField(source='sender_name', read_only=True)
    recipientName = serializers.CharField(source='recipient_name', read_only=True)
    claimedByName = serializers.CharField(source='claimed_by_name', read_only=True)
    claimedByEmail = serializers.CharField(source='claimed_by_email', read_only=True)
    claimedAt = serializers.DateTimeField(source='claimed_at', read_only=True)
    createdAt = serializers.DateTimeField(source='created_at', read_only=True)
    amount = serializers.IntegerField(source='order.paid_amount', read_only=True)

    def get_gameCover(self, obj):
        return obj.game.cover if obj.game_id else ''

    def get_gameCardImage(self, obj):
        return (obj.game.card_image or obj.game.cover) if obj.game_id else ''

    class Meta:
        model = Gift
        fields = [
            'code', 'orderId', 'gameId', 'gameTitle', 'gameSlug', 'gameCover', 'gameCardImage',
            'edition', 'status', 'senderName', 'recipientName', 'message',
            'claimedByName', 'claimedByEmail', 'claimedAt', 'amount', 'createdAt'
        ]


class PublicGiftSerializer(serializers.ModelSerializer):
    gameId = serializers.CharField(source='game_id', read_only=True)
    gameTitle = serializers.CharField(source='game_title', read_only=True)
    gameSlug = serializers.CharField(source='game_slug', read_only=True)
    gameCover = serializers.SerializerMethodField()
    gameCardImage = serializers.SerializerMethodField()
    senderName = serializers.CharField(source='sender_name', read_only=True)
    recipientName = serializers.CharField(source='recipient_name', read_only=True)
    claimedAt = serializers.DateTimeField(source='claimed_at', read_only=True)
    createdAt = serializers.DateTimeField(source='created_at', read_only=True)
    claimedByMe = serializers.SerializerMethodField()
    isSender = serializers.SerializerMethodField()

    def get_gameCover(self, obj):
        return obj.game.cover if obj.game_id else ''

    def get_gameCardImage(self, obj):
        return (obj.game.card_image or obj.game.cover) if obj.game_id else ''

    def get_claimedByMe(self, obj):
        request = self.context.get('request')
        user = getattr(request, 'user', None)
        return bool(user and user.is_authenticated and obj.claimed_by_id == user.id)

    def get_isSender(self, obj):
        request = self.context.get('request')
        user = getattr(request, 'user', None)
        return bool(user and user.is_authenticated and obj.sender_id == user.id)

    class Meta:
        model = Gift
        fields = [
            'code', 'gameId', 'gameTitle', 'gameSlug', 'gameCover', 'gameCardImage',
            'edition', 'status', 'senderName', 'recipientName', 'message',
            'claimedAt', 'createdAt', 'claimedByMe', 'isSender'
        ]
