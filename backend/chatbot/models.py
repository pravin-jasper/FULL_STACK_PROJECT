import uuid
from django.contrib.auth import get_user_model
from django.db import models

User = get_user_model()


class ChatSession(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, null=True, blank=True, related_name="chat_sessions")
    session_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    user_agent = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["user"]),
            models.Index(fields=["session_id"]),
            models.Index(fields=["-created_at"]),
        ]

    def __str__(self):
        return f"Session {self.session_id} ({self.user or 'Anonymous'})"


class ChatMessage(models.Model):
    SENDER_CHOICES = [("user", "User"), ("bot", "Bot")]

    session = models.ForeignKey(ChatSession, on_delete=models.CASCADE, related_name="messages")
    sender = models.CharField(max_length=10, choices=SENDER_CHOICES)
    message = models.TextField()
    metadata = models.JSONField(default=dict, blank=True)
    timestamp = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["timestamp"]
        indexes = [
            models.Index(fields=["session"]),
            models.Index(fields=["timestamp"]),
        ]

    def __str__(self):
        return f"{self.sender}: {self.message[:50]}..."


class UserPreferences(models.Model):
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="chatbot_preferences")
    name = models.CharField(max_length=150, blank=True)
    email = models.EmailField(blank=True)
    phone = models.CharField(max_length=20, blank=True)
    food_preferences = models.TextField(blank=True, help_text="Comma separated favorite foods")
    dietary_restrictions = models.TextField(blank=True, help_text="Comma separated dietary restrictions")
    allergies = models.TextField(blank=True, help_text="Comma separated allergies")
    budget_min = models.DecimalField(max_digits=8, decimal_places=2, null=True, blank=True)
    budget_max = models.DecimalField(max_digits=8, decimal_places=2, null=True, blank=True)
    preferred_categories = models.ManyToManyField("food.Category", blank=True, related_name="user_preferences")
    delivery_location = models.TextField(blank=True)
    delivery_time = models.TimeField(null=True, blank=True)
    consent_granted = models.BooleanField(default=False)
    consent_date = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name_plural = "user preferences"

    def __str__(self):
        return f"Preferences for {self.user.email}"


class ChatbotAnalytics(models.Model):
    date = models.DateField(unique=True)
    total_sessions = models.PositiveIntegerField(default=0)
    active_users = models.PositiveIntegerField(default=0)
    total_messages = models.PositiveIntegerField(default=0)
    unique_users = models.PositiveIntegerField(default=0)
    top_searches = models.JSONField(default=list, blank=True)
    popular_categories = models.JSONField(default=list, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-date"]
        verbose_name_plural = "chatbot analytics"

    def __str__(self):
        return f"Analytics for {self.date}"
