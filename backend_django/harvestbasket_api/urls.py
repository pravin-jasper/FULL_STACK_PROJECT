"""Root URL configuration for HarvestBasket Django REST Framework API."""
from django.conf import settings
from django.conf.urls.static import static
from django.urls import include, path
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response


@api_view(['GET'])
@permission_classes([AllowAny])
def health_check(_request):
    return Response({'status': 'ok', 'backend': 'django-rest-framework', 'database': 'sqlite3'})


urlpatterns = [
    path('api/health/', health_check, name='api-health'),
    path('api/', include('core_api.urls')),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
