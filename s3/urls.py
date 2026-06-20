"""
URL configuration for the s3 project.

- /admin/         Django admin (full file management UI)
- /api/           DRF storage API (upload / list / download / stream / delete)
- /api-auth/      DRF session login/logout (for the browsable API)
"""
from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/", include("files.urls")),
    path("api-auth/", include("rest_framework.urls")),
]
