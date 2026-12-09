# syntax=docker/dockerfile:1

FROM python:3.13-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    PATH="/app/.venv/bin:$PATH"

# `upgrade` aplica los parches de seguridad publicados después de la imagen base.
RUN apt-get update \
    && apt-get -y upgrade \
    && apt-get install -y --no-install-recommends \
        libimage-exiftool-perl \
        ffmpeg \
        ca-certificates \
    && rm -rf /var/lib/apt/lists/*

RUN pip install --no-cache-dir uv

WORKDIR /app

COPY pyproject.toml uv.lock ./
COPY packages/core/pyproject.toml packages/core/README.md packages/core/LICENSE ./packages/core/
COPY apps/api/pyproject.toml ./apps/api/

RUN uv sync --frozen --no-dev --package metadata-remover-api --no-install-workspace

COPY packages/core/src ./packages/core/src
COPY apps/api/src ./apps/api/src

RUN uv sync --frozen --no-dev --package metadata-remover-api

# El instalador ya no hace falta: fuera pip, setuptools y uv del Python del sistema.
RUN pip uninstall -y uv pip setuptools wheel

# /data guarda la base de datos del tracker (volumen). El resto del filesystem es de solo lectura.
RUN useradd --create-home --uid 10001 --shell /usr/sbin/nologin appuser \
    && mkdir /data && chown -R appuser:appuser /app /data

USER appuser

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/healthz', timeout=3).status == 200 else 1)"

CMD ["uvicorn", "metadata_remover_api.main:app", \
     "--host", "0.0.0.0", "--port", "8000", \
     "--no-proxy-headers", \
     "--workers", "1"]
