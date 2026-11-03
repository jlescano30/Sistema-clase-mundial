# 06 · Manual del código

## Módulos (`src/scm/`)

| Módulo | Qué hace | Entrada | Salida | Comando |
|---|---|---|---|---|
| `cuadro.py` | Lee la hoja *Diseño vista general* buscando cada tabla por su título | `cuadro_margenes_mexico ok.xlsx` | dict: total, 1.ª entrega, 2027, 2028, regulares | (lo usan otros) |
| `mapping.py` | Centro de proceso + centro de costo → 7 procesos, rol y turno | códigos de SatelliteCore | `dim_proceso_scm` | (lo usan otros) |
| `headcount.py` | Personas por proceso, turno y rol (asignados, presentes, faltas) | ReporteAsignacion.xlsx | resumen + planilla de 7 filas | `python -m scm.headcount <xlsx>` |
| `pcp.py` | Lee el PCP: programa de engaste, ingresos reales, lotes | `UNIFICADO PCP.xlsm` | `plan_engaste_dia`, `real_operacion_dia`, `lotes_pcp` | `python -m scm.pcp <xlsm>` |
| `bootstrap_inputs.py` | Crea el Excel de inputs desde las fuentes (una vez) | cuadro + asignación + eficiencia | `data/input/inputs_scm.xlsx` | ver README |
| `ingest.py` | Refresco diario de las hojas operativas del Excel de inputs | archivos o `--fuente sql` | `inputs_scm.xlsx` | `python -m scm.ingest --asignacion … --pcp …` |
| `sources.py` | Conectores de producción: SQL Server (DS_*) y SharePoint (Graph) | `.env` | DataFrames | (lo usa ingest) |
| `engine.py` | Motor: calendario, plantilla, simulación persona-día, contratación mínima, recomendación | inputs | escenarios | (lo usa run) |
| `monitor.py` | Productividad por proceso, personas que faltan, matriz diaria, pedidos | inputs | `agg_personal_proceso`, `fact_monitor_dia`, `fact_pedidos` | (lo usa run) |
| `run.py` | Orquesta: escenarios + seguimiento + monitor + alertas → Gold | inputs | `data/gold/gold_scm.xlsx` | `python -m scm.run` |
| `store.py` | Lectura del Gold (Excel o SQL) y escritura de capturas (SQLite o SQL Server) | env | | |
| `api.py` | API FastAPI y servidor de la app web/móvil | Gold + prd | `/api/*`, `/app/*` | `uvicorn scm.api:app --port 8080` |
| `reporte_gerencia.py` | HTML autocontenido para Gerencia (distribución + plan diario de PT) | cuadro + inputs | `data/gold/plan_gerencia.html` | `python -m scm.reporte_gerencia --cuadro …` |
| `reporte_monitor.py` | Monitor autocontenido (sin servidor) | Gold | `data/gold/monitor_diario.html` | `python -m scm.reporte_monitor` |
| `mapeo.py` | Excel de mapeo Producción → Bronce → Silver → Gold y hojas SCM_* en el linaje | catálogo interno | `docs/Mapeo_Datos_SCM.xlsx` | `python -m scm.mapeo --linaje …` |
| `hub.py` | CSV del Hub de Datos → asistencia por proceso, engaste, PT; diagnóstico de vigencia | `Datos e IA/Produccion/*.csv` | `headcount_dia`, `produccion_real`, `fuentes_datos` | `python -m scm.hub` |
| `control.py` | Excel maestro que llenan los supervisores (sin macros) y su lector | — / `Control_Diario_Produccion.xlsx` | `captura_planta` | `python -m scm.control generar <ruta>` |
| `ciclo.py` | Ciclo engaste → acondicionado → esterilizado → encajado por día; periodos | inputs + plan PCP | `fact_ciclo_dia`, `agg_periodos` | (lo usa run) |
| `asesor.py` | Semáforo, planes operativos, recomendaciones y respuestas frecuentes | Gold | `dim_estado_general`, `fact_recomendaciones`, `fact_planes_operativos`, `faq_asistente` | (lo usa run) |
| `agente.py` | Asistente IA: Claude + herramientas de solo lectura sobre el Gold | Gold | respuesta | `python -m scm.agente "pregunta"` |
| `reporte_torre.py` | Torre de control autocontenida (logo y datos embebidos) | Gold | `data/gold/torre_control.html` | `python -m scm.reporte_torre --copia …` |

## Endpoints de la API

| Método | Ruta | Uso |
|---|---|---|
| GET | `/api/health` | Estado y fecha del Gold |
| GET | `/api/monitor` | Matriz diaria + personas por proceso + pedidos (con capturas del día) |
| GET | `/api/gold`, `/api/gold/{tabla}` | Tablas Gold |
| GET | `/api/headcount?fecha=` | Personas por proceso de una fecha |
| GET | `/api/catalogos` | Procesos, turnos, causas de merma y paro |
| POST/GET | `/api/captura/produccion` | Registro por turno desde el celular |
| POST/GET | `/api/captura/asistencia` | Ajustes de asistencia |
| GET | `/app/monitor`, `/app/captura` | App Angular |
| GET | `/`, `/monitor`, `/captura` | Versiones HTML simples (respaldo) |

## App Angular (`web/`)

Angular 18 con componentes standalone, signals, control flow (`@if`/`@for`), carga diferida por ruta y `HttpClient` con fetch.

```
web/src/app/
  core/models.ts          contratos de la API (alineados con Gold)
  core/api.service.ts     llamadas HTTP
  features/monitor/       KPIs, personas por proceso, matriz diaria, pedidos
  features/captura/       formulario móvil (reactive forms) + registros del día
```

Desarrollo: `cd web && npm ci && npx ng serve` (con `proxy.conf.json` envía `/api` a `localhost:8080`).
Producción: el `Dockerfile` compila con `--base-href /app/` y la API la sirve.

## Rutina diaria hasta que el pipeline esté listo

```bash
cd src
python -m scm.ingest --asignacion "<ReporteAsignacion de hoy>.xlsx" --pcp "<UNIFICADO PCP.xlsm>"
python -m scm.run                       # ~3 min
python -m scm.reporte_monitor --copia "<carpeta>/Monitor_Diario_Clase_Mundial.html"
```

## Reglas del código

- Los números los calcula Python, nunca un LLM.
- No renombrar hojas ni columnas del Gold: la API, Angular y el pipeline las leen por nombre.
- `data/` nunca va a git (nombres de personas). Las pruebas usan datos sintéticos: `python -m pytest -q`.
- Lectura de producción siempre con cuentas de solo lectura; la única escritura es `prd.scm_*`.
