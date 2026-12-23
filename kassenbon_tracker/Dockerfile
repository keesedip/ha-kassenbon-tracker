ARG BUILD_FROM=python:3.12-slim-bookworm
FROM ${BUILD_FROM}

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    DATA_DIR=/data \
    PATH="/opt/venv/bin:${PATH}"

RUN set -eux; \
    if command -v apt-get >/dev/null 2>&1; then \
        apt-get update && apt-get install -y --no-install-recommends \
            python3 \
            python3-venv \
            tesseract-ocr \
            tesseract-ocr-deu \
            poppler-utils \
            tzdata \
        && rm -rf /var/lib/apt/lists/*; \
    elif command -v apk >/dev/null 2>&1; then \
        apk add --no-cache \
            python3 \
            py3-pip \
            py3-pillow \
            py3-cryptography \
            tesseract-ocr \
            tesseract-ocr-data-deu \
            poppler-utils \
            tzdata \
            gcc \
            musl-dev \
            python3-dev \
            libffi-dev \
            jpeg-dev \
            zlib-dev; \
    else \
        echo "Unsupported base image: neither apt-get nor apk found" >&2; \
        exit 1; \
    fi

WORKDIR /app

COPY requirements.txt /app/requirements.txt
RUN python3 -m venv --system-site-packages /opt/venv \
    && /opt/venv/bin/pip install --no-cache-dir --upgrade pip \
    && /opt/venv/bin/pip install --no-cache-dir -r /app/requirements.txt

COPY app /app/app
COPY run.sh /app/run.sh
RUN chmod +x /app/run.sh

LABEL \
    org.opencontainers.image.title="Kassenbon Tracker" \
    org.opencontainers.image.description="Home Assistant App zum Auslesen, Kategorisieren und Auswerten von PDF-Kassenbons." \
    org.opencontainers.image.licenses="MIT"

EXPOSE 8099

CMD ["/app/run.sh"]
