<div dir="rtl">

# مستندات فنی پروژه — زیرسیستم ذخیره‌سازی اشیاء سازگار با S3 (Django 5 + MinIO)

این سند، ساختار پروژه و وظیفهٔ هر فایل مهم را به‌صورت فارسی توضیح می‌دهد. هدف، آشنا کردن سریع هر توسعه‌دهنده با معماری و رفتار واقعی کد است.

## معماری کلی در یک نگاه

این پروژه یک زیرسیستم **ذخیره‌سازی فایل** است که:

- **متادیتای فایل** (نام، اندازه، نوع، مالک، زمان) را در **PostgreSQL** نگه می‌دارد.
- **خودِ بایت‌های فایل** را در یک فضای ذخیره‌سازی **سازگار با S3** (به‌صورت محلی **MinIO**، و در عمل قابل تعویض با **AWS S3**) ذخیره می‌کند.
- جابه‌جایی بین MinIO و AWS S3 فقط با تغییر **متغیرهای محیطی** انجام می‌شود و نیازی به تغییر کد نیست.

مسیر یک درخواست آپلود به‌صورت زیر است:

```
کلاینت → views.py (StoredFileViewSet)
        → serializers.py (اعتبارسنجی + استخراج متادیتا)
        → validators.py (پسوند/اندازه/سالم بودن تصویر)
        → models.py (StoredFile) → storage_backends.py → MinIO/S3
        → services.py (تولید URL امضاشده و استریم)
```

ساختار پوشه‌ها:

```
s3/                         ← ریشهٔ پروژه (manage.py اینجاست)
├── manage.py
├── s3/                     ← پکیج پیکربندی پروژه
│   ├── settings/{base,development,production}.py
│   ├── urls.py
│   ├── wsgi.py / asgi.py
└── files/                  ← اپلیکیشن اصلی ذخیره‌سازی
    ├── models.py
    ├── storage_backends.py
    ├── services.py
    ├── validators.py
    ├── serializers.py
    ├── views.py
    ├── permissions.py
    ├── urls.py
    ├── admin.py
    ├── signals.py
    ├── apps.py
    └── management/commands/storage_selftest.py
```

---

## فایل: `s3/settings/base.py`

### هدف فایل
تنظیمات مشترک همهٔ محیط‌ها. تمام چیزی که بین MinIO محلی و AWS ابری متفاوت است، از **متغیرهای محیطی** (با کتابخانهٔ `django-environ`) خوانده می‌شود. به همین دلیل، لایهٔ ذخیره‌سازی کاملاً **مستقل از بک‌اند** است.

### بخش‌های مهم

- **بارگذاری محیط:** `BASE_DIR` به ریشهٔ پروژه (محل `manage.py`) اشاره می‌کند. اگر فایل `.env` وجود داشته باشد خوانده می‌شود.
- **هستهٔ Django:** `SECRET_KEY`، `DEBUG`، `ALLOWED_HOSTS` همگی از محیط می‌آیند. در `INSTALLED_APPS` سه مورد کلیدی اضافه شده‌اند: `rest_framework`، `storages`، و اپ محلی `files`.
- **پایگاه‌داده:** با `env.db_url("DATABASE_URL", ...)` خوانده می‌شود (PostgreSQL از طریق درایور psycopg 3) و `CONN_MAX_AGE` برای اتصال پایدار تنظیم می‌شود.
- **بخش ذخیره‌سازی اشیاء (مهم‌ترین قسمت):**
  - `AWS_S3_ENDPOINT_URL` ← اگر مقداردهی شود یعنی MinIO؛ اگر **خالی/بدون مقدار** باشد یعنی AWS S3 واقعی.
  - `AWS_S3_ADDRESSING_STYLE = "path"` ← لازمهٔ MinIO (سبک path-style).
  - `AWS_S3_SIGNATURE_VERSION = "s3v4"` ← لازم برای URLهای امضاشده.
  - سه نام باکت جدا: خصوصی، عمومی، استاتیک. باکت پیش‌فرض (`AWS_STORAGE_BUCKET_NAME`) همان باکت خصوصی است.
  - `AWS_QUERYSTRING_EXPIRE` ← طول عمر پیش‌فرض URLهای امضاشده.
  - `AWS_S3_PUBLIC_ENDPOINT_URL` ← آدرس قابل‌دسترس برای مرورگر، وقتی Django داخل داکر با `minio:9000` صحبت می‌کند ولی مرورگر باید `localhost:9000` را ببیند.
  - `STORAGES` ← نگاشت Django 5 با سه کلید: `default` (مدیای خصوصی)، `public` (مدیای عمومی، کلید سفارشی)، و `staticfiles`.
