# Migración de la Torre de Control al servidor de producción

**Para:** el equipo de Infraestructura, junto con Data & Analytics.
**De:** el servidor de desarrollo `172.168.20.34` (`/opt/produccion/sistema-clase-mundial`).
**A:** el servidor de producción (en esta guía: `PROD` = su IP o nombre).

La Torre corre en Docker. Migrarla requiere tres cosas:
1. levantar el **mismo código** (repo de GitHub o imagen exportada);
2. copiar la **configuración** (`.env`, con secretos);
3. copiar los **datos de estado** (`data/` y la carpeta de Excel).

No hay base de datos que instalar: la Torre lee SQL Server en solo lectura.

---

## 1. Qué se migra

| Qué | Dónde está en desarrollo | ¿Se puede regenerar? | Cómo se lleva |
|---|---|---|---|
| Código | repo `unilene-ia/sistema-clase-mundial`, rama `main` | sí | `git clone` (opción A) o imagen exportada (opción B) |
| Imagen Docker `scm:latest` (y `scm-wilson-teams:latest`) | Docker del servidor | sí, se construye desde el código | `docker compose build` (A) o `docker save/load` (B) |
| **`.env`** (credenciales) | `/opt/produccion/sistema-clase-mundial/.env` | **no** | `scp`, por separado, `chmod 600` |
| **`data/pcp.db`** (lo que registra PCP: programa del día, metas, máquinas paradas, anulaciones) | `.../data/pcp.db` | **no**: es lo único que no existe en otro sistema | dentro del paquete de datos |
| `data/wilson/auditoria.jsonl` (auditoría de Wilson, usuario con hash) | `.../data/wilson/` | no | dentro del paquete de datos |
| `data/gold`, `data/bronze`, `data/input` (Gold, cachés, `inputs_scm.xlsx`) | `.../data/` | casi todo (el job lo recalcula) | dentro del paquete de datos |
| Excel bajados de SharePoint y CSV del Hub | `/opt/produccion/scm-datos` | sí (el job los vuelve a bajar) | dentro del paquete de datos |

## 2. Requisitos del servidor de producción

| Recurso | Mínimo recomendado |
|---|---|
| Sistema operativo | Ubuntu Server 22.04 o 24.04 (x86_64) |
| CPU / RAM / disco | 2 vCPU · 8 GB RAM · 30 GB libres |
| Software | Docker Engine y el plugin `docker compose`, `git`, `curl` |
| Usuario | un usuario del grupo `docker` (no hace falta root para operar) |
| Puerto de entrada | `8280/tcp` desde la red interna (o el que se defina en `SCM_PUERTO`) |

### Salidas de red que necesita (firewall)

| Destino | Puerto | Para qué | ¿Obligatorio? |
|---|---|---|---|
| `172.168.60.20` (SatelliteCore, PROD_UNILENE2) | 1433 | producción en vivo (solo lectura) | **sí** |
| `172.168.60.28` (DWH_DATASET_UNILENE) | 1433 | Gold / dataset (solo lectura) | **sí** |
| `login.microsoftonline.com`, `graph.microsoft.com`, `*.sharepoint.com` | 443 | bajar los Excel de SharePoint | **sí** |
| `github.com` | 443 | bajar el código (opción A) | solo con la opción A |
| `pypi.org`, `files.pythonhosted.org`, `deb.debian.org`, `packages.microsoft.com`, `registry-1.docker.io` | 443 | construir la imagen (opción A) | solo con la opción A |
| `api.anthropic.com` | 443 | preguntas libres de Wilson con IA | opcional |
| `*.botapi.skype.com`, `*.service.signalr.net` (con WebSocket), `smba.trafficmanager.net` | 443 | Wilson en Teams (Socket Mode) | solo si se activa Teams |

Sobre SQL Server 2012 (172.168.60.20): solo negocia TLS 1.0/1.1. La imagen ya trae el ajuste de OpenSSL que lo permite (`Dockerfile`, `OPENSSL_CONF`). No hay que tocar nada en el servidor.

---

## 3. Preparar el servidor de producción (una vez)

```bash
# como usuario con sudo
sudo apt-get update && sudo apt-get install -y git curl
sudo mkdir -p /opt/produccion/scm-datos
sudo chown -R $USER /opt/produccion
```

Docker: si no está instalado, el script del repo lo instala (Docker Engine y compose desde el repositorio oficial). En el paso 4A se clona el repo y se corre ahí:
```bash
sudo bash /opt/produccion/sistema-clase-mundial/scripts/deploy_ubuntu.sh --instalar-docker
# cerrar sesión y volver a entrar para que el usuario quede en el grupo docker
docker info >/dev/null && echo "Docker OK"
```

---

## 4. Levantar el código y la imagen

Hay dos opciones; elijan una.

### Opción A (recomendada): clonar de GitHub y construir en producción

Requiere salida a GitHub y a los repositorios de paquetes (tabla del punto 2). El repo es privado, así que hace falta **una deploy key de solo lectura** o un token de lectura. Data & Analytics la genera en GitHub › Settings › Deploy keys.

