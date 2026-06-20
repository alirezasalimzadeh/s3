"""
DRF API for the storage subsystem.

    POST   /api/files/                 upload (multipart: file, visibility)
    GET    /api/files/                 list the caller's files (admins: all)
    GET    /api/files/{uuid}/          retrieve metadata + URLs
    DELETE /api/files/{uuid}/          delete row + object (bucket sync)
    GET    /api/files/{uuid}/download/ JSON {url} signed/public download link
    GET    /api/files/{uuid}/stream/   Range-aware streaming (206 for video)
"""

import logging

from botocore.exceptions import BotoCoreError, ClientError
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from django.conf import settings
from django.http import Http404

from . import services
from .models import StoredFile
from .permissions import IsOwnerOrAdmin
from .serializers import StoredFileSerializer, StoredFileUploadSerializer

logger = logging.getLogger(__name__)


class StoredFileViewSet(
    mixins.CreateModelMixin,
    mixins.RetrieveModelMixin,
    mixins.ListModelMixin,
    mixins.DestroyModelMixin,
    viewsets.GenericViewSet,
):
    permission_classes = [IsAuthenticated, IsOwnerOrAdmin]
    lookup_field = "uuid"

    def get_queryset(self):
        qs = StoredFile.objects.select_related("owner")
        user = self.request.user
        if user.is_staff:
            return qs
        return qs.filter(owner=user)

    def get_serializer_class(self):
        if self.action == "create":
            return StoredFileUploadSerializer
        return StoredFileSerializer

    # ---- upload (with transport error handling) ----------------------------
    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            self.perform_create(serializer)
        except (ClientError, BotoCoreError):
            logger.exception("Upload to object storage failed")
            return Response(
                {"detail": "Upload to object storage failed. Please retry."},
                status=status.HTTP_502_BAD_GATEWAY,
            )
        headers = self.get_success_headers(serializer.data)
        return Response(serializer.data, status=status.HTTP_201_CREATED, headers=headers)

    # ---- download link -----------------------------------------------------
    @action(detail=True, methods=["get"])
    def download(self, request, uuid=None):
        obj = self.get_object()
        try:
            url = obj.url(download=True)
        except (ClientError, BotoCoreError):
            logger.exception("Failed to generate download URL for %s", obj.uuid)
            return Response(
                {"detail": "Could not generate a download link."},
                status=status.HTTP_502_BAD_GATEWAY,
            )
        expires_in = None if obj.is_public() else settings.AWS_QUERYSTRING_EXPIRE
        return Response({"url": url, "expires_in": expires_in})

    # ---- streaming (Range-aware) ------------------------------------------
    @action(detail=True, methods=["get"])
    def stream(self, request, uuid=None):
        obj = self.get_object()
        try:
            return services.stream_file(obj, range_header=request.headers.get("Range"))
        except ClientError as exc:
            if exc.response.get("Error", {}).get("Code") in ("NoSuchKey", "404"):
                raise Http404("Object not found in storage.")
            logger.exception("Streaming failed for %s", obj.uuid)
            return Response(
                {"detail": "Could not stream the file."},
                status=status.HTTP_502_BAD_GATEWAY,
            )