- **قوانین اعتبارسنجی آپلود:** دیکشنری `FILE_CATEGORY_RULES` که برای سه دستهٔ `image`، `pdf`، `video` پسوندهای مجاز و حداکثر اندازه را تعریف می‌کند (قابل تنظیم با env).
- **DRF:** `REST_FRAMEWORK` با احراز هویت Session و Basic، مجوز پیش‌فرض `IsAuthenticated`، پارسر مولتی‌پارت، و صفحه‌بندی.

### تعامل با بقیهٔ پروژه
این فایل منبع اصلی پیکربندی برای `storage_backends.py` (نام باکت‌ها)، `validators.py` (قوانین فایل)، و `services.py` (طول عمر امضا) است.

### نکات و بهترین‌روش‌ها
- هرگز Endpoint را در کد هاردکد نکنید؛ سوئیچ MinIO↔AWS باید فقط با env ممکن باشد.
- `AWS_DEFAULT_ACL = None` عمداً تنظیم شده تا به‌جای ACL روی هر شیء، از **سیاست باکت** استفاده شود (هم‌راستا با رفتار امروزی AWS).

---

## فایل: `s3/settings/development.py`

### هدف فایل
تنظیمات محیط توسعهٔ محلی (MinIO + Postgres محلی). حالت پیش‌فرض اجرای پروژه است.

### بخش‌های مهم
- `DEBUG=True` و افزودن `0.0.0.0` به `ALLOWED_HOSTS`.
- بازنویسی `STORAGES["staticfiles"]` تا فایل‌های استاتیک به‌صورت محلی سرو شوند (فقط مدیا به MinIO می‌رود) — این همان «استراتژی جداسازی MEDIA و STATIC» است.
- `LOGGING` برای نمایش لاگ روی کنسول و سطح `DEBUG` برای اپ `files`.

### تعامل
از `base.py` ارث می‌برد (`from .base import *`) و فقط تفاوت‌های محیط توسعه را بازتعریف می‌کند.

### نکات
- در این حالت، URLهای امضاشده وقتی درست کار می‌کنند که Django روی **هاست** اجرا شود و مستقیماً با `localhost:9000` صحبت کند.

---

## فایل: `s3/settings/production.py`

### هدف فایل
تنظیمات محیط تولید. **همان کد ذخیره‌سازی** را اجرا می‌کند؛ تنها تفاوت لازم برای هدف‌گیری AWS S3، تغییر متغیرهای محیطی است.

### بخش‌های مهم
- `DEBUG=False`؛ `ALLOWED_HOSTS` و `SECRET_KEY` **اجباراً** از محیط خوانده می‌شوند.
- بازنویسی `STORAGES["staticfiles"]` به `files.storage_backends.StaticStorage` تا استاتیک‌ها از باکت اختصاصی S3/MinIO سرو شوند.
- سخت‌سازی امنیتی: `SECURE_SSL_REDIRECT`، HSTS، کوکی‌های امن، `X_FRAME_OPTIONS=DENY`، و `CSRF_TRUSTED_ORIGINS`.

### تعامل
در کنار `base.py` استفاده می‌شود؛ برای اجرا باید `DJANGO_SETTINGS_MODULE=s3.settings.production` تنظیم شود.

### نکات
- در تولید، بهتر است به‌جای کلیدهای بلندمدت از نقش IAM استفاده شود و دسترسی فقط به همان سه باکت محدود گردد.

