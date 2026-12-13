"""Django REST Framework serializers for request validation and response formatting."""
from rest_framework import serializers


class RegisterSerializer(serializers.Serializer):
    full_name = serializers.CharField(max_length=120)
    email = serializers.EmailField()
    phone = serializers.CharField(max_length=32)
    password = serializers.CharField(min_length=8, write_only=True)
    confirm_password = serializers.CharField(write_only=True)
    referral_code = serializers.CharField(required=False, allow_blank=True, default='')

    def validate(self, attrs):
        if attrs['password'] != attrs['confirm_password']:
            raise serializers.ValidationError({'error': 'Passwords do not match.'})
        return attrs


class LoginSerializer(serializers.Serializer):
    email = serializers.CharField()
    password = serializers.CharField(write_only=True)


class SandboxSessionSerializer(serializers.Serializer):
    role = serializers.ChoiceField(choices=['customer', 'admin', 'delivery'])


class ProfileUpdateSerializer(serializers.Serializer):
    full_name = serializers.CharField(max_length=120)
    phone = serializers.CharField(max_length=32)
    dietary_pref = serializers.ChoiceField(choices=['all', 'veg', 'non_veg'], required=False, default='all')
    bio = serializers.CharField(required=False, allow_blank=True, default='')


class ChangePasswordSerializer(serializers.Serializer):
    current_password = serializers.CharField()
    new_password = serializers.CharField(min_length=8)


class AddressSerializer(serializers.Serializer):
    recipient_name = serializers.CharField(max_length=120)
    phone = serializers.CharField(max_length=32)
    street = serializers.CharField(max_length=255)
    city = serializers.CharField(max_length=100)
    state = serializers.CharField(max_length=100)
    postal_code = serializers.CharField(max_length=24)
    instructions = serializers.CharField(required=False, allow_blank=True, default='')
    is_default = serializers.BooleanField(required=False, default=False)


class CartAddSerializer(serializers.Serializer):
    product_id = serializers.IntegerField(min_value=1)
    quantity = serializers.IntegerField(min_value=1, required=False, default=1)


class OrderCreateSerializer(serializers.Serializer):
    address_id = serializers.IntegerField(required=False, allow_null=True)
    address_override = serializers.DictField(required=False, allow_null=True)
    coupon_code = serializers.CharField(required=False, allow_blank=True, allow_null=True, default='')
    payment_method = serializers.ChoiceField(choices=['COD', 'UPI', 'CARD', 'NETBANKING', 'QR'])
    notes = serializers.CharField(required=False, allow_blank=True, default='')
    idempotency_key = serializers.CharField(required=False, allow_blank=True, allow_null=True)


class ScheduledOrderCreateSerializer(serializers.Serializer):
    meal_slot = serializers.ChoiceField(choices=['Breakfast', 'Lunch', 'Evening Snacks', 'Dinner'])
    scheduled_date = serializers.CharField(max_length=20)
    recurrence = serializers.ChoiceField(choices=['once', 'daily', 'weekly', 'custom'], required=False, default='once')
    custom_days = serializers.CharField(required=False, allow_blank=True, default='')
    address_id = serializers.IntegerField(required=False, allow_null=True)
    address_override = serializers.DictField(required=False, allow_null=True)
    payment_method = serializers.CharField(required=False, default='UPI')
    items = serializers.ListField(required=False, default=list)


class ReviewCreateSerializer(serializers.Serializer):
    product_id = serializers.IntegerField(min_value=1)
    rating = serializers.IntegerField(min_value=1, max_value=5, required=False, default=5)
    comment = serializers.CharField(min_length=1)
    photo_url = serializers.CharField(required=False, allow_blank=True, allow_null=True)


class SupportConversationCreateSerializer(serializers.Serializer):
    subject = serializers.CharField(max_length=200)
    message = serializers.CharField(min_length=1)


class SupportMessageCreateSerializer(serializers.Serializer):
    conversation_id = serializers.IntegerField(min_value=1)
    message = serializers.CharField(required=False, allow_blank=True, default='')
    attachment_url = serializers.CharField(required=False, allow_blank=True, allow_null=True)
    attachment_name = serializers.CharField(required=False, allow_blank=True, allow_null=True)
    attachment_type = serializers.CharField(required=False, allow_blank=True, allow_null=True)


class CouponCreateSerializer(serializers.Serializer):
    code = serializers.CharField(max_length=40)
    description = serializers.CharField(required=False, allow_blank=True, default='')
    discount_type = serializers.ChoiceField(choices=['percentage', 'fixed'], required=False, default='percentage')
    discount_value = serializers.FloatField(min_value=0.01)
    min_order_amount = serializers.FloatField(required=False, default=0)
    max_discount = serializers.FloatField(required=False, default=500)
    usage_limit = serializers.IntegerField(required=False, default=500)
    expires_at = serializers.CharField(required=False, default='2027-12-31T23:59:59Z')


class BannerCreateSerializer(serializers.Serializer):
    title = serializers.CharField(max_length=180)
    subtitle = serializers.CharField(max_length=320)
    badge_text = serializers.CharField(required=False, allow_blank=True, default='Special Offer')
    cta_label = serializers.CharField(required=False, allow_blank=True, default='Order Now')
    target_category_slug = serializers.CharField(required=False, allow_blank=True, default='all')
    image_url = serializers.CharField(required=False, allow_blank=True, default='/src/assets/images/photo_biryani_handi_1797061832948.jpg')
    start_date = serializers.CharField(required=False, default='2025-01-01')
    end_date = serializers.CharField(required=False, default='2028-12-31')
