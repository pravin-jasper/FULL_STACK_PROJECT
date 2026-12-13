"""URL routing for HarvestBasket Django REST Framework API."""
from django.urls import path
from core_api import views_auth_catalog as v_auth
from core_api import views_orders_payments as v_ord
from core_api import views_portals as v_port

urlpatterns = [
    # Settings & Storefront
    path('settings/', v_auth.WebsiteSettingsView.as_view(), name='settings'),
    path('storefront/dynamic/', v_auth.DynamicStorefrontView.as_view(), name='storefront-dynamic'),
    path('testimonials/', v_auth.TestimonialsView.as_view(), name='testimonials'),
    path('restaurants/', v_auth.RestaurantsPublicView.as_view(), name='restaurants'),

    # Accounts, Auth & Biometric Passkeys
    path('accounts/register/', v_auth.RegisterView.as_view(), name='accounts-register'),
    path('accounts/login/', v_auth.LoginView.as_view(), name='accounts-login'),
    path('accounts/sandbox-session/', v_auth.SandboxSessionView.as_view(), name='accounts-sandbox'),
    path('accounts/token/refresh/', v_auth.RefreshTokenView.as_view(), name='accounts-refresh'),
    path('accounts/logout/', v_auth.LogoutView.as_view(), name='accounts-logout'),
    path('accounts/forgot-password/', v_auth.ForgotPasswordView.as_view(), name='accounts-forgot-password'),
    path('accounts/reset-password/', v_auth.ResetPasswordView.as_view(), name='accounts-reset-password'),
    path('accounts/verify-email/', v_auth.VerifyEmailView.as_view(), name='accounts-verify-email'),
    path('accounts/profile/', v_auth.ProfileView.as_view(), name='accounts-profile'),
    path('accounts/change-password/', v_auth.ChangePasswordView.as_view(), name='accounts-change-password'),
    path('accounts/addresses/', v_auth.AddressListCreateView.as_view(), name='accounts-addresses'),
    path('accounts/addresses/<int:addr_id>/', v_auth.AddressDetailView.as_view(), name='accounts-address-detail'),

    path('biometric/register/options/', v_auth.BiometricRegisterOptionsView.as_view(), name='biometric-reg-options'),
    path('biometric/register/verify/', v_auth.BiometricRegisterVerifyView.as_view(), name='biometric-reg-verify'),
    path('biometric/login/options/', v_auth.BiometricLoginOptionsView.as_view(), name='biometric-login-options'),
    path('biometric/login/verify/', v_auth.BiometricLoginVerifyView.as_view(), name='biometric-login-verify'),
    path('biometric/<int:cred_id>/', v_auth.BiometricDeleteView.as_view(), name='biometric-delete'),

    # Categories, Products, Wishlist & Coupons
    path('categories/', v_auth.CategoryListView.as_view(), name='categories'),
    path('products/', v_auth.ProductListView.as_view(), name='products'),
    path('products/search/', v_auth.ProductSearchView.as_view(), name='products-search'),
    path('products/<int:product_id>/', v_auth.ProductDetailView.as_view(), name='product-detail'),
    path('recommendations/', v_auth.RecommendationsView.as_view(), name='recommendations'),
    path('recently-viewed/', v_auth.RecentlyViewedView.as_view(), name='recently-viewed'),
    path('wishlist/', v_auth.WishlistView.as_view(), name='wishlist'),
    path('wishlist/add/', v_auth.WishlistToggleView.as_view(), name='wishlist-toggle'),
    path('coupons/', v_auth.CouponsPublicView.as_view(), name='coupons'),
    path('coupons/apply/', v_ord.CouponApplyView.as_view(), name='coupons-apply'),

    # Cart, Orders & Scheduling
    path('cart/', v_ord.CartView.as_view(), name='cart'),
    path('cart/add/', v_ord.CartAddView.as_view(), name='cart-add'),
    path('cart/items/<int:item_id>/', v_ord.CartItemDetailView.as_view(), name='cart-item-detail'),
    path('orders/', v_ord.OrderListCreateView.as_view(), name='orders'),
    path('orders/<int:order_id>/', v_ord.OrderDetailView.as_view(), name='order-detail'),
    path('orders/<int:order_id>/cancel/', v_ord.OrderCancelView.as_view(), name='order-cancel'),
    path('scheduling/slots/', v_ord.SchedulingSlotsView.as_view(), name='scheduling-slots'),
    path('scheduled-orders/', v_ord.ScheduledOrderListCreateView.as_view(), name='scheduled-orders'),
    path('scheduled-orders/<int:sched_id>/', v_ord.ScheduledOrderDetailView.as_view(), name='scheduled-order-detail'),

    # Payments, Razorpay, Invoices & QR
    path('payments/<int:order_id>/qr/', v_ord.PaymentQrView.as_view(), name='payment-qr'),
    path('payments/verify/', v_ord.PaymentVerifyView.as_view(), name='payment-verify'),
    path('payments/razorpay/create-order/', v_ord.RazorpayCreateOrderView.as_view(), name='razorpay-create'),
    path('payments/razorpay/verify/', v_ord.RazorpayVerifyView.as_view(), name='razorpay-verify'),
    path('payments/webhook/', v_ord.RazorpayWebhookView.as_view(), name='razorpay-webhook'),
    path('payments/history/', v_ord.PaymentHistoryView.as_view(), name='payment-history'),
    path('payments/<int:payment_id>/receipt/', v_ord.PaymentReceiptPdfView.as_view(), name='payment-receipt'),
    path('invoices/<int:order_id>/', v_ord.InvoiceJsonView.as_view(), name='invoice-json'),
    path('invoices/<int:order_id>/pdf/', v_ord.InvoicePdfView.as_view(), name='invoice-pdf'),
    path('qr/order/<int:order_id>/', v_ord.QrOrderView.as_view(), name='qr-order'),
    path('qr/menu/', v_ord.QrMenuView.as_view(), name='qr-menu'),
    path('qr/table/<int:table_number>/', v_ord.QrTableView.as_view(), name='qr-table'),
    path('qr/scan/', v_ord.QrScanView.as_view(), name='qr-scan'),

    # Reviews, Notifications, Referrals & Social Sharing
    path('reviews/', v_ord.ReviewCreateView.as_view(), name='reviews-create'),
    path('reviews/upload-photo/', v_ord.ReviewUploadPhotoView.as_view(), name='reviews-upload-photo'),
    path('reviews/<int:review_id>/report/', v_ord.ReviewReportView.as_view(), name='reviews-report'),
    path('notifications/', v_ord.NotificationsListView.as_view(), name='notifications'),
    path('notifications/mark-read/', v_ord.NotificationsMarkReadView.as_view(), name='notifications-mark-read'),
    path('notifications/preferences/', v_ord.NotificationPreferencesView.as_view(), name='notifications-preferences'),
    path('notifications/logs/', v_ord.NotificationLogsView.as_view(), name='notifications-logs'),
    path('referrals/', v_ord.ReferralsView.as_view(), name='referrals'),
    path('referrals/track/', v_ord.ReferralTrackView.as_view(), name='referrals-track'),
    path('social/share/', v_ord.SocialShareView.as_view(), name='social-share'),

    # Chatbot & Live Support Chat
    path('chatbot/history/', v_auth.ChatbotHistoryView.as_view(), name='chatbot-history'),
    path('chatbot/message/', v_auth.ChatbotMessageView.as_view(), name='chatbot-message'),
    path('chatbot/escalate/', v_auth.ChatbotEscalateView.as_view(), name='chatbot-escalate'),
    path('support/conversations/', v_port.SupportConversationListCreateView.as_view(), name='support-conversations'),
    path('support/conversations/<int:conversation_id>/read/', v_port.SupportConversationMarkReadView.as_view(), name='support-read'),
    path('support/messages/<int:conversation_id>/', v_port.SupportMessagesListView.as_view(), name='support-messages-list'),
    path('support/messages/', v_port.SupportMessageCreateView.as_view(), name='support-messages-create'),
    path('support/upload-attachment/', v_port.SupportUploadAttachmentView.as_view(), name='support-upload'),

    # Delivery Staff Portal
    path('delivery/orders/', v_port.DeliveryOrdersView.as_view(), name='delivery-orders'),
    path('delivery/profile/', v_port.DeliveryProfileView.as_view(), name='delivery-profile'),
    path('delivery/orders/<int:order_id>/status/', v_port.DeliveryOrderStatusView.as_view(), name='delivery-order-status'),

    # Admin Management Console
    path('admin/dashboard/', v_port.AdminDashboardView.as_view(), name='admin-dashboard'),
    path('admin/analytics/', v_port.AdminAnalyticsView.as_view(), name='admin-analytics'),
    path('admin/categories/', v_port.AdminCategoryCreateView.as_view(), name='admin-category-create'),
    path('admin/categories/<int:cat_id>/', v_port.AdminCategoryDetailView.as_view(), name='admin-category-detail'),
    path('admin/products/', v_port.AdminProductCreateView.as_view(), name='admin-product-create'),
    path('admin/products/upload-image/', v_port.AdminProductUploadImageView.as_view(), name='admin-product-upload-image'),
    path('admin/products/<int:product_id>/', v_port.AdminProductDetailView.as_view(), name='admin-product-detail'),
    path('admin/orders/', v_port.AdminOrdersListView.as_view(), name='admin-orders'),
    path('admin/orders/<int:order_id>/status/', v_port.AdminOrderStatusUpdateView.as_view(), name='admin-order-status'),
    path('admin/customers/', v_port.AdminCustomersView.as_view(), name='admin-customers'),
    path('admin/customers/<int:customer_id>/toggle/', v_port.AdminCustomerToggleView.as_view(), name='admin-customer-toggle'),
    path('admin/delivery-staff/', v_port.AdminDeliveryStaffView.as_view(), name='admin-delivery-staff'),
    path('admin/payments/', v_port.AdminPaymentsListView.as_view(), name='admin-payments'),
    path('admin/payments/<int:payment_id>/refund/', v_port.AdminPaymentRefundView.as_view(), name='admin-payment-refund'),
    path('admin/coupons/', v_port.AdminCouponsListCreateView.as_view(), name='admin-coupons'),
    path('admin/coupons/<int:coupon_id>/toggle/', v_port.AdminCouponToggleView.as_view(), name='admin-coupon-toggle'),
    path('admin/coupons/<int:coupon_id>/', v_port.AdminCouponDeleteView.as_view(), name='admin-coupon-delete'),
    path('admin/reviews/', v_port.AdminReviewsListView.as_view(), name='admin-reviews'),
    path('admin/reviews/<int:review_id>/toggle/', v_port.AdminReviewToggleView.as_view(), name='admin-review-toggle'),
    path('admin/reviews/<int:review_id>/moderate/', v_port.AdminReviewModerateView.as_view(), name='admin-review-moderate'),
    path('admin/reviews/<int:review_id>/', v_port.AdminReviewDeleteView.as_view(), name='admin-review-delete'),
    path('admin/settings/', v_port.AdminSettingsUpdateView.as_view(), name='admin-settings'),
    path('admin/qr/logs/', v_port.AdminQrLogsView.as_view(), name='admin-qr-logs'),
    path('admin/qr/generate/', v_port.AdminQrGenerateView.as_view(), name='admin-qr-generate'),
    path('admin/banners/', v_port.AdminBannersListCreateView.as_view(), name='admin-banners'),
    path('admin/banners/<int:banner_id>/', v_port.AdminBannerDetailView.as_view(), name='admin-banner-detail'),
    path('admin/rotation/', v_port.AdminRotationUpdateView.as_view(), name='admin-rotation'),
    path('admin/notifications/broadcast/', v_port.AdminNotificationsBroadcastView.as_view(), name='admin-broadcast'),
    path('admin/scheduled-orders/', v_port.AdminScheduledOrdersView.as_view(), name='admin-scheduled-orders'),
    path('admin/scheduled-orders/<int:sched_id>/action/', v_port.AdminScheduledOrderActionView.as_view(), name='admin-scheduled-order-action'),
    path('admin/referrals/', v_port.AdminReferralsView.as_view(), name='admin-referrals'),
    path('admin/restaurants/', v_port.AdminRestaurantsListCreateView.as_view(), name='admin-restaurants'),
    path('admin/backup/', v_port.AdminBackupView.as_view(), name='admin-backup'),
]
