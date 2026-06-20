FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

# System deps kept minimal: psycopg uses the binary wheel, Pillow ships wheels.
RUN apt-get update \
    && apt-get install -y --no-install-recommends curl \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --upgrade pip && pip install -r requirements.txt

COPY . .

EXPOSE 8000

# Default to a production-style server. docker-compose overrides this with the
# dev runserver for the local stack.
CMD ["gunicorn", "s3.wsgi:application", "--bind", "0.0.0.0:8000", "--workers", "3"]
