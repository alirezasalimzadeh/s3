"""
DRF serializers for the storage API.

- ``StoredFileUploadSerializer`` validates an incoming multipart upload and
  derives all metadata server-side (category, size, content-type, owner).
- ``StoredFileSerializer`` is the read representation, exposing signed/public
  URLs without leaking internal keys or buckets.
"""

from rest_framework import serializers
from rest_framework.exceptions import ValidationError as DRFValidationError

from django.core.exceptions import ValidationError as DjangoValidationError

from . import services
from .models import StoredFile


class StoredFileSerializer(serializers.ModelSerializer):
    """Read representation returned by list/retrieve/create."""

    owner = serializers.StringRelatedField(read_only=True)
    size_display = serializers.SerializerMethodField()
    download_url = serializers.SerializerMethodField()
    stream_url = serializers.SerializerMethodField()

    def get_size_display(self, obj):
        return obj.size_display()

    class Meta:
        model = StoredFile
        fields = [
            "id",
            "uuid",
            "owner",
            "original_filename",
            "content_type",
            "size",
            "size_display",
            "file_category",
            "visibility",
            "etag",
            "created_at",
            "updated_at",
            "download_url",
            "stream_url",
        ]
        read_only_fields = fields

    def get_download_url(self, obj):
        try:
            return obj.url(download=True)
        except Exception:  # noqa: BLE001 — never break listing on URL errors
            return None

    def get_stream_url(self, obj):
        request = self.context.get("request")
        path = f"/api/files/{obj.uuid}/stream/"
        return request.build_absolute_uri(path) if request else path


class StoredFileUploadSerializer(serializers.Serializer):
    """Write serializer for multipart uploads."""

    file = serializers.FileField(write_only=True)
    visibility = serializers.ChoiceField(
        choices=StoredFile.Visibility.choices,
        default=StoredFile.Visibility.PRIVATE,
    )

    def validate(self, attrs):
        upload = attrs["file"]
        try:
            category, _ext = services.validators.validate_upload(upload)
        except DjangoValidationError as exc:
            # Surface model/validator errors as clean DRF 400s.
            raise DRFValidationError({"file": exc.messages})
        attrs["file_category"] = category
        return attrs

    def create(self, validated_data):
        upload = validated_data["file"]
        request = self.context["request"]
        instance = StoredFile(
            owner=request.user,
            original_filename=upload.name,
            content_type=getattr(upload, "content_type", "") or "application/octet-stream",
            size=upload.size,
            file_category=validated_data["file_category"],
            visibility=validated_data["visibility"],
        )
        # Assign + save: this triggers the actual PUT to MinIO/S3. Any transport
        # error propagates to the view, which converts it to a 502.
        instance.file = upload
        instance.save()

        # Capture the ETag now that the object exists (best-effort).
        try:
            meta = instance.file.storage.connection.meta.client.head_object(
                Bucket=instance.file.storage.bucket_name,
                Key=services._full_key(instance.file.storage, instance.file.name),
            )
            instance.etag = meta.get("ETag", "").strip('"')
            if instance.etag:
                StoredFile.objects.filter(pk=instance.pk).update(etag=instance.etag)
        except Exception:  # noqa: BLE001
            pass

        return instance

    def to_representation(self, instance):
        return StoredFileSerializer(instance, context=self.context).data