```bash
cd /opt/produccion
git clone --branch main https://github.com/unilene-ia/sistema-clase-mundial.git
#   (con deploy key: git clone git@github.com:unilene-ia/sistema-clase-mundial.git)
cd sistema-clase-mundial
git log -1 --oneline        # debe ser el mismo commit que está en desarrollo
docker compose build        # construye scm:latest (5–10 min la primera vez)
```

### Opción B: sin internet, llevando la imagen ya construida

En **desarrollo** (172.168.20.34):
```bash
cd /opt/produccion/sistema-clase-mundial
git log -1 --oneline                                   # anotar el commit
docker save scm:latest | gzip > /tmp/torre_imagen.tar.gz
# si se usará Wilson en Teams:
docker image inspect scm-wilson-teams:latest >/dev/null 2>&1 && docker save scm-wilson-teams:latest | gzip > /tmp/torre_wilson_imagen.tar.gz
git archive --format=tar.gz -o /tmp/torre_codigo.tar.gz HEAD   # el código (sin .env ni data/)
ls -lh /tmp/torre_*.tar.gz
```

Copiar a **producción**, directo si los servidores se ven, o pasando por una PC:
```bash
scp /tmp/torre_imagen.tar.gz /tmp/torre_codigo.tar.gz usuario@PROD:/tmp/
```

En **producción**:
```bash
mkdir -p /opt/produccion/sistema-clase-mundial
tar xzf /tmp/torre_codigo.tar.gz -C /opt/produccion/sistema-clase-mundial
gunzip -c /tmp/torre_imagen.tar.gz | docker load        # → Loaded image: scm:latest
[ -f /tmp/torre_wilson_imagen.tar.gz ] && gunzip -c /tmp/torre_wilson_imagen.tar.gz | docker load
docker images | grep scm
```

Con la opción B **no** se ejecuta `docker compose build`; se usa la imagen cargada. Para actualizar más adelante hay que repetir el `docker save/load`, o pasarse a la opción A.

---

## 5. Configuración: el `.env`

El `.env` tiene las credenciales (SQL Server, SharePoint, Teams, clave interna). **Nunca va en git, ni por correo, ni por chat.**

Desde **desarrollo** hacia **producción**:
```bash
scp /opt/produccion/sistema-clase-mundial/.env usuario@PROD:/opt/produccion/sistema-clase-mundial/.env
```

En **producción**:
```bash
cd /opt/produccion/sistema-clase-mundial
sed -i 's/\r$//' .env && chmod 600 .env
nano .env
```

Variables a revisar en producción:

| Variable | Valor en producción |
|---|---|
| `SCM_TORRE_URL` | la dirección nueva, p. ej. `http://PROD:8280` (o el nombre DNS que asignen) |
| `SCM_PUERTO` | `8280`, o el puerto libre que definan |
| `SCM_DATOS_HOST` | `/opt/produccion/scm-datos` |
| `SCM_SATELITE_*`, `SCM_VIVO_*`, `SCM_SQL_*` | recomendado: un usuario propio de solo lectura para producción (`torre_lector`, permisos en `sql/satelite/permisos.sql`) en vez de reutilizar el de desarrollo |
| `SCM_CLIENT_ID` / `SCM_CLIENT_SECRET` / `SCM_TENANT_ID` | app de SharePoint: la misma, o una nueva para producción |
| `SCM_TEAMS_*`, `SCM_API_KEY`, `SCM_WILSON_TEAMS` | Wilson en Teams (ver punto 9) |

Para comprobar que no falte ninguna variable, sin mostrar los secretos:
```bash
docker compose config --quiet && echo "CONFIG OK"
awk -F= '/^[A-Z_]+=/{print $1" = "(length($2)?"(con valor)":"(VACÍO)")}' .env
```

---

## 6. Datos de estado: el corte

El único dato que no se puede regenerar es lo que PCP registró en la Torre (`data/pcp.db`). Para no perder registros, se detiene la Torre de desarrollo mientras se copia. Son unos 15 minutos.

**6.1 Avisar a PCP** que no registre en la Torre durante 15 minutos.

**6.2 En desarrollo:** detener y empaquetar. Solo se detiene; no se borra nada.
```bash
cd /opt/produccion/sistema-clase-mundial
docker compose stop job api
sudo tar czf /tmp/torre_datos_$(date +%F_%H%M).tar.gz \
     -C /opt/produccion/sistema-clase-mundial data \
     -C /opt/produccion scm-datos
ls -lh /tmp/torre_datos_*.tar.gz
sudo chown $USER /tmp/torre_datos_*.tar.gz
scp /tmp/torre_datos_*.tar.gz usuario@PROD:/tmp/
```

**6.3 En producción:** descomprimir y dar permisos al usuario del contenedor (uid 1000).
```bash
cd /opt/produccion
tar xzf /tmp/torre_datos_*.tar.gz -C /opt/produccion/sistema-clase-mundial data
tar xzf /tmp/torre_datos_*.tar.gz -C /opt/produccion scm-datos
sudo chown -R 1000:1000 /opt/produccion/sistema-clase-mundial/data /opt/produccion/scm-datos
ls -la /opt/produccion/sistema-clase-mundial/data/pcp.db     # debe existir
```

