"""
Base settings shared by every environment.

Everything that differs between local MinIO and cloud AWS S3 is read from the
environment (see ``.env`` / ``.env.example``). The storage layer is therefore
fully *backend-agnostic*: switching from MinIO to AWS S3 is purely an
environment-variable change (unset ``AWS_S3_ENDPOINT_URL`` and point the bucket
names + credentials at AWS). No Python code changes are required.
"""

from pathlib import Path

import environ

# ---------------------------------------------------------------------------
# Paths & environment loading
# ---------------------------------------------------------------------------
# BASE_DIR = .../s3  (the project root that contains manage.py)
BASE_DIR = Path(__file__).resolve().parent.parent.parent

env = environ.Env()

# Load .env if present (local dev / docker). In real production you would
# inject the variables through the orchestrator instead of a file.
_env_file = BASE_DIR / ".env"
if _env_file.exists():
    environ.Env.read_env(str(_env_file))

# ---------------------------------------------------------------------------
# Core
# ---------------------------------------------------------------------------
SECRET_KEY = env("DJANGO_SECRET_KEY", default="dev-insecure-change-me")
DEBUG = env.bool("DJANGO_DEBUG", default=False)
ALLOWED_HOSTS = env.list("DJANGO_ALLOWED_HOSTS", default=["localhost", "127.0.0.1"])

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    # Third-party
    "rest_framework",
    "storages",
    # Local
    "files",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "s3.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "s3.wsgi.application"
ASGI_APPLICATION = "s3.asgi.application"

# ---------------------------------------------------------------------------
# Database (PostgreSQL via psycopg 3)
# ---------------------------------------------------------------------------
# DATABASE_URL e.g. postgres://user:pass@localhost:5432/s3storage
DATABASES = {
    "default": env.db_url(
        "DATABASE_URL",
        default="postgres://s3user:s3password@localhost:5432/s3storage",
    ),
}
DATABASES["default"].setdefault("CONN_MAX_AGE", env.int("DB_CONN_MAX_AGE", default=60))

# ---------------------------------------------------------------------------
# Auth / passwords / i18n
# ---------------------------------------------------------------------------
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "en-us"
TIME_ZONE = "UTC"
USE_I18N = True
USE_TZ = True

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# ===========================================================================
# OBJECT STORAGE  (django-storages + boto3 -> MinIO / AWS S3)
# ===========================================================================
# Generic S3 configuration. These names are the django-storages canonical
# settings; the S3Boto3Storage subclasses in files/storage_backends.py inherit
# them automatically.

# Credentials
AWS_ACCESS_KEY_ID = env("AWS_ACCESS_KEY_ID", default="")
AWS_SECRET_ACCESS_KEY = env("AWS_SECRET_ACCESS_KEY", default="")

# Endpoint:
#   - Set to http://localhost:9000 (or http://minio:9000) for MinIO.
#   - Leave UNSET / empty for real AWS S3 (boto3 then uses the AWS endpoints).
AWS_S3_ENDPOINT_URL = env("AWS_S3_ENDPOINT_URL", default=None) or None

AWS_S3_REGION_NAME = env("AWS_S3_REGION_NAME", default="us-east-1")

# MinIO requires path-style addressing (bucket in the path, not the host).
# AWS S3 also accepts path-style, so this is safe in both worlds.
AWS_S3_ADDRESSING_STYLE = env("AWS_S3_ADDRESSING_STYLE", default="path")

# Signature v4 is required for presigned URLs / MinIO.
AWS_S3_SIGNATURE_VERSION = "s3v4"

# Bucket names (separate buckets for private media, public media and static).
AWS_STORAGE_BUCKET_NAME_PRIVATE = env("AWS_STORAGE_BUCKET_NAME_PRIVATE", default="media-private")
AWS_STORAGE_BUCKET_NAME_PUBLIC = env("AWS_STORAGE_BUCKET_NAME_PUBLIC", default="media-public")
AWS_STORAGE_BUCKET_NAME_STATIC = env("AWS_STORAGE_BUCKET_NAME_STATIC", default="static")

# The "default" storage's bucket (django-storages reads AWS_STORAGE_BUCKET_NAME).
AWS_STORAGE_BUCKET_NAME = AWS_STORAGE_BUCKET_NAME_PRIVATE

# Never overwrite silently; never apply per-object ACLs by default (MinIO and
# modern AWS "bucket owner enforced" both prefer bucket policies over ACLs).
AWS_S3_FILE_OVERWRITE = False
AWS_DEFAULT_ACL = None
AWS_QUERYSTRING_AUTH = True  # default storage (private) -> presigned URLs

# Default presigned-URL lifetime, in seconds.
AWS_QUERYSTRING_EXPIRE = env.int("AWS_QUERYSTRING_EXPIRE", default=3600)

# Optional public-facing endpoint used when generating browser-reachable URLs
# while Django itself talks to an internal endpoint (e.g. inside Docker the app
# uploads via http://minio:9000 but a browser must hit http://localhost:9000).
# Empty -> reuse AWS_S3_ENDPOINT_URL.
AWS_S3_PUBLIC_ENDPOINT_URL = env("AWS_S3_PUBLIC_ENDPOINT_URL", default="") or None

# Default storage routing (Django 5 STORAGES API).
# "public" is a custom alias resolved via django.core.files.storage.storages.
STORAGES = {
    "default": {"BACKEND": "files.storage_backends.PrivateMediaStorage"},
    "public": {"BACKEND": "files.storage_backends.PublicMediaStorage"},
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
}

# ---------------------------------------------------------------------------
# Static files (overridden in production to use the S3 static bucket)
# ---------------------------------------------------------------------------
STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"

# ===========================================================================
# Upload validation rules (size limits + allowed extensions per category)
# ===========================================================================
MB = 1024 * 1024

FILE_CATEGORY_RULES = {
    "image": {
        "extensions": env.list("UPLOAD_IMAGE_EXTENSIONS", default=["jpg", "jpeg", "png", "webp"]),
        "max_size": env.int("UPLOAD_IMAGE_MAX_MB", default=10) * MB,
    },
    "pdf": {
        "extensions": env.list("UPLOAD_PDF_EXTENSIONS", default=["pdf"]),
        "max_size": env.int("UPLOAD_PDF_MAX_MB", default=25) * MB,
    },
    "video": {
        "extensions": env.list("UPLOAD_VIDEO_EXTENSIONS", default=["mp4", "mov"]),
        "max_size": env.int("UPLOAD_VIDEO_MAX_MB", default=500) * MB,
    },
}

# Bytes read per chunk when streaming large files back to clients.
FILE_STREAM_CHUNK_SIZE = env.int("FILE_STREAM_CHUNK_SIZE", default=8 * 1024)

# ---------------------------------------------------------------------------
# Django REST Framework
# ---------------------------------------------------------------------------
REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "rest_framework.authentication.SessionAuthentication",
        "rest_framework.authentication.BasicAuthentication",
    ],
    "DEFAULT_PERMISSION_CLASSES": [
        "rest_framework.permissions.IsAuthenticated",
    ],
    "DEFAULT_PARSER_CLASSES": [
        "rest_framework.parsers.JSONParser",
        "rest_framework.parsers.MultiPartParser",
        "rest_framework.parsers.FormParser",
    ],
    "DEFAULT_PAGINATION_CLASS": "rest_framework.pagination.PageNumberPagination",
    "PAGE_SIZE": 25,
}
