"""Settings for a future HTTPS deployment. Deployment is not part of Foundation."""

import os

from django.core.exceptions import ImproperlyConfigured

from .base import *  # noqa: F403
from .base import ALLOWED_HOSTS, SECRET_KEY, SMS_BACKEND

if not SECRET_KEY or SECRET_KEY.startswith("local-"):
    raise ImproperlyConfigured("Set a strong DJANGO_SECRET_KEY before production startup.")
if not ALLOWED_HOSTS:
    raise ImproperlyConfigured("Set DJANGO_ALLOWED_HOSTS before production startup.")
if SMS_BACKEND == "fake":
    raise ImproperlyConfigured("Fake SMS is forbidden in production.")
if os.getenv("VERCEL") and not os.getenv("DATABASE_URL"):
    raise ImproperlyConfigured(
        "Set DATABASE_URL for Vercel; its filesystem cannot hold a database."
    )
if os.getenv("VERCEL") and os.getenv("MEDIA_STORAGE") != "vercel_blob":
    raise ImproperlyConfigured("Set MEDIA_STORAGE=vercel_blob for Vercel uploads.")
if os.getenv("MEDIA_STORAGE") == "vercel_blob" and not os.getenv("BLOB_READ_WRITE_TOKEN"):
    raise ImproperlyConfigured("Set BLOB_READ_WRITE_TOKEN for persistent images.")

CSRF_TRUSTED_ORIGINS = [
    origin.strip()
    for origin in os.getenv("DJANGO_CSRF_TRUSTED_ORIGINS", "").split(",")
    if origin.strip()
]
if os.getenv("VERCEL_URL"):
    CSRF_TRUSTED_ORIGINS.append(f"https://{os.environ['VERCEL_URL']}")
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SECURE_SSL_REDIRECT = True
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
SECURE_HSTS_SECONDS = 31536000
SECURE_HSTS_INCLUDE_SUBDOMAINS = True
SECURE_HSTS_PRELOAD = False