---

## 7. Levantar en producción

```bash
cd /opt/produccion/sistema-clase-mundial
docker compose up -d api job
docker compose ps                      # api: Up (healthy) · job: Up   (esperar ~30 s)
curl -s http://localhost:8280/api/health
# primera corrida del recálculo (Satélite → Gold → HTML), 1–3 min:
docker compose run --rm --no-deps --entrypoint /bin/sh job /app/scripts/job_torre.sh --una-vez
```

También se puede usar el script del repo, que hace estas mismas comprobaciones y vuelve al último commit bueno si algo falla. Solo con la opción A:
```bash
bash /opt/produccion/sistema-clase-mundial/scripts/deploy_ubuntu.sh
```

### Lista de verificación

| Prueba | Resultado esperado |
|---|---|
| `http://PROD:8280` desde una PC de la red | abre la Torre con el logo y «En vivo dd/mm hh:mm» |
| Pulsar **⟳ Actualizar** | en 1–2 min cambia la hora de «En vivo» |
| `#/engaste` | gráfico diario, personas, productividad y líder de engaste con números |
| `/pcp` | se ven los registros de PCP anteriores (prueba de que `pcp.db` llegó) |
| «Pregúntale a Wilson» › «¿cómo vamos?» | responde con números |
| `docker compose logs --tail 50 job` | sin `ERROR` de SQL Server ni de SharePoint |

---

## 8. Que se recupere sola (vigilante) y respaldo

```bash
crontab -e
# vigilante: si api o job se caen o los quitan, los vuelve a levantar (no borra nada)
*/5 * * * * /bin/sh /opt/produccion/sistema-clase-mundial/scripts/vigilante_torre.sh
# respaldo diario de los registros de PCP y la auditoría (a las 23:30)
30 23 * * * tar czf /opt/produccion/respaldos/torre_$(date +\%F).tar.gz -C /opt/produccion/sistema-clase-mundial data/pcp.db data/wilson
```
```bash
mkdir -p /opt/produccion/respaldos
```

Infraestructura define cuántos respaldos conservar y si se copian a otro equipo.

**No usen** `docker compose down`, `docker rm` ni `docker system prune` en este servidor. Quitan la Torre. Para un mantenimiento planificado, primero `touch .mantenimiento`, después `docker compose stop`, y al terminar `rm .mantenimiento`.

---

## 9. Wilson en Teams

**Solo un servidor puede tener encendido `wilson-teams`** con el mismo bot. Con dos conectados, cada mensaje llega a uno u otro y las respuestas se mezclan.

```bash
# en desarrollo: apagarlo
cd /opt/produccion/sistema-clase-mundial && docker compose --profile teams stop wilson-teams
# en producción: probar y encender
docker compose --profile teams build wilson-teams        # (opción B: ya viene con docker load)
docker compose --profile teams run --rm wilson-teams python -m scm.wilson_teams_socket --probar
docker compose --profile teams up -d wilson-teams
docker compose logs -f --tail 50 wilson-teams            # esperar «socket ready» de amer, emea y apac
```

Detalle completo en `docs/23_Wilson_Teams_Socket_Mode.md`.

---

## 10. Después del corte

1. **Dirección:** publicar la nueva URL (ideal: un nombre DNS interno, p. ej. `torre.unilene.local` → `PROD`). Actualizar `SCM_TORRE_URL` y ejecutar `docker compose up -d api`.
2. **Desarrollo** queda detenido y sirve como respaldo inmediato. Si se vuelve a usar como desarrollo, levantarlo con otro `SCM_PUERTO` o avisar que no es la oficial. No encender ahí `wilson-teams`.
3. **Volver atrás (rollback):** si producción falla, en desarrollo `docker compose up -d api job`. Los datos siguen ahí, porque solo se detuvo.

## 11. Cómo se actualiza producción en adelante

El flujo recomendado: se prueba en desarrollo, se hace el merge a `main` y luego se actualiza producción.

```bash
cd /opt/produccion/sistema-clase-mundial
git pull
docker compose up -d --build api job
docker compose ps
```

Para volver a la versión anterior: `git log --oneline -5`, después `git checkout <commit>` y `docker compose up -d --build api job`.

## 12. Lo que Infraestructura debe confirmar antes del corte

- [ ] IP y nombre del servidor de producción; sistema operativo; quién tiene sudo.
- [ ] Opción A (GitHub) u opción B (imagen exportada).
- [ ] Reglas de firewall del punto 2 abiertas, sobre todo 1433 hacia 60.20 y 60.28, y 443 hacia Microsoft.
- [ ] Usuario SQL de solo lectura para producción (o se reutiliza el actual).
- [ ] Puerto de entrada (8280) y nombre DNS.
- [ ] Ventana de 15 minutos para el corte, coordinada con PCP.
- [ ] Dónde se guardan los respaldos de `pcp.db`.
