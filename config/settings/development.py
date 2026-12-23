from .base import *  # noqa: F401,F403
from .base import env

DEBUG = env.bool("DEBUG", default=True)
ALLOWED_HOSTS = env.list("ALLOWED_HOSTS", default=["localhost", "127.0.0.1"])

# Password reset emails are printed to the console in development.
EMAIL_BACKEND = "django.core.mail.backends.console.EmailBackend"
