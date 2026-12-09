# syntax=docker/dockerfile:1

FROM node:22-alpine AS build

WORKDIR /app

RUN npm install -g pnpm@11.25.0

COPY package.json pnpm-lock.yaml pnpm-workspace.yaml ./
COPY apps/web/package.json ./apps/web/package.json

RUN pnpm install --frozen-lockfile --filter metadata-remover-web

COPY apps/web ./apps/web

ARG VITE_TURNSTILE_SITE_KEY=""
ARG VITE_API_BASE_URL=""
ENV VITE_TURNSTILE_SITE_KEY=$VITE_TURNSTILE_SITE_KEY \
    VITE_API_BASE_URL=$VITE_API_BASE_URL

RUN pnpm --filter metadata-remover-web build


FROM nginxinc/nginx-unprivileged:1.30-alpine AS runtime

# La imagen base fija nginx a una versión concreta junto con módulos que no
# usamos (arrastran libxml2, libpng, tiff...). Se quitan, junto con curl, y se
# sube nginx a una versión con los parches de seguridad.
USER root
RUN apk del --no-cache nginx-module-geoip nginx-module-image-filter nginx-module-njs nginx-module-xslt curl \
    && apk add --no-cache "nginx>=1.30.7" \
    && apk upgrade --no-cache
USER 101

COPY docker/nginx.conf /etc/nginx/conf.d/default.conf
COPY docker/nginx/ /etc/nginx/snippets/
COPY --from=build /app/apps/web/dist /usr/share/nginx/html

EXPOSE 8431

HEALTHCHECK --interval=10s --timeout=5s --start-period=10s --retries=3 \
    CMD wget -q -O /dev/null http://127.0.0.1:8431/healthz || exit 1

CMD ["nginx", "-g", "daemon off;"]
