from django.apps import AppConfig


class FilesConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "files"
    verbose_name = "Object Storage"

    def ready(self):
        # Wire up the bucket-cleanup signal handlers.
        from . import signals  # noqa: F401
