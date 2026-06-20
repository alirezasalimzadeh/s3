"""
Storage service layer.

Pure functions that wrap the storage backends with the behaviour the API and
admin need: choosing the right backend per visibility, generating signed /
public URLs, and streaming objects back with HTTP Range support (for large
video). Keeping this logic out of the views/models makes it reusable and
testable, and keeps the MinIO <-> AWS switch a configuration concern only.
"""

import logging

from django.conf import settings
from django.core.files.storage import storages
from django.http import StreamingHttpResponse

from . import validators

logger = logging.getLogger(__name__)

PRIVATE = "private"
PUBLIC = "public"


# --------------------------------------------------------------------------- #
# Backend selection
# --------------------------------------------------------------------------- #
def get_private_storage():
    return storages["default"]


def get_public_storage():
    return storages["public"]


def storage_for_visibility(visibility):
    """Return the storage backend (and therefore bucket) for a visibility."""
    return get_public_storage() if visibility == PUBLIC else get_private_storage()


def categorize(filename):
    """Map a filename to a category ('image'/'pdf'/'video'), or None."""
    return validators.category_for_extension(validators.extension_of(filename))


# --------------------------------------------------------------------------- #
# S3 key helpers
# --------------------------------------------------------------------------- #
def _full_key(storage, name):
    """Resolve the absolute object key (including the storage ``location``).

    ``_normalize_name`` joins the storage ``location`` with the field's
    relative name, giving the exact key boto3 needs for get_object/head_object.
    """
    return storage._normalize_name(name)


def object_exists(stored_file):
    """True if the underlying object is present in the bucket (bucket sync check)."""
    if not stored_file.file:
        return False
    storage = stored_file.file.storage
    return storage.exists(stored_file.file.name)


# --------------------------------------------------------------------------- #
# Signed / public URLs
# --------------------------------------------------------------------------- #
def presigned_url(stored_file, expire=None, download=False):
    """Return a URL for the object.

    * Private files -> a time-limited **presigned** URL (expires after
      ``expire`` seconds, default ``AWS_QUERYSTRING_EXPIRE``).
    * Public files  -> a plain, shareable URL.

    ``download=True`` adds a Content-Disposition attachment header so the
    browser downloads with the original filename instead of rendering inline.
    """
    storage = stored_file.file.storage
    name = stored_file.file.name

    parameters = None
    if download:
        parameters = {
            "ResponseContentDisposition": (
                f'attachment; filename="{stored_file.original_filename}"'
            )
        }

    # Only the private (querystring_auth) backend supports presign parameters.
    if getattr(storage, "querystring_auth", False):
        return storage.url(name, parameters=parameters, expire=expire)
    return storage.url(name)


# --------------------------------------------------------------------------- #
# Range-aware streaming (for large files / video scrubbing)
# --------------------------------------------------------------------------- #
def _parse_range(range_header, size):
    """Parse a single 'bytes=start-end' header. Returns (start, end) or None."""
    if not range_header or not range_header.startswith("bytes="):
        return None
    spec = range_header.split("=", 1)[1].split(",")[0].strip()
    start_s, _, end_s = spec.partition("-")
    try:
        if start_s == "":
            # suffix range: last N bytes
            length = int(end_s)
            if length <= 0:
                return None
            start = max(0, size - length)
            end = size - 1
        else:
            start = int(start_s)
            end = int(end_s) if end_s else size - 1
    except ValueError:
        return None
    end = min(end, size - 1)
    if start > end:
        return None
    return start, end


def stream_file(stored_file, range_header=None):
    """Stream an object straight from S3/MinIO to the client.

    Supports HTTP Range requests (206 Partial Content) so browsers can seek
    within large video files without downloading the whole object. The bytes
    are proxied chunk-by-chunk — the file is never fully buffered in memory.
    """
    storage = stored_file.file.storage
    client = storage.connection.meta.client
    bucket = storage.bucket_name
    key = _full_key(storage, stored_file.file.name)
    chunk_size = getattr(settings, "FILE_STREAM_CHUNK_SIZE", 8 * 1024)
    size = stored_file.size

    get_kwargs = {"Bucket": bucket, "Key": key}
    byte_range = _parse_range(range_header, size) if range_header else None
    if byte_range:
        start, end = byte_range
        get_kwargs["Range"] = f"bytes={start}-{end}"

    obj = client.get_object(**get_kwargs)
    body = obj["Body"]  # botocore StreamingBody

    status = 206 if byte_range else 200
    response = StreamingHttpResponse(
        body.iter_chunks(chunk_size=chunk_size),
        status=status,
        content_type=stored_file.content_type or "application/octet-stream",
    )
    response["Accept-Ranges"] = "bytes"
    response["Content-Length"] = str(obj["ContentLength"])
    if "ContentRange" in obj:
        response["Content-Range"] = obj["ContentRange"]
    response["Content-Disposition"] = (
        f'inline; filename="{stored_file.original_filename}"'
    )
    return response
