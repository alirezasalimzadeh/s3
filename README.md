# Django S3-Compatible Object Storage Subsystem

A production-style Django storage subsystem that stores file **metadata in
PostgreSQL** and **objects in S3-compatible storage**. It runs against **MinIO**
locally and against **AWS S3** in the cloud — switching backends is a
**configuration change only** (no code changes).

It deliberately covers *only* object-storage concerns: upload, validation,
public/private access, signed URLs, range streaming, listing, deletion with
bucket sync, admin, and a clean MinIO → AWS migration path.

---

## Architecture

```
                 ┌──────────────────────────────────────────┐
   HTTP (DRF)    │  Django                                    │
  ───────────►   │   files/views.py   StoredFileViewSet       │
                 │   files/serializers.py  validate + meta     │
                 │   files/services.py  sign / stream / route  │
                 │        │                       │            │
                 │   metadata                  objects         │
                 │        ▼                       ▼            │
                 └────────┼───────────────────────┼───────────┘
                          ▼                        ▼
                   ┌────────────┐         ┌──────────────────────┐
                   │ PostgreSQL │         │ S3 / MinIO            │
                   │ StoredFile │         │  media-private (priv) │
                   └────────────┘         │  media-public  (pub)  │
                                          │  static               │
                                          └──────────────────────┘
```

| Concern | Where |
|---|---|
| Switchable backend | `s3/settings/base.py` (generic `AWS_*` from env) |
| Storage backends | `files/storage_backends.py` (Private / Public / Static) |
| Metadata model | `files/models.py` (`StoredFile`, per-instance bucket routing) |
| Validation | `files/validators.py` (extensions + size + image verify) |
| Signed URLs / streaming | `files/services.py` |
| REST API | `files/views.py`, `files/serializers.py`, `files/urls.py` |
| Bucket sync on delete | `files/signals.py` (`post_delete`) |
| Admin UI | `files/admin.py` |
| Infra | `docker-compose.yml`, `Dockerfile` |
| Self-test | `python manage.py storage_selftest` |

### Project layout
```
s3/
├── manage.py
├── requirements.txt
├── docker-compose.yml        db · minio · createbuckets · web
├── Dockerfile
├── .env.example / .env
├── s3/settings/{base,development,production}.py
└── files/
    ├── storage_backends.py   PrivateMediaStorage / PublicMediaStorage / StaticStorage
    ├── models.py             StoredFile (+ per-instance storage routing)
    ├── validators.py         size + extension + image verification
    ├── services.py           presigned_url(), stream_file() (Range-aware), routing
    ├── serializers.py        upload (write) + read serializers
    ├── views.py              StoredFileViewSet + download/stream actions
    ├── permissions.py        IsOwnerOrAdmin
    ├── signals.py            delete object from bucket on row delete
    ├── admin.py              preview, signed link, computed metadata
    ├── management/commands/storage_selftest.py
    └── tests/test_validators.py
```

---

## Quick start (recommended dev loop: app on host, infra in Docker)

> Presigned URLs embed the host of the endpoint Django uses. Running Django on
> the **host** (talking to `localhost:9000`) makes signed URLs work in your
> browser with zero extra config. (For the fully-in-Docker option, see below.)

```bash
# 0. Python deps (uses the sibling venv in this repo layout)
../venv/bin/pip install -r requirements.txt
# or: python -m venv .venv && .venv/bin/pip install -r requirements.txt

# 1. Config
cp .env.example .env          # defaults already target local MinIO

# 2. Infra: Postgres + MinIO + bucket creation
docker compose up -d db minio createbuckets
docker compose logs createbuckets   # should list the 3 buckets

# 3. Migrate + create an admin user
../venv/bin/python manage.py migrate
../venv/bin/python manage.py createsuperuser

# 4. Verify the whole storage cycle end-to-end
../venv/bin/python manage.py storage_selftest

# 5. Run the app
../venv/bin/python manage.py runserver
```

- API:           http://localhost:8000/api/files/
- Admin:         http://localhost:8000/admin/
- MinIO console: http://localhost:9001  (minioadmin / minioadmin)

### Fully in Docker (production-style)
```bash
docker compose --profile app up -d --build
```
The `web` service uses `AWS_S3_ENDPOINT_URL=http://minio:9000` to talk to MinIO
and `AWS_S3_PUBLIC_ENDPOINT_URL=http://localhost:9000` so links are
browser-reachable.

---

## API

Auth: Session (browsable API at `/api-auth/login/`) or HTTP Basic. A user only
sees and manages **their own** files; staff see all.