---

## فایل: `files/storage_backends.py`

### هدف فایل
تعریف سه بک‌اند ذخیره‌سازی سازگار با S3 (زیرکلاس‌های `S3Storage` از `django-storages`). تمام جزئیات اتصال از تنظیمات عمومی `AWS_*` می‌آید، پس بدون تغییر کد روی MinIO و AWS کار می‌کنند.

### کلاس‌های مهم
- **`PrivateMediaStorage`** ← بک‌اند پیش‌فرض (`default`). اشیاء خصوصی‌اند؛ `querystring_auth=True` یعنی متد `.url()` یک **URL امضاشدهٔ زمان‌دار** برمی‌گرداند. باکت: خصوصی.
- **`PublicMediaStorage`** ← باکت عمومی با سیاست دانلود ناشناس؛ `querystring_auth=False` یعنی `.url()` یک URL ساده و قابل‌اشتراک می‌دهد. علاوه‌براین، متد `url()` بازنویسی شده تا اگر `AWS_S3_PUBLIC_ENDPOINT_URL` تنظیم شده باشد، **میزبان داخلی را با میزبان قابل‌دسترس مرورگر جایگزین** کند (مثلاً `minio:9000` ← `localhost:9000`).
- **`StaticStorage`** ← باکت مجزای فایل‌های استاتیک (location=`static`)، عمومی و بلندعمر؛ در محیط تولید استفاده می‌شود.

در هر سه کلاس، `bucket_name` در `__init__` از تنظیمات خوانده می‌شود (تنها تفاوت واقعی بین بک‌اندها همین نام باکت است).

### تعامل
- توسط `STORAGES` در `base.py` رجیستر می‌شوند.
- `services.py` با کلیدهای `default`/`public` به این‌ها دسترسی می‌گیرد.
- `models.py` برای انتخاب باکت هر ردیف، از این بک‌اندها استفاده می‌کند.

### نکات
- چون این کلاس‌ها فقط نام باکت را عوض می‌کنند و بقیهٔ تنظیمات را از `AWS_*` می‌گیرند، هستهٔ «قابل‌تعویض بودن» پروژه همین‌جاست.

---

## فایل: `files/models.py`

### هدف فایل
تعریف مدل `StoredFile` که متادیتای فایل را در PostgreSQL نگه می‌دارد و بایت‌ها را از طریق `django-storages` در باکت خصوصی یا عمومی ذخیره می‌کند. انتخاب باکت **به‌ازای هر ردیف** بر اساس فیلد `visibility` انجام می‌شود.

### بخش‌های مهم

- **`DynamicFieldFile(FieldFile)`** — قلب «مسیریابی پویا به باکت»:
  - پراپرتی `storage` در هر بار دسترسی، بک‌اند را از روی `instance.visibility` محاسبه می‌کند؛ پس هم هنگام نوشتن، هم هنگام خواندن دوباره، و حتی پس از آنکه Django در زمان save مقدار فایل را ری‌ست می‌کند، storage **همیشه درست** است.
  - setter آن عمداً خالی است (مقداردهی پیش‌فرض Django در `__init__` نادیده گرفته می‌شود).
  - دلیل وجودش: یک انتساب سادهٔ `self.file.storage = ...` توسط `FieldFile.save()` دور ریخته می‌شود و فایل‌های عمومی در باکت اشتباه می‌افتند (این باگ در زمان تست واقعی رخ داد و با همین کلاس حل شد).
