import os

from django.core.wsgi import get_wsgi_application

# Default to production settings so a misconfigured server never runs in debug mode.
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.production")

application = get_wsgi_application()
