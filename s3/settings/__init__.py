# Settings package.
#
# Pick an environment via the DJANGO_SETTINGS_MODULE environment variable:
#   - s3.settings.development  (default for manage.py / wsgi / asgi)
#   - s3.settings.production
#
# `base.py` holds everything shared and reads configuration from the
# environment (.env) so that the SAME code runs against MinIO locally and
# against AWS S3 in the cloud — only environment variables change.