- **`DynamicStorageFileField(models.FileField)`** — فقط `attr_class` را به `DynamicFieldFile` تغییر می‌دهد.
- **`upload_to(instance, filename)`** — کلید شیء را به‌شکل `{owner_id}/{category}/{uuid}/{filename}` می‌سازد؛ بخش UUID یکتایی را تضمین می‌کند و از بازنویسی فایل کاربران جلوگیری می‌کند.
- **`_default_storage()`** — یک callable سطح‌ماژول که فقط برای تولید نام فایل و تمیز ماندن مایگریشن‌ها استفاده می‌شود (نمونهٔ Storage در مایگریشن سریالایز نمی‌شود).
- **کلاس `StoredFile`:**
  - `Category` و `Visibility` به‌صورت `TextChoices` (دسته‌ها: image/pdf/video؛ دیده‌شدن: private/public).
  - فیلدها: `uuid` (یکتا و ایندکس‌دار، ارجاع امن عمومی)، `owner` (کلید خارجی به کاربر با `related_name="files"`)، `file` (از نوع `DynamicStorageFileField`)، `original_filename`، `content_type`، `size`، `file_category`، `visibility`، `etag`، و زمان‌های `created_at`/`updated_at`.
  - `Meta`: مرتب‌سازی نزولی بر اساس زمان ساخت و دو ایندکس ترکیبی برای کوئری‌های پرتکرار (`owner+category` و `owner+visibility`).
  - متدها:
    - `is_public()` ← آیا فایل عمومی است.
    - `save()` ← اگر `file_category` تنظیم نشده باشد آن را از روی نام فایل پر می‌کند؛ مسیریابی باکت کاملاً بر عهدهٔ `DynamicFieldFile` است.
    - `delete()` ← حذف خود شیء از باکت توسط سیگنال `post_delete` انجام می‌شود (نه اینجا).
    - پراپرتی `storage` و متد `url(...)` ← میان‌بُری به لایهٔ `services`.
    - `size_display()` ← اندازه را به شکل خوانا (B/KB/MB/…) برمی‌گرداند.

### تعامل
- برای انتخاب بک‌اند، `services.storage_for_visibility` را صدا می‌زند.
- اعتبارسنجی فیلد از `validators.validate_file_field` می‌آید.
- تولید URL از `services.presigned_url` انجام می‌شود.
- حذف شیء از باکت توسط `signals.py` هندل می‌شود.

### نکات
- این الگوی «storage پویا روی FieldFile» تنها راه درست و thread-safe برای هدایت یک فیلد به باکت‌های مختلف به‌ازای هر ردیف است.
- `original_filename` جدا از کلید واقعی ذخیره می‌شود تا نام خوانای کاربر حفظ شود.

---

## فایل: `files/validators.py`

### هدف فایل
اعتبارسنجی آپلود: پسوندهای مجاز و سقف اندازه به‌تفکیک دسته. قوانین از `settings.FILE_CATEGORY_RULES` خوانده می‌شوند تا بدون تغییر کد قابل تنظیم باشند.

### توابع مهم
- `extension_of(filename)` ← پسوند را با حروف کوچک و بدون نقطه برمی‌گرداند.
- `category_for_extension(ext)` ← دستهٔ متناظر پسوند (image/pdf/video) یا `None`.
- `allowed_extensions()` ← فهرست مرتب همهٔ پسوندهای مجاز.
- `validate_extension(filename)` ← اگر پسوند در هیچ دسته‌ای نباشد `ValidationError` با کد `invalid_extension`.
- `validate_size(size, category)` ← اگر از سقف دسته بزرگ‌تر باشد خطای `file_too_large` (با پیام برحسب مگابایت).
- `validate_upload(uploaded_file)` ← اعتبارسنجی کامل؛ `(category, ext)` را برمی‌گرداند. برای تصاویر، علاوه بر پسوند و اندازه، با **Pillow** سالم‌بودن واقعی تصویر هم بررسی می‌شود تا فایل‌های جعلی رد شوند.
- `_verify_image(...)` ← باز و verify کردن تصویر با Pillow و بازگرداندن نشانگر فایل به جای اولیه.
- `validate_file_field(file)` ← همان `validate_upload` که به‌عنوان validator روی فیلد مدل به‌کار می‌رود.

### تعامل
هم در `models.py` (به‌عنوان validator فیلد) و هم در `serializers.py` (برای برگرداندن خطای ۴۰۰ تمیز در API) و هم در `services.categorize` استفاده می‌شود.

