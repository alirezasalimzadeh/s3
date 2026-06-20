"""
Development settings — local MinIO + local Postgres.

Run with (the default):  DJANGO_SETTINGS_MODULE=s3.settings.development
"""

from .base import *  # noqa: F401,F403
from .base import env

DEBUG = env.bool("DJANGO_DEBUG", default=True)

ALLOWED_HOSTS = env.list(
    "DJANGO_ALLOWED_HOSTS", default=["localhost", "127.0.0.1", "0.0.0.0"]
)

# In development, static files are served locally by Django; only MEDIA goes to
# MinIO. This keeps the dev loop fast and mirrors the "separate MEDIA/STATIC
# storage strategy" (media -> object storage, static -> local/CDN).
STORAGES["staticfiles"] = {  # noqa: F405
    "BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage",
}

# Be loud about email/log in dev.
EMAIL_BACKEND = "django.core.mail.backends.console.EmailBackend"

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"console": {"class": "logging.StreamHandler"}},
    "root": {"handlers": ["console"], "level": "INFO"},
    "loggers": {
        # Surface boto3/botocore transport issues during local testing.
        "botocore": {"level": "WARNING"},
        "files": {"handlers": ["console"], "level": "DEBUG", "propagate": False},
    },
}
