# Publicar Ghostfile con Cloudflare Tunnel

La web se expone **solo** a través de un túnel de Cloudflare (`cloudflared`). El servidor
no abre puertos de entrada: nginx queda en la red interna de Docker y en
`127.0.0.1:8431`, y lo único que lo alcanza desde fuera es el túnel.

```
visitante ──HTTPS──> Cloudflare (WAF, DDoS, TLS) ──túnel──> cloudflared ──> web (nginx :8431) ──> api
```

> **Regla de oro:** nginx confía en la cabecera `CF-Connecting-IP` para conocer la IP
> real del visitante. Eso solo es seguro si el origen **no es accesible sin pasar por
> Cloudflare**. No asignes además un dominio de Dokploy/Traefik al servicio `web` ni
> publiques su puerto en `0.0.0.0`: quien llegara directo podría falsear su IP y
> saltarse los límites por IP.

## 1. Crear el túnel

1. Cloudflare → **Zero Trust → Networks → Tunnels → Create a tunnel → Cloudflared**.
2. Nombre: `ghostfile`. Copia el **token**.
3. En **Public hostname** añade:
   - Hostname: `ghostfile.synapsynclabs.com`
   - Service: **HTTP** → `web:8431`

Cloudflare crea el registro DNS (proxied) automáticamente.

## 2. Activar el túnel en el despliegue

En Dokploy (o en tu `.env`):

```env
COMPOSE_PROFILES=cloudflare
CLOUDFLARE_TUNNEL_TOKEN=<token>
```

Y quita cualquier dominio de Dokploy asignado a `web`. Luego `docker compose up -d --build`.
El puerto interno de `web` cambió de `8080` a `8431`.

## 3. Ajustes recomendados en Cloudflare

| Dónde | Ajuste |
|---|---|
| SSL/TLS → Overview | Modo **Full (strict)** |
| SSL/TLS → Edge Certificates | **Always Use HTTPS** activado, **Minimum TLS 1.2** |
| Security → Bots | **Bot Fight Mode** activado |
| Security → WAF → Managed rules | Cloudflare Managed Ruleset activado |
| Security → WAF → Rate limiting rules | `POST` a `/api/v1/clean` y `/api/v1/analyze`: 10 peticiones / 10 min por IP → Block. (La API ya limita 20 por hora y por tipo; esto corta antes) |
| Caching → Cache Rules | **Bypass cache** para `URI Path starts with /api/` |
| DNS | **DNSSEC** activado |
| Zero Trust (opcional) | Si es una herramienta interna, protégela con **Access** |

Los archivos subidos tienen un límite de **100 MB** en los planes Free/Pro (por eso
`MAX_UPLOAD_MB=95`).

## 4. Comprobar

```bash
# cabeceras de seguridad
curl -sI https://ghostfile.synapsynclabs.com | grep -iE 'strict-transport|content-security|x-frame'

# el origen no debe responder directamente desde internet
curl -m 5 http://<IP-del-servidor>:8431   # debe fallar (timeout/refused)
```

## Tracker de uso

La API guarda un registro por petición en SQLite (`/data/tracker.db`, volumen
`tracker-data`): fecha, evento (`analyze`/`clean`), resultado, **IP**, país, user agent,
**nombre**, tipo y tamaño del archivo, campos encontrados, si tenía GPS, si quedó
verificado y la duración. **No** guarda el contenido del archivo, los valores de su
metadata ni las coordenadas. Se borra lo anterior a `TRACKER_RETENTION_DAYS` (90 por defecto).

```bash
make stats              # informe resumido (DAYS=30 para acotar)
make stats-csv          # exporta los eventos a events.csv
docker compose exec api python -m metadata_remover_api.stats --days 7
```

El acceso es solo por línea de comandos en el servidor: no hay ningún endpoint que
exponga estos datos.

**Privacidad:** como se guardan IPs y nombres de archivo (datos personales según RGPD y
normas similares), la web lo avisa en el pie de página. Si tienes usuarios en la UE,
considera añadir una política de privacidad con la base legal (interés legítimo:
seguridad y prevención de abuso) y el plazo de conservación.