### نکات
- نگه‌داشتن قوانین در settings باعث می‌شود محدودیت‌ها در هر محیط مستقل از کد تغییر کنند.

---

## فایل: `files/services.py`

### هدف فایل
لایهٔ سرویس: توابع خالص که رفتارهای موردنیاز API و ادمین را روی بک‌اندهای ذخیره‌سازی می‌پوشانند — انتخاب بک‌اند بر اساس `visibility`، تولید URLهای امضاشده/عمومی، و **استریم با پشتیبانی از HTTP Range**. خارج‌کردن این منطق از view/model باعث قابلیت استفادهٔ مجدد و تست‌پذیری می‌شود.

### بخش‌های مهم
- **انتخاب بک‌اند:**
  - `get_private_storage()` / `get_public_storage()` ← خواندن از رجیستری `storages` با کلیدهای `default`/`public`.
  - `storage_for_visibility(visibility)` ← اگر `public` بود باکت عمومی، وگرنه خصوصی.
  - `categorize(filename)` ← دستهٔ فایل بر اساس پسوند.
- **کمک‌توابع کلید S3:**
  - `_full_key(storage, name)` ← با `storage._normalize_name(name)` کلید کامل شیء (شامل `location`) را می‌سازد؛ همان کلیدی که boto3 برای `get_object`/`head_object` نیاز دارد.
  - `object_exists(stored_file)` ← بررسی وجود شیء در باکت (برای راستی‌آزمایی هم‌گام بودن DB و باکت).
- **URLها:**
  - `presigned_url(stored_file, expire, download)` ← برای فایل خصوصی یک URL **امضاشدهٔ زمان‌دار**، و برای عمومی یک URL ساده. اگر `download=True` باشد، هدر `Content-Disposition: attachment` با نام اصلی فایل اضافه می‌شود. پارامترهای امضا فقط روی بک‌اند خصوصی (که `querystring_auth` دارد) اعمال می‌شوند.
- **استریم با Range:**
  - `_parse_range(range_header, size)` ← پارس کردن هدر `bytes=start-end` (و حالت suffix `bytes=-N`)؛ در صورت نامعتبر بودن `None`.
  - `stream_file(stored_file, range_header)` ← با کلاینت boto3 خود بک‌اند، شیء را `get_object` می‌کند (در صورت وجود Range با هدر Range) و یک `StreamingHttpResponse` تکه‌به‌تکه برمی‌گرداند. وضعیت ۲۰۶ برای درخواست Range و ۲۰۰ برای کامل؛ هدرهای `Accept-Ranges`، `Content-Length`، `Content-Range` و `Content-Disposition: inline` تنظیم می‌شوند. فایل هرگز به‌طور کامل در حافظه بافر نمی‌شود.

### تعامل
- `models.StoredFile.url` و `admin` از `presigned_url` استفاده می‌کنند.
- `views.stream` از `stream_file` استفاده می‌کند.
- `serializers` از `_full_key` برای گرفتن ETag بهره می‌برد.

### نکات
- استریم از طریق Django مناسب کنترل دسترسی است؛ برای ترافیک بسیار بالا بهتر است URL امضاشده مستقیماً به کلاینت داده شود تا خود S3/CDN بایت‌ها را سرو کند.

---

## فایل: `files/serializers.py`

### هدف فایل
سریالایزرهای DRF برای API ذخیره‌سازی: یکی برای **آپلود** (نوشتن) و یکی برای **نمایش** (خواندن).

### کلاس‌های مهم
- **`StoredFileSerializer`** (خواندن):
  - `owner` به‌صورت رشته، `size_display`، `download_url` و `stream_url` به‌صورت `SerializerMethodField`.
  - `get_download_url` ← URL امضاشده/عمومی برای دانلود (و در صورت خطا `None` تا لیست خراب نشود).
  - `get_stream_url` ← URL مطلق اندپوینت استریم.
  - همهٔ فیلدها `read_only` هستند (کلید/باکت داخلی افشا نمی‌شود).
