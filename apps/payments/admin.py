from django.contrib import admin
from .models import Order, Gift


@admin.register(Order)
class OrderAdmin(admin.ModelAdmin):
    list_display = ('order_id', 'user_email', 'game_title', 'is_gift', 'amount', 'currency', 'status', 'click_trans_id', 'created_at')
    search_fields = ('order_id', 'user_email', 'game_title', 'click_trans_id')
    list_filter = ('status', 'is_gift', 'created_at')


@admin.register(Gift)
class GiftAdmin(admin.ModelAdmin):
    list_display = ('code', 'game_title', 'edition', 'sender_email', 'status', 'claimed_by_email', 'created_at')
    search_fields = ('code', 'sender_email', 'claimed_by_email', 'game_title')
    list_filter = ('status', 'edition', 'created_at')
