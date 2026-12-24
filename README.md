# Ghostfile

> Tus archivos, sin rastro. (Repositorio: `assets-metadata-remover`.)

Monorepo para **leer y eliminar metadatos** (EXIF, XMP, IPTC, GPS, etc.) de imágenes y videos: incluye el core en Python, una API HTTP en FastAPI, un CLI en npm (`ghostfile`) y una interfaz web en React + Vite lista para desplegar con Docker / Dokploy.

## Estructura del monorepo

```
assets-metadata-remover/
├── packages/core/        # metadata-remover-core (librería Python)
├── apps/api/             # metadata-remover-api (FastAPI, límites, rate limit, Turnstile)
├── apps/web/             # metadata-remover-web (React + Vite + TypeScript)
├── packages/cli/         # ghostfile (CLI en npm, para personas y agentes)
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

- `GET /healthz` — Solo indica si el servicio puede trabajar (`ok` / `degraded`).
- `GET /api/v1/formats` — Extensiones soportadas, límite de subida (`max_upload_mb`) y si Turnstile está activo.
- `POST /api/v1/clean` — Recibe `multipart/form-data` con campo `file` (y opcionalmente `turnstile_token` o cabecera `X-Turnstile-Token`), valida el contenido real del archivo, elimina metadatos, verifica residuos y devuelve el archivo limpio (`<nombre>-clean.<ext>`) con las cabeceras `X-Fields-Removed`, `X-Bytes-Out` y `X-Verified-Clean`. Acepta `remove` (categorías separadas por coma) para limpiar solo una parte. Para varios archivos, la web los envía uno a uno y arma el ZIP en el navegador.
- `POST /api/v1/analyze` — Mismo formulario que `clean`, pero solo **lee** la metadata y devuelve JSON (`count`, `fields[{key, value}]`, `location`). No limpia ni conserva el archivo. Usa su propio límite por hora y comparte los códigos de error de `clean`.
  - Cabeceras de resumen: `X-Fields-Removed`, `X-Bytes-Out`, `X-Verified-Clean`.
  - Códigos de error: `400` formato no soportado / token faltante, `403` Turnstile inválido, `413` archivo excede el límite, `422` vacío o contenido inválido, `429` rate limit, `503` ocupado o herramientas ausentes, `504` timeout, `408` subida demasiado lenta.

## Despliegue con Docker / Dokploy

```bash
cp .env.example .env
# Ajusta TURNSTILE_SECRET_KEY, VITE_TURNSTILE_SITE_KEY, MAX_UPLOAD_MB, etc.
docker compose up -d --build
```

**Turnstile:** además de `TURNSTILE_SECRET_KEY` y `VITE_TURNSTILE_SITE_KEY`, define `API_NETWORK_INTERNAL=false`. Por defecto la API no tiene salida a internet y no podría verificar los tokens (responde `503`). Si el stack ya estaba levantado, ejecuta `docker compose down` antes para que se recree la red. Si aun así responde `503`, comprueba que el contenedor `api` resuelva DNS: un firewall del host puede bloquear la subred por defecto (`10.183.42.0/28`). En ese caso, permite esa subred o cambia `API_INTERNAL_SUBNET` y `WEB_LOOPBACK_SUBNET`.

**Memoria:** los archivos se procesan en `/tmp` (RAM). Si subes `MAX_UPLOAD_MB` o `MAX_CONCURRENT`, ajusta el tamaño de `tmpfs` (mínimo `MAX_CONCURRENT × 2 × MAX_UPLOAD_MB`) y `mem_limit` en `docker-compose.yml`, y `client_max_body_size` en `docker/nginx/upload.conf`.

La app queda en `http://localhost:8431` (configurable con `WEB_PORT`, solo en `127.0.0.1`). Nginx sirve el frontend estático y hace proxy de `/api/` y `/healthz` hacia el contenedor `api`, que no expone puertos al exterior y corre como usuario no-root con filesystem de solo lectura y `/tmp` en `tmpfs`.

En **Dokploy**, crea un servicio tipo *Docker Compose* apuntando a este repositorio y `docker-compose.yml`, con las variables del `.env.example`.

**Publicación con Cloudflare:** la web se expone solo mediante un túnel de Cloudflare (`COMPOSE_PROFILES=cloudflare` + `CLOUDFLARE_TUNNEL_TOKEN`), sin abrir puertos ni asignar un dominio de Dokploy. Guía paso a paso y ajustes de seguridad en [docs/DEPLOY-CLOUDFLARE.md](docs/DEPLOY-CLOUDFLARE.md).

## Seguridad

- **Origen cerrado:** solo `cloudflared` alcanza nginx; la API vive en una red sin salida a internet (salvo Turnstile).
- **Contenedores:** usuario no-root, sistema de ficheros de solo lectura, sin capabilities, límites de CPU/memoria/procesos, imágenes sin vulnerabilidades altas o críticas con parche (escaneadas con Trivy).
- **Archivos hostiles:** se valida el tipo real (no la extensión), `ffmpeg`/`ffprobe` solo abren ficheros locales de los contenedores permitidos, tope de tamaño, de tiempo y de concurrencia, y todo temporal se borra al terminar.
- **Abuso:** límite por IP y hora en la API, límite de peticiones y de conexiones por IP en nginx, y las reglas de Cloudflare de la guía.
- **Cabeceras:** CSP estricta, HSTS, `X-Frame-Options`, `Permissions-Policy`, COOP/CORP en todas las rutas.
- **Datos:** el tracker interno no guarda contenido ni metadata (ver la guía) y su base de datos es privada (`0600`).

## Estadísticas de uso

```bash
make stats            # informe: peticiones, IPs únicas, top IPs/países, tipos, errores, latencia
make stats-csv        # exporta todos los eventos a events.csv
```

## Uso como CLI (`packages/cli`)

`ghostfile` corre en tu máquina: no sube archivos ni usa la API, y nunca modifica los originales. Requiere Node 18.11+ y está en [npm](https://www.npmjs.com/package/ghostfile):

```bash
npx ghostfile read ~/photo.jpg
npx ghostfile clean ~/Photos --json
npx ghostfile clean photo.jpg --keep author,description
```

Se publica solo: cada push a `main` que cambie el paquete sube una versión nueva si el CI pasa. El CLI y la web comparten reglas (`rules.json`) y un test de paridad comprueba que limpien igual.

Más detalles, incluido el skill para agentes, en [packages/cli/README.md](packages/cli/README.md).

**Formatos soportados**
- **Imágenes:** JPG, JPEG, PNG, TIFF, TIF, WebP, HEIC, HEIF, GIF
- **Videos:** MP4, MOV, MKV, AVI, M4V, WebM, WMV, FLV, 3GP

**Códigos de salida de la CLI**
- `0`: éxito
- `1`: algún archivo falló o conservó metadata
- `2`: no se hizo nada (argumentos inválidos, ruta insegura o herramientas ausentes)

## Licencia

MIT. Ver [LICENSE](LICENSE).