- **`StoredFileUploadSerializer`** (نوشتن):
  - فیلدهای ورودی: `file` (فقط نوشتن) و `visibility` (پیش‌فرض private).
  - `validate()` ← فراخوانی `validators.validate_upload` و تبدیل `ValidationError` جنگو به خطای ۴۰۰ تمیز DRF؛ سپس `file_category` را تعیین می‌کند.
  - `create()` ← ساخت نمونهٔ `StoredFile` با متادیتای استخراج‌شده از سمت سرور (مالک، نام اصلی، نوع محتوا، اندازه، دسته، دیده‌شدن)، انتساب فایل و `save()` (که آپلود واقعی به MinIO/S3 را تریگر می‌کند). سپس به‌صورت best-effort مقدار **ETag** را با `head_object` می‌گیرد و ذخیره می‌کند.
  - `to_representation()` ← خروجی را با `StoredFileSerializer` می‌سازد.

### تعامل
ورودی از `views.StoredFileViewSet.create` می‌آید؛ خروجی، همان نمایش خواندنی است. هر خطای انتقال (boto/botocore) از `create` بالا می‌رود تا view آن را به ۵۰۲ تبدیل کند.

### نکات
- تمام متادیتای حساس **سمت سرور** استخراج می‌شود؛ کاربر نمی‌تواند اندازه یا دسته را جعل کند.

---

## فایل: `files/views.py`

### هدف فایل
API مبتنی بر DRF برای کل زیرسیستم ذخیره‌سازی.

### کلاس مهم: `StoredFileViewSet`
ترکیبی از mixinهای Create/Retrieve/List/Destroy روی `GenericViewSet`.

- **مجوزها:** `[IsAuthenticated, IsOwnerOrAdmin]` (افزودن `IsAuthenticated` لازم بود تا درخواست‌های بدون احراز هویت به‌جای خطای ۵۰۰ پاسخ ۴۰۳ بگیرند).
- **`lookup_field = "uuid"`** ← آدرس‌دهی منابع با UUID به‌جای id عددی.
- **`get_queryset()`** ← کاربر عادی فقط فایل‌های خودش را می‌بیند؛ کاربر staff همه را.
- **`get_serializer_class()`** ← برای `create` از سریالایزر آپلود، در غیر این‌صورت از سریالایزر خواندن.
- **`create()`** ← اعتبارسنجی، سپس `perform_create`؛ اگر خطای `ClientError`/`BotoCoreError` رخ دهد پاسخ **۵۰۲** برمی‌گرداند (مدیریت درست خطای آپلود). در موفقیت، **۲۰۱**.
- **اکشن `download` (GET جزئی):** یک JSON شامل `url` (امضاشده/عمومی) و `expires_in` (برای عمومی `None`).
- **اکشن `stream` (GET جزئی):** فراخوانی `services.stream_file` با هدر `Range`؛ اگر شیء در باکت نباشد `Http404`، و در خطای انتقال پاسخ ۵۰۲.

نقشهٔ اندپوینت‌ها:

```
POST   /api/files/                 آپلود (multipart: file, visibility)
GET    /api/files/                 فهرست فایل‌های کاربر (ادمین: همه)
GET    /api/files/{uuid}/          متادیتا + URLها
DELETE /api/files/{uuid}/          حذف ردیف + شیء (هم‌گام‌سازی باکت)
GET    /api/files/{uuid}/download/ لینک دانلود امضاشده/عمومی
GET    /api/files/{uuid}/stream/   استریم با پشتیبانی Range (206)
```

### تعامل
از `serializers`، `services`، `permissions` و مدل استفاده می‌کند؛ توسط `files/urls.py` رجیستر می‌شود.

### نکات
- خطاهای ذخیره‌سازی به‌جای ۵۰۰ خام، به ۵۰۲ معنادار تبدیل می‌شوند تا کلاینت بتواند Retry کند.

---

## فایل: `files/permissions.py`

### هدف فایل
مجوز سطح‌شیء برای دسترسی به فایل.

