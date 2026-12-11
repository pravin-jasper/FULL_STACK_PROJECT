from django.urls import path
from rest_framework.routers import DefaultRouter
from .views import (
    ChatSessionViewSet, ChatMessageViewSet, UserPreferencesViewSet,
    ChatbotAnalyticsViewSet, ChatbotAIView
)

router = DefaultRouter()
router.register("sessions", ChatSessionViewSet, basename="chatbot-session")
router.register("messages", ChatMessageViewSet, basename="chatbot-message")
router.register("preferences", UserPreferencesViewSet, basename="chatbot-preferences")
router.register("analytics", ChatbotAnalyticsViewSet, basename="chatbot-analytics")
router.register("ai", ChatbotAIView, basename="chatbot-ai")

urlpatterns = router.urls
