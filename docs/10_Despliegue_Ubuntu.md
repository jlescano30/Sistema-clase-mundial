# Despliegue en un servidor Ubuntu

**Script:** `scripts/deploy_ubuntu.sh`
**Servicios:** dos contenedores Docker:
- `api`: FastAPI con `/torre`, `/api/torre` y `/api/asistente`.
- `job`: recalcula la Torre cada hora, de 06:00 a 22:00.

**Rutas:** el código va en `/opt/produccion/sistema-clase-mundial` y los datos de entrada en `/opt/produccion/scm-datos`.

## 1. Primera vez (servidor limpio, Ubuntu 22.04 o 24.04)

```bash
# como usuario con sudo
curl -fsSLO https://raw.githubusercontent.com/unilene-ia/sistema-clase-mundial/main/scripts/deploy_ubuntu.sh
sudo bash deploy_ubuntu.sh --instalar-docker    # instala Docker y compose, crea /opt/produccion y scm-datos
exit                                            # salir y volver a entrar (grupo docker)
```

El repo es privado. Si `curl` falla, copie el script con `scp` o clone primero con un token de lectura (deploy key de GitHub).

Antes del primer despliegue hay que copiar, **una sola vez y por fuera de git**, los parámetros, las metas y los feriados:

```powershell
# desde la PC de Data & Analytics
scp "C:\Unilene\Proyectos IA\sistema-clase-mundial\data\input\inputs_scm.xlsx" usuario@172.168.20.34:/opt/produccion/sistema-clase-mundial/data/input/
```

## 2. Desplegar o actualizar

```bash
BRANCH=feat/produccion bash /opt/produccion/sistema-clase-mundial/scripts/deploy_ubuntu.sh   # cuando el PR esté en main: sin BRANCH
```

El primer despliegue crea `.env` desde `.env.example` (con `chmod 600`). Complete el archivo y vuelva a correr el script:

| Variable | Para qué | Obligatoria |
|---|---|---|
| `SCM_SATELITE_USER` / `SCM_SATELITE_PASSWORD` | Usuario de solo lectura en SatelliteCore (EXECUTE del SP de engaste + SELECT de `TBMEngasteDigitador`, ver `sql/satelite/permisos.sql`). Si faltan, usa `SCM_VIVO_*`. | Recomendada |
| `ANTHROPIC_API_KEY` | Asistente con Claude. Sin la clave responde el asesor por reglas. | Después del visto bueno de Seguridad |
| `SCM_API_KEY` | Protege las escrituras si no hay Entra App Proxy delante. | Recomendada |
| `SCM_DATOS_HOST` | Carpeta de datos del host (por defecto `/opt/produccion/scm-datos`) | No |
| `SCM_PUERTO` | Puerto publicado (por defecto 8080) | No |

Pasos del script:
1. Actualiza el código con `git pull --ff-only`.
2. Construye la imagen y ajusta los permisos de `data/` y de la carpeta de datos.
3. Corre una vez el job: Satélite → ingesta → Gold → HTML.
4. Levanta `api` y `job` y espera el healthcheck.
5. Prueba `/api/health`, `/torre` y `/api/torre`.

**Si algo falla, vuelve solo al último commit que se desplegó bien.**

Otros comandos:
- **Estado:** `bash .../deploy_ubuntu.sh --estado`
- **Logs del job:** `docker compose logs -f job`

## 3. Cómo llegan los datos a `/opt/produccion/scm-datos`

```
scm-datos/
├── hub/                               CSV del Hub de Datos (AsistenciaOperaciones, Engaste, Acondicionado, PedidosProduccion, ...)
├── UNIFICADO PCP.xlsm                 PCP
├── cuadro_margenes_mexico ok.xlsx     Comercial (opcional)
├── Control_Diario_Produccion.xlsx     supervisores (opcional)
├── Reales_Validados.csv               correcciones manuales (opcional)
└── Torre_Control_Diaria.html          SALIDA: HTML autocontenido, se regenera cada hora
```

Opciones, de la más rápida a la definitiva:

1. **Carpeta compartida de Windows (CIFS).** Se monta en el servidor la carpeta que ya sincroniza OneDrive:
   ```bash
   sudo apt-get install -y cifs-utils
   # /etc/fstab (credenciales en /root/.smb-scm, chmod 600):
   //PC-O-SERVIDOR/Produccion  /opt/produccion/scm-datos/hub  cifs  credentials=/root/.smb-scm,ro,uid=1000,gid=1000,iocharset=utf8  0  0
   ```
2. **rclone desde SharePoint.** Usa una app de Entra con permiso `Sites.Selected` (solo el sitio Hub de Datos), más un cron cada hora:
   ```cron
   40 6-22 * * *  rclone copy hubdatos:"Shared Documents/Datos e IA/Produccion" /opt/produccion/scm-datos/hub --include "*.csv"
   ```
3. **SQL de solo lectura a SatelliteCore (hecho para engaste: SP oficial).** Elimina los CSV del Hub para asistencia, engaste y acondicionado (`--fuente sql`, cuando TI entregue el usuario).

## 4. Publicación y seguridad

- **Acceso para gerencia y Teams:** Microsoft Entra Application Proxy hacia `http://172.168.20.34:8080`, con login de Microsoft, y la URL como pestaña en Teams.
- **Puerto:** no exponer el 8080 a internet; solo red interna o el proxy (`ufw allow from 172.168.0.0/16 to any port 8080`).
- **Secretos:** solo en `.env` (`chmod 600`). `data/` y `scm-datos/` no van a git.
- **Cuentas de origen:** de solo lectura (SQL con EXECUTE del SP y SELECT/`db_datareader`).
- **Respaldo:** `data/input/inputs_scm.xlsx` y `scm-datos/Reales_Validados.csv`. El resto se recalcula.