### کلاس مهم: `IsOwnerOrAdmin`
متد `has_object_permission` تنها در صورتی True می‌دهد که کاربر **staff** باشد یا **مالک** همان فایل (`obj.owner_id == request.user.id`).

### تعامل
در `StoredFileViewSet.permission_classes` در کنار `IsAuthenticated` استفاده می‌شود.

### نکات
- چون این کلاس فقط مجوز سطح‌شیء دارد، احراز هویت عمومی توسط `IsAuthenticated` تأمین می‌شود (به همین دلیل هر دو با هم لازم‌اند).

---

## فایل: `files/urls.py`

### هدف فایل
مسیردهی API اپ `files`.

### بخش مهم
یک `DefaultRouter` که `StoredFileViewSet` را با پیشوند `files` و `basename="storedfile"` رجیستر می‌کند. مسیرهای اکشن‌های `download`/`stream` به‌صورت خودکار ساخته می‌شوند.

### تعامل
در `s3/urls.py` ذیل پیشوند `api/` include می‌شود.

---

## فایل: `s3/urls.py`

### هدف فایل
مسیردهی سطح پروژه.

### بخش‌های مهم
- `admin/` ← پنل ادمین جنگو.
- `api/` ← include کردن `files.urls` (کل API ذخیره‌سازی).
- `api-auth/` ← مسیرهای ورود/خروج Session مخصوص DRF (برای API مرورگری).

### تعامل
نقطهٔ ورود همهٔ URLهاست و به اپ `files` و ادمین وصل می‌شود.

---

## فایل: `files/admin.py`

### هدف فایل
یکپارچگی کامل با پنل ادمین جنگو: آپلود (با محاسبهٔ متادیتا هنگام ذخیره)، پیش‌نمایش بندانگشتی تصاویر، لینک دانلود امضاشده، و نمایش اندازهٔ خوانا.

### کلاس مهم: `StoredFileAdmin`
- `list_display` ← نام فایل، مالک، دسته، اندازهٔ خوانا، دیده‌شدن، زمان ساخت.
- `list_filter`، `search_fields`، `date_hierarchy`، و مرتب‌سازی نزولی.
- `readonly_fields` ← فیلدهای محاسبه‌شده (uuid، اندازه، نوع، دسته، ETag، زمان‌ها، پیش‌نمایش، لینک امضاشده) فقط‌خواندنی هستند.
- متدهای نمایشی:
  - `human_size` ← اندازهٔ خوانا.
  - `preview` ← اگر فایل تصویر باشد، یک `<img>` با URL امضاشده نشان می‌دهد (در خطا، پیام «در دسترس نیست»).
  - `signed_link` ← لینک «Download» با URL امضاشده.
  - `save_model` ← هنگام آپلود از طریق ادمین، متادیتا (مالک، نام اصلی، نوع محتوا، اندازه، دسته) را سمت سرور پر می‌کند.

### تعامل
از `services` برای ساخت URLها استفاده می‌کند. حذف از طریق ادمین (تکی یا گروهی) به‌خاطر سیگنال `post_delete` باعث پاک‌شدن شیء از باکت هم می‌شود.

### نکات
- چون متادیتا در `save_model` محاسبه می‌شود، حتی آپلودهای دستی ادمین هم سازگار با API باقی می‌مانند.

---

## فایل: `files/signals.py`

### هدف فایل
هم‌گام نگه‌داشتن باکت با پایگاه‌داده: با حذف هر ردیف `StoredFile`، شیء متناظر هم از باکت پاک می‌شود.

### بخش مهم
گیرندهٔ `post_delete` با نام `delete_object_from_bucket`:
- اگر فایلی وجود داشته باشد، `instance.file.delete(save=False)` را صدا می‌زند (ردیف قبلاً حذف شده، فقط شیء حذف می‌شود).
- خطاها فقط لاگ می‌شوند تا فرایند حذف نشکند.

