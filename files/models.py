"""
StoredFile — metadata in PostgreSQL, bytes in S3/MinIO.

The row records who owns the object, where it lives, and everything needed to
serve it (size, content-type, category, visibility) without touching the bucket.
The actual bytes are stored via django-storages in either the private or public
bucket, chosen per-instance from ``visibility``.
"""

import uuid as uuid_lib

from django.conf import settings
from django.db import models
from django.db.models.fields.files import FieldFile

from . import services, validators


class DynamicFieldFile(FieldFile):
    """A FieldFile whose storage is derived from the owning instance.

    Storage is computed from ``instance.visibility`` on every access, so it is
    always correct — on write, on read-back, and after Django resets the file
    attribute during save. This is the robust, thread-safe way to route a single
    field to different buckets per row (a plain ``self.file.storage = ...``
    assignment is discarded by ``FieldFile.save()``).
    """

    @property
    def storage(self):
        return services.storage_for_visibility(getattr(self.instance, "visibility", None))

    @storage.setter
    def storage(self, value):
        # Storage is derived from the instance; ignore Django's __init__ assignment.
        pass


class DynamicStorageFileField(models.FileField):
    attr_class = DynamicFieldFile


def upload_to(instance, filename):
    """Object key (relative to the storage ``location``):

        {owner_id}/{category}/{uuid}/{filename}

    The UUID segment guarantees uniqueness and prevents one user's upload from
    overwriting another's, while keeping the human-readable original name.
    """
    owner_id = instance.owner_id or "anon"
    category = instance.file_category or "misc"
    return f"{owner_id}/{category}/{instance.uuid}/{filename}"


def _default_storage():
    # A module-level callable keeps migrations clean (no Storage instance is
    # serialized). Per-instance routing happens in StoredFile._apply_storage().
    return services.get_private_storage()


class StoredFile(models.Model):
    class Category(models.TextChoices):
        IMAGE = "image", "Image"
        PDF = "pdf", "PDF"
        VIDEO = "video", "Video"

    class Visibility(models.TextChoices):
        PRIVATE = "private", "Private"
        PUBLIC = "public", "Public"

    uuid = models.UUIDField(default=uuid_lib.uuid4, editable=False, unique=True, db_index=True)
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="files",
    )
    file = DynamicStorageFileField(
        upload_to=upload_to,
        storage=_default_storage,  # used only for filename generation; the
        # actual bucket is chosen per-instance by DynamicFieldFile.storage.
        validators=[validators.validate_file_field],
        max_length=512,
    )

    original_filename = models.CharField(max_length=255)
    content_type = models.CharField(max_length=120, blank=True)
    size = models.PositiveBigIntegerField(default=0, help_text="Size in bytes.")
    file_category = models.CharField(max_length=10, choices=Category.choices)
    visibility = models.CharField(
        max_length=10, choices=Visibility.choices, default=Visibility.PRIVATE, db_index=True
    )
    etag = models.CharField(max_length=80, blank=True, help_text="S3 ETag, if known.")

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["owner", "file_category"]),
            models.Index(fields=["owner", "visibility"]),
        ]

    def __str__(self):
        return f"{self.original_filename} ({self.get_file_category_display()})"

    def is_public(self):
        return self.visibility == self.Visibility.PUBLIC

    # ----- persistence ------------------------------------------------------
    # Bucket routing is handled entirely by DynamicFieldFile.storage, which
    # reads self.visibility on every access — correct on write and read-back.
    def save(self, *args, **kwargs):
        # Backfill derived metadata if a caller forgot to set it.
        if self.file and not self.file_category:
            self.file_category = services.categorize(self.original_filename or self.file.name) or ""
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        # Object removal is handled by the post_delete signal so that admin /
        # queryset / bulk deletes are all covered uniformly (see signals.py).
        return super().delete(*args, **kwargs)

    # ----- convenience ------------------------------------------------------
    @property
    def storage(self):
        return self.file.storage

    def url(self, expire=None, download=False):
        """Signed (private) or public URL for this object."""
        return services.presigned_url(self, expire=expire, download=download)

    def size_display(self):
        size = float(self.size)
        for unit in ("B", "KB", "MB", "GB", "TB"):
            if size < 1024 or unit == "TB":
                return f"{size:.0f} {unit}" if unit == "B" else f"{size:.1f} {unit}"
            size /= 1024
