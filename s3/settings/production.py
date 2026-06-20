"""
Production settings.

Same storage code as development — the ONLY difference needed to target real
AWS S3 instead of MinIO is the environment (unset AWS_S3_ENDPOINT_URL, point the
bucket names + credentials at AWS). See README "Migrating to AWS S3".

Run with:  DJANGO_SETTINGS_MODULE=s3.settings.production
"""

from .base import *  # noqa: F401,F403
from .base import env

DEBUG = False

# Must be provided explicitly in production.
ALLOWED_HOSTS = env.list("DJANGO_ALLOWED_HOSTS")
SECRET_KEY = env("DJANGO_SECRET_KEY")

# --- Static files served from the dedicated S3/MinIO static bucket ---
STORAGES["staticfiles"] = {  # noqa: F405
    "BACKEND": "files.storage_backends.StaticStorage",
}

# --- Security hardening ---
SECURE_SSL_REDIRECT = env.bool("DJANGO_SECURE_SSL_REDIRECT", default=True)
SECURE_HSTS_SECONDS = env.int("DJANGO_SECURE_HSTS_SECONDS", default=31536000)
SECURE_HSTS_INCLUDE_SUBDOMAINS = True
SECURE_HSTS_PRELOAD = True
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
SECURE_CONTENT_TYPE_NOSNIFF = True
X_FRAME_OPTIONS = "DENY"

CSRF_TRUSTED_ORIGINS = env.list("DJANGO_CSRF_TRUSTED_ORIGINS", default=[])

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"console": {"class": "logging.StreamHandler"}},
    "root": {"handlers": ["console"], "level": "WARNING"},
    "loggers": {
        "files": {"handlers": ["console"], "level": "INFO", "propagate": False},
    },
}
