from rest_framework import serializers
from .models import ChatSession, ChatMessage, UserPreferences, ChatbotAnalytics
from food.models import Category


class ChatSessionSerializer(serializers.ModelSerializer):
    class Meta:
        model = ChatSession
        fields = ["id", "session_id", "user", "created_at", "updated_at", "is_active"]
        read_only_fields = ["id", "session_id", "created_at", "updated_at"]


class ChatMessageSerializer(serializers.ModelSerializer):
    class Meta:
        model = ChatMessage
        fields = ["id", "session", "sender", "message", "metadata", "timestamp"]
        read_only_fields = ["timestamp"]


class UserPreferencesSerializer(serializers.ModelSerializer):
    preferred_categories = serializers.PrimaryKeyRelatedField(
        many=True, queryset=Category.objects.all(), required=False
    )
    preferred_category_names = serializers.SerializerMethodField()

    class Meta:
        model = UserPreferences
        fields = [
            "id", "user", "name", "email", "phone", "food_preferences",
            "dietary_restrictions", "allergies", "budget_min", "budget_max",
            "preferred_categories", "preferred_category_names", "delivery_location",
            "delivery_time", "consent_granted", "consent_date", "created_at", "updated_at"
        ]
        read_only_fields = ["user", "consent_date", "created_at", "updated_at"]

    def get_preferred_category_names(self, obj):
        return [c.name for c in obj.preferred_categories.all()]

    def update(self, instance, validated_data):
        preferred_categories = validated_data.pop("preferred_categories", None)
        if preferred_categories is not None:
            instance.preferred_categories.set(preferred_categories)
        return super().update(instance, validated_data)


class ChatbotAnalyticsSerializer(serializers.ModelSerializer):
    class Meta:
        model = ChatbotAnalytics
        fields = [
            "id", "date", "total_sessions", "active_users", "total_messages",
            "unique_users", "top_searches", "popular_categories", "created_at", "updated_at"
        ]
        read_only_fields = ["created_at", "updated_at"]


class ChatRequestSerializer(serializers.Serializer):
    message = serializers.CharField(required=True)
    session_id = serializers.CharField(required=False, allow_null=True, allow_blank=True)


class ChatResponseSerializer(serializers.Serializer):
    message = serializers.CharField()
    metadata = serializers.DictField(required=False, default=dict)
    products = serializers.ListField(required=False, default=list)
    suggestions = serializers.ListField(required=False, default=list)
