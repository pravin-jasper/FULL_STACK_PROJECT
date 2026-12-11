from django.contrib import admin
from .models import ChatSession, ChatMessage, UserPreferences, ChatbotAnalytics


@admin.register(ChatSession)
class ChatSessionAdmin(admin.ModelAdmin):
    list_display = ("session_id", "user", "created_at", "is_active")
    list_filter = ("is_active", "created_at")
    search_fields = ("session_id", "user__email")
    readonly_fields = ("session_id", "created_at", "updated_at")


@admin.register(ChatMessage)
class ChatMessageAdmin(admin.ModelAdmin):
    list_display = ("session", "sender", "message_preview", "timestamp")
    list_filter = ("sender", "timestamp")
    search_fields = ("message", "session__session_id")
    readonly_fields = ("timestamp",)

    def message_preview(self, obj):
        return obj.message[:50] + "..." if len(obj.message) > 50 else obj.message
    message_preview.short_description = "Message"


@admin.register(UserPreferences)
class UserPreferencesAdmin(admin.ModelAdmin):
    list_display = ("user", "name", "email", "consent_granted", "created_at")
    list_filter = ("consent_granted", "created_at")
    search_fields = ("user__email", "name", "email")
    readonly_fields = ("created_at", "updated_at", "consent_date")
    filter_horizontal = ("preferred_categories",)


@admin.register(ChatbotAnalytics)
class ChatbotAnalyticsAdmin(admin.ModelAdmin):
    list_display = ("date", "total_sessions", "active_users", "total_messages", "unique_users")
    list_filter = ("date",)
    readonly_fields = ("created_at", "updated_at")
