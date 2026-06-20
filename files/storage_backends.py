"""
S3-compatible storage backends (django-storages + boto3).

Three backends, one per bucket / access model. They are thin subclasses of
``S3Boto3Storage`` — all connection details (endpoint, region, credentials,
addressing/signature style) come from the generic ``AWS_*`` settings in
``s3.settings.base`` and therefore work unchanged against **MinIO** locally and
**AWS S3** in the cloud.

  PrivateMediaStorage  default storage. Objects are private; ``.url()`` returns
                       a time-limited *presigned* URL (querystring auth).
  PublicMediaStorage   public bucket (anonymous download policy set by the
                       ``createbuckets`` job); ``.url()`` returns a direct URL.
  StaticStorage        separate bucket for collected static assets (production).

Because the bucket name is the only thing that differs per backend, each class
just pins ``bucket_name`` from settings.
"""

from django.conf import settings
from storages.backends.s3 import S3Storage


class PrivateMediaStorage(S3Storage):
    """Private user media — served via presigned URLs."""

    default_acl = None
    querystring_auth = True          # -> .url() is a signed, expiring URL
    file_overwrite = False
    location = "media"

    def __init__(self, **kwargs):
        kwargs.setdefault("bucket_name", settings.AWS_STORAGE_BUCKET_NAME_PRIVATE)
        super().__init__(**kwargs)


class PublicMediaStorage(S3Storage):
    """Public media — direct (non-expiring) URLs from a public-read bucket."""

    default_acl = None               # access granted by bucket policy, not ACLs
    querystring_auth = False         # -> .url() is a plain, shareable URL
    file_overwrite = False
    location = "media"

    def __init__(self, **kwargs):
        kwargs.setdefault("bucket_name", settings.AWS_STORAGE_BUCKET_NAME_PUBLIC)
        super().__init__(**kwargs)

    def url(self, name, parameters=None, expire=None, http_method=None):
        """Prefer a browser-reachable public endpoint when one is configured.

        Inside Docker, Django talks to MinIO at ``http://minio:9000`` but a
        browser must use ``http://localhost:9000``. ``AWS_S3_PUBLIC_ENDPOINT_URL``
        lets us rewrite the host for public links without changing the upload
        endpoint. (No effect on AWS, where the two are identical.)
        """
        url = super().url(name, parameters=parameters, expire=expire, http_method=http_method)
        public = getattr(settings, "AWS_S3_PUBLIC_ENDPOINT_URL", None)
        internal = getattr(settings, "AWS_S3_ENDPOINT_URL", None)
        if public and internal and url.startswith(internal):
            url = public.rstrip("/") + url[len(internal.rstrip("/")):]
        return url


class StaticStorage(S3Storage):
    """Collected static files (CSS/JS/img) — public, long-lived."""

    default_acl = None
    querystring_auth = False
    location = "static"

    def __init__(self, **kwargs):
        kwargs.setdefault("bucket_name", settings.AWS_STORAGE_BUCKET_NAME_STATIC)
        super().__init__(**kwargs)
