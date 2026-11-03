# 05 · Producción: cómo se despliega y cómo se usa desde web y celular

## ¿Siempre se cargará `gold_scm.xlsx` a mano?

**No.** Cargar el Excel es solo el modo de trabajo del sprint 0. En producción nadie carga archivos:

| | Sprint 0 (hoy) | Producción |
|---|---|---|
| Datos de entrada | Excel (PCP, asignación, cuadro) | Lakehouse: Bronce y Silver de SatelliteCore / PROD_UNILENE2 + SharePoint por Graph + `prd.scm_*` |
| Gold | `data/gold/gold_scm.xlsx` | Tablas `gold_scm.*` en 172.168.60.28 (`SCM_GOLD_SOURCE=sql`) |
| Recalculo | `python -m scm.run` a mano | Contenedor `job`: 06:30 y cada hora |
| Dashboard | HTML abierto con doble clic | **Link**: `https://scm.unilene.com/app/monitor` (Angular) |
| Registro de planta | No existe | `/app/captura` en el celular; guarda en `prd.scm_registro_turno` |

## Arquitectura

```
 Celular / PC ──HTTPS──► Entra ID Application Proxy (login Microsoft 365) ──► 172.168.20.34:8080
                                                                              ┌────────────────────────────┐
                                                                              │ contenedor api (FastAPI)   │
                                                                              │  /app/*   Angular (web+móvil)│
                                                                              │  /api/*   JSON              │
                                                                              └────────┬───────────┬───────┘
                                                                         lee gold_scm.*│           │escribe prd.scm_*
                                                                                       ▼           ▼
                                                    172.168.60.28 DWH_DATASET_UNILENE (Gold + esquema prd)
                                                                                       ▲
                                     contenedor job: ingest (Lakehouse + PCP SharePoint) + run (motor) cada hora
```

## Pasos para desplegar (una vez)

1. **DBA (60.28):** ejecutar `sql/prd/ddl_prd_scm.sql`. Crear el esquema `gold_scm` y dos cuentas:
   - `svc_scm_lectura`: SELECT en `gold`, `gold_scm` y `dbo.DS_*`;
   - `svc_scm_app`: INSERT/SELECT solo en `prd`.
2. **TI (Entra ID):** registrar dos apps:
   - "SCM Graph": permiso `Sites.Selected` sobre el sitio *Proyecto Licitación - México*, para leer el PCP y los inputs sin descargarlos;
   - "SCM Web": publicada con **Application Proxy** apuntando a `http://172.168.20.34:8080`, con preautenticación Entra ID. Así funciona en el celular sin VPN, y la app recibe el usuario en `X-MS-CLIENT-PRINCIPAL-NAME`.
3. **Servidor 172.168.20.34:** `git clone`, copiar `.env.example` a `.env` y completarlo, luego `docker compose up -d --build`.
4. **Pipeline Lakehouse:** agregar las entradas de `sql/metadatos/metadatos_scm.json` y las tablas FALTA de `docs/Mapeo_Datos_SCM.xlsx` (hoja Faltantes).
5. **Celular:** abrir el link y elegir "Agregar a pantalla de inicio". Queda como app.

## Variables de entorno (`.env`)

| Variable | Ejemplo | Para qué |
|---|---|---|
| `SCM_GOLD_SOURCE` | `sql` | De dónde lee la API el Gold |
| `SCM_SQL_SERVER` / `SCM_SQL_DATABASE` / `SCM_SQL_USER` / `SCM_SQL_PASSWORD` | `172.168.60.28` / `DWH_DATASET_UNILENE` | Lectura del Gold y de DS_* |
| `SCM_PRD_URL` | `mssql+pyodbc://svc_scm_app:***@172.168.60.28/DWH_DATASET_UNILENE?driver=ODBC+Driver+18+for+SQL+Server&TrustServerCertificate=yes` | Escritura de capturas |
| `SCM_TENANT_ID` / `SCM_CLIENT_ID` / `SCM_CLIENT_SECRET` | | Graph (SharePoint) |
| `SCM_DRIVE_ID` / `SCM_ITEM_ID` / `SCM_PCP_ITEM_ID` | | Archivos fijados por id |
| `SCM_API_KEY` | | Solo si se expone sin Application Proxy |

## Operación diaria

| Hora | Quién | Qué |
|---|---|---|
| 06:00 | SatelliteCore | Se crea la asignación del día |
| 06:30 | job | Ingesta + motor → Gold (personas de hoy, metas, escenarios) |
| Cada turno | Supervisores (celular) | Registran producción, merma y paros en `/app/captura` |
| Cada hora | job | Recalcula; el monitor muestra la brecha del día |
| 07:30 | Reunión diaria | `/app/monitor`: personas que faltan por proceso, brecha acumulada, pedidos |

## Alternativa con Power BI

Las tablas `gold_scm.*` también sirven a Power BI (la App Proceso Operaciones ya existe) y a su app móvil. Recomendación: **Angular para operar** (registrar, matriz del día, escenarios) y **Power BI para reportar** a la gerencia.
