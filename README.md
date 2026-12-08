# assets-metadata-remover

Monorepo para **leer y eliminar metadatos** (EXIF, XMP, IPTC, GPS, etc.) de imágenes y videos: incluye el core en Python (librería + CLI), una API HTTP en FastAPI y una interfaz web en React + Vite lista para desplegar con Docker / Dokploy.

## Estructura del monorepo

```
assets-metadata-remover/
├── packages/core/        # metadata-remover-core (librería Python + CLI)
├── apps/api/             # metadata-remover-api (FastAPI, límites, rate limit, Turnstile)
├── apps/web/             # metadata-remover-web (React + Vite + TypeScript)
├── docker/               # Dockerfiles y nginx.conf
├── docker-compose.yml    # Stack completo (web + api) para local o Dokploy
├── pyproject.toml        # Workspace de uv (core + api)
└── pnpm-workspace.yaml   # Workspace de pnpm (web)
```

## Requisitos locales

- Python 3.11+ y [`uv`](https://docs.astral.sh/uv/) (el core soporta desde Python 3.9)
- Node.js 20+ y `pnpm`
- Herramientas del sistema para el core y la API:
  - `exiftool` (imágenes)
  - `ffmpeg` y `ffprobe` (videos)

```bash
# Ubuntu / Debian
sudo apt-get install libimage-exiftool-perl ffmpeg

# macOS
brew install exiftool ffmpeg
```

## Desarrollo local

```bash
# 1. Instalar dependencias de Python (core + api) y web
make install

# 2. Levantar API en http://127.0.0.1:8000 (en una terminal)
make dev-api

# 3. Levantar UI en http://127.0.0.1:5173 (en otra terminal, con proxy a la API)
make dev-web
```

### Tests y verificaciones

```bash
make test        # Tests de core + API (pytest)
make lint        # Ruff sobre core y API
make typecheck   # TypeScript en apps/web
make web-build   # Build de producción del frontend
make build       # Wheel y sdist de metadata-remover-core
```

## API (`apps/api`)

- `GET /healthz` — Estado del servicio y disponibilidad de `exiftool`/`ffmpeg`/`ffprobe`.
- `GET /api/v1/formats` — Extensiones soportadas, límite de subida (`max_upload_mb`) y si Turnstile está activo.
- `POST /api/v1/clean` — Recibe `multipart/form-data` con campo `file` (y opcionalmente `turnstile_token` o cabecera `X-Turnstile-Token`), valida el contenido real del archivo, elimina metadatos, verifica residuos y devuelve un `.zip` con el archivo limpio y `report.json`.
  - Cabeceras de resumen: `X-Fields-Removed`, `X-Bytes-Out`, `X-Verified-Clean`.
  - Códigos de error: `400` formato no soportado / token faltante, `403` Turnstile inválido, `413` archivo excede el límite, `422` vacío o contenido inválido, `429` rate limit, `503` ocupado o herramientas ausentes, `504` timeout.

## Despliegue con Docker / Dokploy

```bash
cp .env.example .env
# Ajusta TURNSTILE_SECRET_KEY, VITE_TURNSTILE_SITE_KEY, MAX_UPLOAD_MB, etc.
docker compose up -d --build
```

La app queda expuesta en `http://localhost:8080` (configurable con `WEB_PORT`). Nginx sirve el frontend estático y hace proxy de `/api/` y `/healthz` hacia el contenedor `api`, que no expone puertos al exterior y corre como usuario no-root con filesystem de solo lectura y `/tmp` en `tmpfs`.

En **Dokploy**, crea un servicio tipo *Docker Compose* apuntando a este repositorio y `docker-compose.yml`:
1. Configura las variables de entorno del `.env.example` (especialmente `TURNSTILE_SECRET_KEY` y `VITE_TURNSTILE_SITE_KEY` si quieres captcha público).
2. Asigna el dominio al servicio `web` (puerto interno `8080`).
3. Nota sobre Cloudflare: si pasas el tráfico por proxy de Cloudflare en plan Free/Pro, el límite de subida de Cloudflare es 100 MB; ajusta `MAX_UPLOAD_MB=95` para que coincida.

## Uso como CLI (`packages/core`)

El paquete `metadata-remover-core` expone el comando `assets-metadata-remover` (los archivos originales nunca se modifican):

```bash
# Leer metadata (tabla o JSON)
assets-metadata-remover read ~/photo.jpg
assets-metadata-remover read ~/Photos --json

# Limpiar una carpeta o archivo
assets-metadata-remover clean ~/Photos -o ~/Photos_clean --report --verify
assets-metadata-remover clean ~/Photos --dry-run
```

**Formatos soportados**
- **Imágenes:** JPG, JPEG, PNG, TIFF, TIF, WebP, HEIC, HEIF, GIF, BMP
- **Videos:** MP4, MOV, MKV, AVI, M4V, WebM, WMV, FLV, 3GP

**Códigos de salida de la CLI**
- `0`: éxito
- `1`: uno o más archivos fallaron al procesarse
- `2`: entrada inválida, ruta de salida insegura o herramientas requeridas ausentes

## Licencia

MIT. Ver [LICENSE](LICENSE).