| Method | Endpoint | Purpose |
|---|---|---|
| `POST` | `/api/files/` | Upload (multipart: `file`, `visibility`) |
| `GET`  | `/api/files/` | List the caller's files (paginated) |
| `GET`  | `/api/files/{uuid}/` | Metadata + `download_url` + `stream_url` |
| `DELETE` | `/api/files/{uuid}/` | Delete row **and** object |
| `GET`  | `/api/files/{uuid}/download/` | `{ "url": ..., "expires_in": ... }` |
| `GET`  | `/api/files/{uuid}/stream/` | Stream bytes (HTTP Range → 206) |

```bash
# Upload (private)
curl -u admin:pass -F "file=@photo.jpg" -F "visibility=private" \
     http://localhost:8000/api/files/

# Upload (public)
curl -u admin:pass -F "file=@logo.png" -F "visibility=public" \
     http://localhost:8000/api/files/

# List
curl -u admin:pass http://localhost:8000/api/files/

# Signed download link
curl -u admin:pass http://localhost:8000/api/files/<uuid>/download/

# Stream a byte range (video scrubbing) -> 206 Partial Content
curl -u admin:pass -H "Range: bytes=0-1023" \
     http://localhost:8000/api/files/<uuid>/stream/ -i

# Delete (also removes the object from the bucket)
curl -u admin:pass -X DELETE http://localhost:8000/api/files/<uuid>/
```

---

## Storage model

- **Private** files → `media-private` bucket, `default_acl=None`,
  `querystring_auth=True`. `.url()` returns a **presigned** URL expiring after
  `AWS_QUERYSTRING_EXPIRE` seconds.
- **Public** files → `media-public` bucket with an anonymous *download* policy;
  `.url()` returns a plain shareable URL.
- **Static** files → `static` bucket (production; dev serves static locally).
- The model routes each instance to the right bucket via `_apply_storage()`,
  which reassigns the per-instance `FieldFile.storage` based on `visibility`.

### Validation (env-tunable, `FILE_CATEGORY_RULES`)
| Category | Extensions | Default max |
|---|---|---|
| image | jpg, jpeg, png, webp | 10 MB |
| pdf | pdf | 25 MB |
| video | mp4, mov | 500 MB |

Images are additionally decoded with Pillow to reject mislabeled files.

---

## Testing workflow

```bash
# Unit tests (no network)
../venv/bin/python manage.py test files

# Full live cycle against MinIO (upload→bucket→sign→range→delete→verify)
../venv/bin/python manage.py storage_selftest

# Confirm bucket contents directly
docker compose exec minio sh -c \
  "mc alias set local http://localhost:9000 minioadmin minioadmin && mc ls --recursive local"
```

`storage_selftest` asserts: objects land in the correct bucket, presigned URLs
return `200`, a `Range` request returns `206` with `Content-Range`, oversize /
disallowed uploads are rejected, and that deletion removes the object from the
bucket (no orphans).

---

## Migrating to AWS S3 (no code changes)

1. Create three buckets (private, public, static) in your AWS region.
2. Update `.env`:
   - **Unset** `AWS_S3_ENDPOINT_URL` (and `AWS_S3_PUBLIC_ENDPOINT_URL`) so boto3
     uses the real AWS endpoints.
   - Set `AWS_ACCESS_KEY_ID` / `AWS_SECRET_ACCESS_KEY` (prefer an IAM role in
     production), `AWS_S3_REGION_NAME`, and the three bucket names.
   - Set `AWS_S3_ADDRESSING_STYLE=virtual`.
3. `DJANGO_SETTINGS_MODULE=s3.settings.production`, then
   `python manage.py collectstatic` (uploads to the static bucket).

### Production best practices
- **Least-privilege IAM**: scope to the three buckets; prefer instance/role
  credentials over long-lived keys.
- **Keep "public" truly controlled**: enable *Block Public Access* and serve the
  public bucket through **CloudFront with OAC** instead of bucket-public ACLs;
  the code already avoids per-object ACLs (`AWS_DEFAULT_ACL=None`).
- **Encryption**: enable SSE-S3 or SSE-KMS (set `AWS_S3_OBJECT_PARAMETERS` /
  bucket default encryption).
- **Signature v4** (`s3v4`) is already configured — required for presigned URLs.
- **Presigned-URL lifetime**: keep `AWS_QUERYSTRING_EXPIRE` short for sensitive
  data.
- **Lifecycle + versioning**: enable versioning for recoverability and lifecycle
  rules to expire/transition old objects.
- **Streaming at scale**: the `stream/` endpoint proxies bytes through Django
  (good for access control). For very high throughput, hand clients a presigned
  URL (or CloudFront signed URL) and let S3/CDN serve the bytes directly.
```
