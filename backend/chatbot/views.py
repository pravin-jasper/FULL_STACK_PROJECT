import os
from datetime import date
from django.db.models import Count, Q
from rest_framework import permissions, status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from food.models import Category, FoodProduct
from .models import ChatSession, ChatMessage, UserPreferences, ChatbotAnalytics
from .serializers import (
    ChatSessionSerializer, ChatMessageSerializer, UserPreferencesSerializer,
    ChatbotAnalyticsSerializer, ChatRequestSerializer, ChatResponseSerializer
)
from .ai_service import FoodChatbotAI


class IsAdminOrReadOnly(permissions.BasePermission):
    def has_permission(self, request, view):
        if request.method in permissions.SAFE_METHODS:
            return True
        return bool(request.user and request.user.is_staff)


class ChatSessionViewSet(viewsets.ModelViewSet):
    serializer_class = ChatSessionSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        if self.request.user.is_staff:
            return ChatSession.objects.all()
        return ChatSession.objects.filter(user=self.request.user)

    def perform_create(self, serializer):
        if serializer.validated_data.get("user") is None:
            serializer.validated_data["user"] = self.request.user
        serializer.save()


class ChatMessageViewSet(viewsets.ModelViewSet):
    serializer_class = ChatMessageSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        if self.request.user.is_staff:
            return ChatMessage.objects.all()
        return ChatMessage.objects.filter(session__user=self.request.user)

    def perform_create(self, serializer):
        serializer.save()


class UserPreferencesViewSet(viewsets.ModelViewSet):
    serializer_class = UserPreferencesSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        if self.request.user.is_staff:
            return UserPreferences.objects.all()
        return UserPreferences.objects.filter(user=self.request.user)

    def perform_create(self, serializer):
        if serializer.validated_data.get("user") is None:
            serializer.validated_data["user"] = self.request.user
        serializer.save()

    @action(detail=False, methods=["get", "patch"])
    def my_preferences(self, request):
        if request.method == "GET":
            try:
                prefs = UserPreferences.objects.get(user=request.user)
                serializer = self.get_serializer(prefs)
                return Response(serializer.data)
            except UserPreferences.DoesNotExist:
                return Response({"detail": "No preferences set yet"}, status=status.HTTP_404_NOT_FOUND)
        else:
            try:
                prefs = UserPreferences.objects.get(user=request.user)
                serializer = self.get_serializer(prefs, data=request.data, partial=True)
                serializer.is_valid(raise_exception=True)
                serializer.save()
                return Response(serializer.data)
            except UserPreferences.DoesNotExist:
                serializer = self.get_serializer(data={**request.data, "user": request.user.id})
                serializer.is_valid(raise_exception=True)
                serializer.save()
                return Response(serializer.data, status=status.HTTP_201_CREATED)


class ChatbotAnalyticsViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = ChatbotAnalyticsSerializer
    permission_classes = [IsAdminOrReadOnly]
    queryset = ChatbotAnalytics.objects.all()

    @action(detail=False, methods=["get"])
    def overview(self, request):
        today = date.today()
        try:
            today_analytics = ChatbotAnalytics.objects.get(date=today)
        except ChatbotAnalytics.DoesNotExist:
            today_analytics = None

        total_sessions = ChatSession.objects.count()
        total_messages = ChatMessage.objects.count()
        unique_users = ChatSession.objects.values("user").distinct().count()

        return Response({
            "today": ChatbotAnalyticsSerializer(today_analytics).data if today_analytics else None,
            "total_sessions": total_sessions,
            "total_messages": total_messages,
            "unique_users": unique_users,
        })


