"""WSGI config for HarvestBasket Django REST API."""
import os
from django.core.wsgi import get_wsgi_application

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'harvestbasket_api.settings')
application = get_wsgi_application()
