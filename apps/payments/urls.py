from django.urls import path
from .views import (
    AdminOrderListView,
    CreateOrderView,
    CreateDonationOrderView,
    ClickWebhookView,
    MyGiftsListView,
    GiftDetailView,
    ClaimGiftView,
)

urlpatterns = [
    path('admin/orders/', AdminOrderListView.as_view(), name='admin-orders'),
    path('order/create/', CreateOrderView.as_view(), name='order-create'),
    path('donation/create/', CreateDonationOrderView.as_view(), name='donation-create'),
    path('click/', ClickWebhookView.as_view(), name='click-webhook'),
    path('click/prepare/', ClickWebhookView.as_view(), name='click-prepare'),
    path('click/complete/', ClickWebhookView.as_view(), name='click-complete'),
    path('gifts/my/', MyGiftsListView.as_view(), name='my-gifts'),
    path('gifts/<str:code>/', GiftDetailView.as_view(), name='gift-detail'),
    path('gifts/<str:code>/claim/', ClaimGiftView.as_view(), name='gift-claim'),
]
