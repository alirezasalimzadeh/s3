"""
Django admin integration for StoredFile.

Provides a full management UI: upload (metadata computed on save), thumbnail
preview for images, a working signed-download link, and human-readable size.
Deletes (single + bulk) remove the underlying object via the post_delete signal.
"""

from django.contrib import admin
from django.utils.html import format_html

from . import services
from .models import StoredFile


@admin.register(StoredFile)
class StoredFileAdmin(admin.ModelAdmin):
    list_display = (
        "original_filename",
        "owner",
        "file_category",
        "human_size",
        "visibility",
        "created_at",
    )
    list_filter = ("file_category", "visibility", "created_at")
    search_fields = ("original_filename", "owner__username", "uuid")
    date_hierarchy = "created_at"
    ordering = ("-created_at",)

    readonly_fields = (
        "uuid",
        "content_type",
        "size",
        "human_size",
        "file_category",
        "etag",
        "created_at",
        "updated_at",
        "preview",
        "signed_link",
    )
    fields = (
        "owner",
        "file",
        "visibility",
        "original_filename",
        "file_category",
        "content_type",
        "human_size",
        "etag",
        "preview",
        "signed_link",
        "uuid",
        "created_at",
        "updated_at",
    )

    @admin.display(description="Size")
    def human_size(self, obj):
        return obj.size_display() if obj.pk else "—"

    @admin.display(description="Preview")
    def preview(self, obj):
        if obj.pk and obj.file_category == StoredFile.Category.IMAGE:
            try:
                url = services.presigned_url(obj)
                return format_html(
                    '<img src="{}" style="max-height:200px;border-radius:6px;" />', url
                )
            except Exception:  # noqa: BLE001
                return "(preview unavailable)"
        return "—"

    @admin.display(description="Signed link")
    def signed_link(self, obj):
        if not obj.pk:
            return "—"
        try:
            url = obj.url(download=True)
            return format_html('<a href="{}" target="_blank" rel="noopener">Download</a>', url)
        except Exception:  # noqa: BLE001
            return "(link unavailable)"

    def save_model(self, request, obj, form, change):
        """Compute metadata server-side on upload via the admin."""
        upload = form.cleaned_data.get("file")
        if upload is not None and not change:
            obj.owner_id = obj.owner_id or request.user.id
            obj.original_filename = obj.original_filename or upload.name
            obj.content_type = getattr(upload, "content_type", "") or "application/octet-stream"
            obj.size = upload.size
            obj.file_category = services.categorize(upload.name) or obj.file_category
        super().save_model(request, obj, form, change)
