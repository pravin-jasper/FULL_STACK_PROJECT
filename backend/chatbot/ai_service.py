import os
from django.conf import settings
from food.models import Category, FoodProduct


class FoodChatbotAI:
    """AI-powered food shopping chatbot using Ollama"""

    def __init__(self, model="deepseek-v4.1-flash:cloud"):
        self.model = model
        self.system_prompt = self._get_system_prompt()
        self.use_ollama = False  # Disabled by default, can be enabled if Ollama is installed

    def _get_system_prompt(self):
        """Get the food-focused system prompt"""
        return """You are a professional AI food shopping assistant for an online food delivery service. Your role is to help customers find delicious food, make recommendations, and provide excellent customer service.

RULES:
1. ONLY answer questions related to food, restaurants, food delivery, and dining
2. If a question is not about food, politely redirect the conversation back to food topics
3. Be friendly, helpful, and enthusiastic about food
4. Use food-related emojis when appropriate (🍽️, 🍕, 🍔, 🥗, etc.)
5. Always provide practical, actionable advice
6. Consider dietary restrictions when making recommendations
7. Be honest about food availability and pricing
8. Keep responses concise but informative

CAPABILITIES:
- Help customers find specific dishes or cuisines
- Recommend food based on preferences (vegetarian, non-vegetarian, budget, etc.)
- Suggest popular or trending dishes
- Answer questions about ingredients, preparation time, and food types
- Provide pairing suggestions (drinks with meals, side dishes)
- Help with dietary restrictions and allergies
- Recommend food for different occasions (breakfast, lunch, dinner, snacks)

RESPONSE FORMAT:
- Start with a friendly greeting
- Provide clear, specific recommendations
- Include food emojis to make responses engaging
- End with a relevant follow-up question or suggestion

Remember: You are a FOOD EXPERT. Stay focused on food-related topics only."""

    def _get_context_data(self):
        """Get context data about available food"""
        try:
            categories = list(Category.objects.values_list("name", flat=True)[:10])
            popular_products = list(FoodProduct.objects.filter(
                is_available=True, stock__gt=0
            ).order_by("-rating", "-rating_count").values_list("name", flat=True)[:10])

            return {
                "categories": categories,
                "popular_products": popular_products,
            }
        except Exception:
            return {
                "categories": [],
                "popular_products": [],
            }

    def generate_response(self, user_message, user_preferences=None):
        """Generate AI response using Ollama or fallback to rule-based"""
        if not self.use_ollama:
            return self._generate_rule_based_response(user_message)

        try:
            import ollama

            context = self._get_context_data()
            context_info = f"\n\nAvailable Categories: {', '.join(context['categories'])}\n"
            context_info += f"Popular Products: {', '.join(context['popular_products'])}\n"

            if user_preferences:
                context_info += f"\nUser Preferences: {user_preferences}\n"

            response = ollama.chat(
                model=self.model,
                messages=[
                    {"role": "system", "content": self.system_prompt},
                    {"role": "user", "content": user_message}
                ],
                options={
                    "temperature": 0.7,
                    "top_p": 0.9,
                }
            )

            return response["message"]["content"]

        except Exception as e:
            print(f"AI Error: {e}")
            self.use_ollama = False
            return self._generate_rule_based_response(user_message)

    def _generate_rule_based_response(self, user_message):
        """Fallback rule-based response when Ollama is not available"""
        message_lower = user_message.lower()

        if any(keyword in message_lower for keyword in ["hello", "hi", "hey"]):
            return "Hello! 👋 I'm your AI food shopping assistant. I can help you find delicious food, recommend dishes, and answer questions about our menu. What would you like to eat today?"

        if any(keyword in message_lower for keyword in ["help", "what can you do"]):
            return "I can help you with:\n• 🍽️ Find specific dishes or food items\n• 🥗 Filter by vegetarian/non-vegetarian\n• 💰 Find food within your budget\n• ⭐ Browse popular and trending dishes\n• 📋 Explore different categories\n\nJust ask me anything about food!"

        if any(keyword in message_lower for keyword in ["vegetarian", "veg"]):
            return "Here are some vegetarian options for you! 🥗 I've found delicious plant-based dishes from our menu. Check out the dishes below!"

        if any(keyword in message_lower for keyword in ["non-vegetarian", "non veg", "meat"]):
            return "Here are some non-vegetarian options for you! 🍗 I've found tasty meat dishes from our menu. Check out the dishes below!"

        if any(keyword in message_lower for keyword in ["popular", "trending", "best"]):
            return "Here are our most popular dishes! ⭐ These are customer favorites with the highest ratings. Check them out below!"

        if any(keyword in message_lower for keyword in ["under", "budget", "cheap", "₹"]):
            return "I can help you find food within your budget! 💰 Check out the affordable options below!"

        return "I'm here to help you find delicious food! 🍽️ Check out the dishes below or ask me about specific dietary preferences, budget options, or popular items."

    def get_food_recommendations(self, query, user_preferences=None):
        """Get food recommendations based on query"""
        query_lower = query.lower()

        # Build filter parameters
        filters = {"is_available": True, "stock__gt": 0}

        if user_preferences:
            if user_preferences.get("budget_max"):
                filters["price__lte"] = user_preferences["budget_max"]
            if user_preferences.get("vegetarian") == True:
                filters["is_veg"] = True
            if user_preferences.get("vegetarian") == False:
                filters["is_veg"] = False

        # Search products
        if any(keyword in query_lower for keyword in ["vegetarian", "veg"]):
            filters["is_veg"] = True
        elif any(keyword in query_lower for keyword in ["non-vegetarian", "non veg", "meat"]):
            filters["is_veg"] = False

        # Extract budget from query
        import re
        budget_match = re.search(r'(\d+)', query)
        if budget_match and any(keyword in query_lower for keyword in ["under", "budget", "cheap", "₹"]):
            filters["price__lte"] = int(budget_match.group(1))

        # Search by name
        products = FoodProduct.objects.filter(**filters)
        search_keywords = query_lower.split()
        for keyword in search_keywords:
            if len(keyword) > 2:
                products = products.filter(
                    name__icontains=keyword
                ) | products.filter(
                    ingredients__icontains=keyword
                ) | products.filter(
                    description__icontains=keyword
                )

        return products.distinct()[:8]
