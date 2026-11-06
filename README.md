# Sistema de Producción Clase Mundial: Torre de Control México

Seguimiento diario y simulación del plan de fabricación de la **licitación México (28 M de suturas)**. La 1.ª entrega es de 5.5 M el 05/01/2027 y se suma a los pedidos regulares.

- **Torre de control diaria** (`/torre`): responde a cuatro preguntas.
  - ¿Cumplimos la meta o no?
  - ¿Cuánto se produjo la semana pasada, ayer y hoy?
  - ¿Cuántas personas hay en cada etapa del ciclo? (engaste → acondicionado → esterilizado → encajado/PT)
  - ¿Qué hacemos para cumplir?
- **Asesor determinista + asistente IA**. Las reglas calculan el semáforo, el plan operativo (L-V, L-S o L-D, con o sin horas extra, con o sin contratación) y las recomendaciones. Claude solo explica esas cifras y responde en lenguaje natural. Nunca calcula.
- **Motor de escenarios.** Calcula cuántos engastadores contratar, con curva de aprendizaje y un tope de 45 máquinas.
- **Datos desde el Hub de Datos y el PCP.** La asistencia, el engaste, el producto terminado y el plan por etapa se leen sin carga manual. Lo que ningún sistema registra (sellado, esterilizado, encajado por turno) lo llena planta en el Control diario.

> Para el comité: [docs/00_Resumen_Comite.md](docs/00_Resumen_Comite.md) · Torre y asistente: [docs/08_Torre_Control_y_Asistente_IA.md](docs/08_Torre_Control_y_Asistente_IA.md)

## Páginas

| Página | Para qué | Ruta (app) | Versión sin servidor |
|---|---|---|---|
| Torre de control | Gerencia y jefes: cumplimiento, ciclo, recomendaciones, asistente IA | `/torre` | `python -m scm.reporte_torre` |
| Monitor diario | Matriz meta / personas / real / brecha, control por proceso, pedidos | `/monitor`, `/app/monitor` | `python -m scm.reporte_monitor` |
| Registro de turno | Supervisores desde el celular | `/captura`, `/app/captura` | `Control_Diario_Produccion.xlsx` |
| Escenarios | Simulación de calendario y contratación | `/` | `dashboard/index.html` + Gold |

## Estructura

```
sistema-clase-mundial/
├── README.md · CLAUDE.md · pyproject.toml · .env.example · Dockerfile · docker-compose.yml
├── docs/                      00 comité … 08 torre y asistente IA, Mapeo_Datos_SCM.xlsx
├── src/scm/
│   ├── hub.py · pcp.py · headcount.py · control.py · cuadro.py · sources.py   lectura de fuentes
│   ├── ingest.py                                        refresco diario -> data/input/inputs_scm.xlsx
│   ├── engine.py · monitor.py · ciclo.py · asesor.py    cálculo (determinista)
│   ├── run.py                                           inputs -> Gold (data/gold/gold_scm.xlsx)
│   ├── agente.py                                        asistente IA (Claude + herramientas sobre el Gold)
│   ├── api.py · store.py                                FastAPI: /api/*, páginas y app Angular
│   └── reporte_*.py · mapeo.py                          HTML autocontenidos y mapeo de datos
├── dashboard/                 torre.html, monitor.html, captura.html, index.html, assets/ (logo Unilene)
├── web/                       app Angular 18 (/app)
├── sql/                       DDL del esquema prd, consultas (asistencia de hoy), cargas Gold
├── tests/                     pytest con datos sintéticos (sin red)
└── data/                      NO se versiona (datos reales y nombres)
```

## Uso diario

Un solo comando en PowerShell (busca el Python de Anaconda o usa `SCM_PYTHON`):

```powershell
.\scripts\actualizar_torre.ps1            # Hub + PCP + Control + Reales_Validados.csv -> abre Torre_Control_Diaria.html
.\scripts\actualizar_torre.ps1 -Servidor  # además levanta http://localhost:8080/torre (asistente IA si hay ANTHROPIC_API_KEY)
```

El engaste viene **directo de Satélite** en cada actualización: `EXEC dbo.usp_Satelite_ReporteEngasteDigitador` (cifra oficial, día 07:00–06:59) más el detalle de `TBMEngasteDigitador` (turno, máquina, engastador, probador). Ver [docs/13](docs/13_Satelite_Directo_y_Actualizar.md). `Reales_Validados.csv` queda solo para correcciones manuales de otras operaciones.

**Meta unificada y agente.** La meta es **9,064,608 suturas al 05/01/2027**: Proyecto México 5,764,608, más regulares de noviembre 1,600,000 y de diciembre 1,700,000, en días L-V sin feriados. El panel «🤖 Asistente · parte del día» de la Torre (`scm.parte`) muestra:
- cuánto se engastó ayer en el turno día y en el noche, con las máquinas que trabajaron;
- cuánto fue de México y cuánto de PT;
- las personas presentes y cuánto faltó;
- la brecha acumulada desde el 02/11;
- cuánto hay que hacer por día y qué recomienda.

El asistente IA lo consulta con la herramienta `parte_diario`. El modelo de datos y los pasos para completarlo están en [docs/14](docs/14_Modelo_Datos_y_Agente_Torre.md).

Paso a paso:

```bash
cd src
python -m scm.ingest --hub "C:\Unilene\Lakehouse\Datos e IA\Produccion" \
  --pcp "<UNIFICADO PCP.xlsm>" --control "<Control_Diario_Produccion.xlsx>"
python -m scm.run                                   # Gold (~1 min)
python -m scm.reporte_torre --copia "<carpeta>/Torre_Control_Diaria.html"
uvicorn scm.api:app --port 8080                     # http://localhost:8080/torre
```

El asistente IA necesita `ANTHROPIC_API_KEY` en `.env` (`pip install -e ".[ia]"`). Sin la clave, responde el asesor con reglas.

Servidor Ubuntu (Docker, api + job cada hora): `BRANCH=feat/produccion bash scripts/deploy_ubuntu.sh` · ver [docs/10_Despliegue_Ubuntu.md](docs/10_Despliegue_Ubuntu.md)

Pruebas: `python -m pytest -q` · con uv: `uv sync --all-extras && uv run pytest`

Hooks de git (husky): después de clonar, `npm install` una vez.
- **pre-commit:** bloquea datos y secretos (`data/`, `.env`, `*.xlsx`, `*.csv`, `*.pbix`, claves en el diff), corre `ruff check` sobre los `.py` modificados y luego `pytest`.
- **commit-msg:** exige que la primera línea tenga entre 10 y 100 caracteres.

## Reglas

- Los números los calcula Python; el LLM solo explica (ver `CLAUDE.md`).
- `data/` y `.env` nunca van a git. El repo es **privado**.
- Las fuentes de producción se leen con cuentas de solo lectura. La única escritura es `prd.scm_*`.