### چرا `post_delete`؟
این سیگنال برای `instance.delete()`، حذف تکی/گروهی ادمین، **و** `QuerySet.delete()` فعال می‌شود؛ پس همهٔ مسیرهای حذف به‌طور یکنواخت پوشش داده می‌شوند و **شیء یتیم** باقی نمی‌ماند.

### تعامل
در `apps.ready()` بارگذاری می‌شود تا گیرنده‌ها ثبت شوند.

### نکات
- این الگو دقیقاً همان چیزی است که در تست واقعی، باگ «شیء حذف‌نشده در باکت اشتباه» را آشکار کرد؛ با مسیریابی پویا (مدل) و این سیگنال، حذف کاملاً درست شد.

---

## فایل: `files/apps.py`

### هدف فایل
پیکربندی اپ `files`.

### بخش مهم
کلاس `FilesConfig` با `verbose_name="Object Storage"`. در متد `ready()` ماژول `signals` import می‌شود تا گیرنده‌های سیگنال ثبت شوند.

### تعامل
نقطهٔ اتصال سیگنال‌ها به چرخهٔ راه‌اندازی Django است.

---

## فایل: `files/management/commands/storage_selftest.py`

### هدف فایل
یک دستور مدیریتی برای **تست سرتاسری** ذخیره‌سازی روی بک‌اند پیکربندی‌شده (MinIO یا AWS). کل چرخهٔ واقعی را اجرا و گزارش Pass/Fail چاپ می‌کند.

### رفتار
به‌ترتیب: آپلود نمونه‌های image/pdf/video → بررسی وجود شیء در باکت → دریافت URL (امضاشده/عمومی) و چک ۲۰۰ → درخواست Range و چک ۲۰۶ + `Content-Range` → رد آپلود نامجاز/بزرگ → حذف → بررسی **حذف شیء از باکت** (هم‌گام‌سازی). با سوییچ `--keep` فایل‌ها پاک نمی‌شوند.

### تعامل
مستقیماً از `models`، `services` و `validators` استفاده می‌کند؛ ابزار اصلی «گردش‌کار تست» پروژه است.

### نکات
- این دستور هم به‌عنوان تست دود (smoke test) و هم به‌عنوان مستند زندهٔ رفتار سیستم عمل می‌کند.

---

## فایل: `manage.py` و `s3/wsgi.py` / `s3/asgi.py`

### هدف
نقاط ورود اجرای پروژه.

### نکات مهم
- `manage.py` به‌صورت پیش‌فرض `DJANGO_SETTINGS_MODULE=s3.settings.development` را تنظیم می‌کند (تجربهٔ توسعهٔ روان).
- `wsgi.py` و `asgi.py` به‌صورت پیش‌فرض `s3.settings.production` را تنظیم می‌کنند (برای استقرار).

### تعامل
این فایل‌ها تعیین می‌کنند کدام فایل تنظیمات بارگذاری شود و بنابراین کدام بک‌اند ذخیره‌سازی فعال گردد.

---

## جمع‌بندی تعامل کلی اجزا

- **پیکربندی** (`settings/*`) نام باکت‌ها، Endpoint و قوانین را تعیین می‌کند.
- **بک‌اندها** (`storage_backends.py`) اتصال به S3/MinIO را فراهم می‌کنند.
- **مدل** (`models.py`) متادیتا را ذخیره و باکت هر فایل را به‌صورت پویا انتخاب می‌کند.
- **اعتبارسنجی** (`validators.py`) سلامت ورودی را تضمین می‌کند.
- **سرویس‌ها** (`services.py`) URL امضاشده و استریم Range را می‌سازند.
- **API** (`serializers.py` + `views.py` + `urls.py` + `permissions.py`) رابط بیرونی را با کنترل دسترسی فراهم می‌کند.
- **ادمین و سیگنال‌ها** (`admin.py` + `signals.py`) مدیریت و هم‌گام‌سازی حذف را تضمین می‌کنند.

این جداسازی مسئولیت‌ها باعث می‌شود سوئیچ از MinIO به AWS S3 صرفاً یک تغییر پیکربندی باشد، نه تغییر کد.

</div>