class ChatbotAIView(viewsets.GenericViewSet):
    permission_classes = [permissions.AllowAny]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        model = os.environ.get("OLLAMA_MODEL", "llama3.2")
        self.ai_service = FoodChatbotAI(model=model)

    def _get_or_create_session(self, request, session_id=None):
        if session_id:
            try:
                import uuid
                session_uuid = uuid.UUID(session_id) if isinstance(session_id, str) else session_id
                return ChatSession.objects.get(session_id=session_uuid)
            except (ValueError, ChatSession.DoesNotExist):
                pass

        user = request.user if request.user.is_authenticated else None
        session = ChatSession.objects.create(user=user)
        return session

    def _update_analytics(self, search_query=None):
        today = date.today()
        analytics, created = ChatbotAnalytics.objects.get_or_create(date=today)
        analytics.total_sessions = ChatSession.objects.filter(created_at=today).count()
        analytics.active_users = ChatSession.objects.filter(
            created_at=today, is_active=True
        ).values("user").distinct().count()
        analytics.total_messages = ChatMessage.objects.filter(timestamp__date=today).count()
        analytics.unique_users = ChatSession.objects.filter(created_at=today).values("user").distinct().count()

        if search_query:
            if not analytics.top_searches:
                analytics.top_searches = []
            top_searches = analytics.top_searches
            for item in top_searches:
                if item.get("query") == search_query:
                    item["count"] += 1
                    break
            else:
                top_searches.append({"query": search_query, "count": 1})
            analytics.top_searches = sorted(top_searches, key=lambda x: x["count"], reverse=True)[:10]

        analytics.save()

    def _search_products(self, query, user_preferences=None):
        qs = FoodProduct.objects.filter(is_available=True, stock__gt=0)
        if query:
            qs = qs.filter(
                Q(name__icontains=query) |
                Q(ingredients__icontains=query) |
                Q(description__icontains=query)
            )

        if user_preferences:
            if user_preferences.budget_min:
                qs = qs.filter(price__gte=user_preferences.budget_min)
            if user_preferences.budget_max:
                qs = qs.filter(price__lte=user_preferences.budget_max)
            if user_preferences.preferred_categories.exists():
                qs = qs.filter(
                    Q(category__in=user_preferences.preferred_categories.all()) |
                    Q(categories__in=user_preferences.preferred_categories.all())
                )
            if user_preferences.allergies:
                allergy_keywords = user_preferences.allergies.lower().split(",")
                for allergy in allergy_keywords:
                    qs = qs.exclude(ingredients__icontains=allergy.strip())

        return qs.distinct()[:10]

    def _get_recommendations(self, user_preferences=None):
        qs = FoodProduct.objects.filter(is_available=True, stock__gt=0)

        if user_preferences:
            if user_preferences.budget_min:
                qs = qs.filter(price__gte=user_preferences.budget_min)
            if user_preferences.budget_max:
                qs = qs.filter(price__lte=user_preferences.budget_max)
            if user_preferences.preferred_categories.exists():
                qs = qs.filter(
                    Q(category__in=user_preferences.preferred_categories.all()) |
                    Q(categories__in=user_preferences.preferred_categories.all())
                )
            if user_preferences.allergies:
                allergy_keywords = user_preferences.allergies.lower().split(",")
                for allergy in allergy_keywords:
                    qs = qs.exclude(ingredients__icontains=allergy.strip())

        return qs.order_by("-rating", "-rating_count")[:8]

    def _understand_intent(self, message):
        message_lower = message.lower()

        intent_patterns = {
            "search": ["show", "find", "search", "looking for", "want", "need", "get"],
            "vegetarian": ["vegetarian", "veg", "no meat", "plant-based"],
            "non_vegetarian": ["non-veg", "non vegetarian", "meat", "chicken", "mutton"],
            "budget": ["budget", "cheap", "affordable", "under", "less than", "price"],
            "popular": ["popular", "trending", "best", "top rated", "famous"],
            "category": ["category", "type", "kind", "what kind"],
            "help": ["help", "how", "what can you do", "assist"],
            "greeting": ["hello", "hi", "hey", "good morning", "good evening"],
        }

        for intent, patterns in intent_patterns.items():
            for pattern in patterns:
                if pattern in message_lower:
                    return intent

        return "search"

    def _extract_search_query(self, message):
        message_lower = message.lower()
        stop_words = ["show", "find", "search", "looking for", "want", "need", "get", "i", "me", "please", "can you"]
        query = message_lower
        for word in stop_words:
            query = query.replace(word, "")
        return query.strip()

    def _extract_budget(self, message):
        import re
        budget_match = re.search(r'(\d+)', message)
        if budget_match:
            return int(budget_match.group(1))
        return None

    def _generate_response(self, intent, message, user_preferences, session):
        user = session.user
        response = {"message": "", "products": [], "suggestions": []}

        if intent == "greeting":
            response["message"] = (
                "Hello! 👋 I'm your AI food shopping assistant. "
                "I can help you find delicious food, recommend dishes based on your preferences, "
                "and answer questions about our menu. What would you like to eat today?"
            )
            response["suggestions"] = [
                "Show me vegetarian options",
                "What's under ₹200?",
                "Popular dishes",
                "Help"
            ]

        elif intent == "help":
            response["message"] = (
                "I can help you with:\n"
                "• 🍽️ Find specific dishes or food items\n"
                "• 🥗 Filter by vegetarian/non-vegetarian\n"
                "• 💰 Find food within your budget\n"
                "• ⭐ Browse popular and trending dishes\n"
                "• 📋 Explore different categories\n"
                "• 🎯 Get personalized recommendations\n\n"
                "Just ask me anything about food!"
            )
            response["suggestions"] = [
                "Show me vegetarian options",
                "What's popular?",
                "Find pizza",
                "Help"
            ]

        elif intent == "vegetarian":
            products = self._search_products("", user_preferences).filter(is_veg=True)
            response["message"] = f"Here are {products.count()} vegetarian options for you:"
            response["products"] = self._serialize_products(products[:8])
            response["suggestions"] = [
                "Show me non-vegetarian options",
                "What's under ₹200?",
                "Popular dishes"
            ]

        elif intent == "non_vegetarian":
            products = self._search_products("", user_preferences).filter(is_veg=False)
            response["message"] = f"Here are {products.count()} non-vegetarian options for you:"
            response["products"] = self._serialize_products(products[:8])
            response["suggestions"] = [
                "Show me vegetarian options",
                "What's under ₹200?",
                "Popular dishes"
            ]

        elif intent == "budget":
            budget = self._extract_budget(message)
            if budget:
                if user_preferences:
                    products = self._search_products("", user_preferences).filter(price__lte=budget)
                else:
                    products = FoodProduct.objects.filter(is_available=True, stock__gt=0, price__lte=budget)
                response["message"] = f"Here are dishes under ₹{budget}:"
                response["products"] = self._serialize_products(products[:8])
            else:
                response["message"] = "I can help you find food within your budget. Please specify your budget (e.g., 'under 200' or 'what's under ₹300?')"
            response["suggestions"] = [
                "What's under ₹200?",
                "What's under ₹500?",
                "Show me vegetarian options"
            ]

        elif intent == "popular":
            products = FoodProduct.objects.filter(is_available=True, stock__gt=0).order_by("-rating", "-rating_count")
            response["message"] = "Here are our most popular dishes:"
            response["products"] = self._serialize_products(products[:8])
            response["suggestions"] = [
                "Show me vegetarian options",
                "What's under ₹200?",
                "Find pizza"
            ]

        elif intent == "category":
            categories = Category.objects.annotate(product_count=Count("products", distinct=True) + Count("extra_products", distinct=True))
            category_list = "\n".join([f"• {c.name} ({c.product_count} items)" for c in categories[:10]])
            response["message"] = f"Here are our food categories:\n{category_list}\n\nType a category name to see dishes in that category."
            response["suggestions"] = [
                "Show me breakfast items",
                "Show me lunch items",
                "Show me desserts"
            ]

        elif intent == "search":
            query = self._extract_search_query(message)
            if query:
                products = self._search_products(query, user_preferences)
                if products.exists():
                    response["message"] = f"I found {products.count()} dishes matching '{query}':"
                    response["products"] = self._serialize_products(products[:8])
                    self._update_analytics(search_query=query)
                else:
                    response["message"] = f"I couldn't find any dishes matching '{query}'. Would you like me to show you popular dishes instead?"
                    response["suggestions"] = ["Show me popular dishes", "Show me vegetarian options"]
            else:
                response["message"] = "What would you like to eat? You can search for specific dishes, browse categories, or ask for recommendations."
                response["suggestions"] = [
                    "Show me vegetarian options",
                    "What's under ₹200?",
                    "Popular dishes"
                ]

        else:
            response["message"] = "I'm not sure I understood that. Can you rephrase your question? I can help you find food, show popular dishes, or browse categories."
            response["suggestions"] = [
                "Show me vegetarian options",
                "What's under ₹200?",
                "Help"
            ]

        return response

    def _serialize_products(self, products):
        from food.serializers import FoodProductSerializer
        serializer = FoodProductSerializer(products, many=True)
        return serializer.data

    @action(detail=False, methods=["post"])
    def chat(self, request):
        try:
            serializer = ChatRequestSerializer(data=request.data)
            serializer.is_valid(raise_exception=True)

            message = serializer.validated_data["message"]
            session_id = serializer.validated_data.get("session_id")

            session = self._get_or_create_session(request, session_id)

            user_message = ChatMessage.objects.create(
                session=session,
                sender="user",
                message=message
            )

            user_preferences = None
            if session.user:
                try:
                    user_preferences = UserPreferences.objects.get(user=session.user)
                except UserPreferences.DoesNotExist:
                    pass

            # Use AI service for generating response (with fallback)
            ai_message = self.ai_service.generate_response(message, user_preferences)

            # Get relevant products based on the query
            products = self.ai_service.get_food_recommendations(message, user_preferences)
            serialized_products = self._serialize_products(products)

            # Generate suggestions based on context
            suggestions = self._generate_suggestions(message)

            bot_message = ChatMessage.objects.create(
                session=session,
                sender="bot",
                message=ai_message,
                metadata={
                    "products": serialized_products,
                    "suggestions": suggestions
                }
            )

            self._update_analytics(search_query=message)

            return Response({
                "session_id": str(session.session_id),
                "message": ai_message,
                "products": serialized_products,
                "suggestions": suggestions,
                "timestamp": bot_message.timestamp.isoformat()
            })
        except Exception as e:
            import traceback
            print(f"Chat error: {e}")
            traceback.print_exc()
            return Response(
                {"error": str(e)},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )

    def _generate_suggestions(self, message):
        """Generate contextual suggestions based on the message"""
        message_lower = message.lower()

        if any(keyword in message_lower for keyword in ["vegetarian", "veg"]):
            return ["Show me non-vegetarian options", "What's under ₹200?", "Popular dishes"]
        elif any(keyword in message_lower for keyword in ["non-vegetarian", "non veg", "meat"]):
            return ["Show me vegetarian options", "What's under ₹200?", "Popular dishes"]
        elif any(keyword in message_lower for keyword in ["under", "budget", "cheap", "₹"]):
            return ["What's under ₹200?", "What's under ₹500?", "Show me vegetarian options"]
        elif any(keyword in message_lower for keyword in ["popular", "trending", "best"]):
            return ["Show me vegetarian options", "What's under ₹200?", "Find pizza"]
        else:
            return ["Show me vegetarian options", "What's under ₹200?", "Popular dishes", "Help"]
