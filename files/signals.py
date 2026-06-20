"""
Keep the bucket in sync with the database.

A ``post_delete`` receiver removes the underlying object whenever a StoredFile
row is deleted. ``post_delete`` fires for ``instance.delete()``, admin single
and bulk deletes, **and** ``QuerySet.delete()``, so every deletion path cleans
up MinIO/S3 — no orphaned objects.
"""

import logging

from django.db.models.signals import post_delete
from django.dispatch import receiver

from .models import StoredFile

logger = logging.getLogger(__name__)


@receiver(post_delete, sender=StoredFile)
def delete_object_from_bucket(sender, instance, **kwargs):
    if not instance.file:
        return
    try:
        # save=False: the row is already gone; just drop the object.
        instance.file.delete(save=False)
        logger.info("Deleted object for StoredFile %s from bucket", instance.uuid)
    except Exception:  # noqa: BLE001 — never let cleanup break the delete
        logger.exception("Failed to delete object for StoredFile %s", instance.uuid)
