from django.db import models
from django.utils import timezone
from apps.users.models import User
from apps.games.models import Game


class Order(models.Model):
    STATUS_CHOICES = (
        ('pending', 'Kutilmoqda'),
        ('prepared', 'Tayyorlandi'),
        ('paid', 'To‘langan'),
        ('cancelled', 'Bekor qilingan'),
    )

    order_id = models.CharField(max_length=120, primary_key=True)  # {userId}__{gameSlug}
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='orders')
    game = models.ForeignKey(Game, on_delete=models.CASCADE, null=True, blank=True, related_name='orders')
    
    user_email = models.EmailField()
    game_title = models.CharField(max_length=255)
    game_slug = models.CharField(max_length=120)
    edition = models.CharField(max_length=20, default='subtitle')
    
    amount = models.IntegerField(default=15000)
    currency = models.CharField(max_length=10, default='UZS')
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='pending')
    
    payment_provider = models.CharField(max_length=50, default='click')
    click_trans_id = models.CharField(max_length=100, blank=True, default='')
    click_paydoc_id = models.CharField(max_length=100, blank=True, default='')
    # Click requires merchant_prepare_id and merchant_confirm_id to be integers.
    click_prepare_id = models.IntegerField(null=True, blank=True)
    paid_amount = models.IntegerField(default=0)
    # When Click confirmed the payment. A retried checkout reuses its unpaid order, so
    # created_at can be days earlier than the payment. Empty on orders imported from Firestore.
    paid_at = models.DateTimeField(null=True, blank=True, db_index=True)
    error_note = models.TextField(blank=True, default='')

    # Gift checkout metadata
    is_gift = models.BooleanField(default=False)
    gift_recipient_name = models.CharField(max_length=100, blank=True, default='')
    gift_message = models.CharField(max_length=300, blank=True, default='')

    # Translation request donation metadata
    is_donation = models.BooleanField(default=False)
    translation_request = models.ForeignKey(
        'issues.TranslationRequest',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='orders',
    )
    
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'subgame_orders'
        ordering = ['-created_at']

    def __str__(self):
        return f"Order {self.order_id} ({self.status}) - {self.amount} {self.currency}"


class Gift(models.Model):
    STATUS_CHOICES = (
        ('active', 'Faol'),
        ('claimed', 'Qabul qilingan'),
        ('revoked', 'Bekor qilingan'),
    )

    code = models.CharField(max_length=32, primary_key=True)  # e.g. SG-8K4M-9P2X
    order = models.OneToOneField(Order, on_delete=models.CASCADE, related_name='gift')
    sender = models.ForeignKey(User, on_delete=models.CASCADE, related_name='sent_gifts')
    sender_name = models.CharField(max_length=255, blank=True, default='')
    sender_email = models.EmailField(db_index=True)

    recipient_name = models.CharField(max_length=100, blank=True, default='')
    message = models.CharField(max_length=300, blank=True, default='')

    game = models.ForeignKey(Game, on_delete=models.CASCADE, related_name='gifts')
    game_title = models.CharField(max_length=255)
    game_slug = models.CharField(max_length=120, db_index=True)
    edition = models.CharField(max_length=20, default='subtitle')

    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='active', db_index=True)
    claimed_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='claimed_gifts')
    claimed_by_email = models.EmailField(blank=True, default='')
    claimed_by_name = models.CharField(max_length=255, blank=True, default='')
    claimed_at = models.DateTimeField(null=True, blank=True)

    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = 'subgame_gifts'
        ordering = ['-created_at']

    def __str__(self):
        return f"Gift {self.code} ({self.game_title} - {self.status})"
