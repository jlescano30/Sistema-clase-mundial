# Sistema de Producción Clase Mundial — Torre de Control México

Seguimiento y simulación del plan de fabricación de la **licitación México (28 M de suturas)**. La 1.ª entrega es de 5.5 M el 5 de enero de 2027, más la producción regular.

- Simula **escenarios configurables**: L-V, L-S o L-D; con o sin feriados; con o sin horas extra; eficiencia; asistencia.
- Calcula **cuántos operarios contratar** en engaste para llegar a cada hito, con curva de aprendizaje y tope de 45 máquinas.
- Proyecta el **avance diario por persona** y lo compara con la producción real.
- **Recomienda** un escenario con reglas deterministas. La IA explica, no inventa números.

> Para el comité: [docs/00_Resumen_Comite.md](docs/00_Resumen_Comite.md)


## Novedades (rama feat/produccion)

| Qué | Dónde |
|---|---|
| Monitor diario (matriz meta / personas / real / brecha, personas que faltan por proceso, pedidos) | `/app/monitor` (Angular) · `dashboard/monitor.html` |
| Registro de turno desde el celular | `/app/captura` |
| Plan para Gerencia (distribución de la licitación + PT diario al 5/1) | `python -m scm.reporte_gerencia` |
| Mapeo Producción → Bronce → Silver → Gold | `docs/Mapeo_Datos_SCM.xlsx` |
| Producción y despliegue (Docker + Entra ID) | [docs/05_Produccion_Despliegue.md](docs/05_Produccion_Despliegue.md) |
| Manual del código | [docs/06_Manual_Codigo.md](docs/06_Manual_Codigo.md) |

## Estructura

```
sistema-clase-mundial/
├── README.md · CLAUDE.md · pyproject.toml · .env.example · .gitignore
├── docs/
│   ├── 00_Resumen_Comite.md          decisión, escenarios, supuestos
│   ├── 01_Analisis_Capacidad.md      demanda, productividad real, modelo, resultados
│   ├── 02_Arquitectura_Lakehouse.md  servidores, bases, tablas, Bronze→Silver→Gold, SharePoint
│   ├── 03_Excel_Inputs_y_Gold.md     diccionario del Excel de inputs y del Gold
│   └── 04_Plan_Sprints.md            sprints, backlog, roles
├── src/scm/
│   ├── bootstrap_inputs.py           arma inputs_scm.xlsx desde las fuentes (una vez)
│   ├── engine.py                     motor: calendario, plantilla, simulación, solver de contratación, recomendación
│   ├── run.py                        inputs → Gold (gold_scm.xlsx)
│   └── excel.py                      lectura/escritura de tablas de Excel
├── sql/
│   ├── gold/                         load_DS_SCM_*.sql (sobre DS_Engaste, DS_Acondicionado, DS_AsistenciaOperaciones)
│   └── metadatos/metadatos_scm.json  entradas para medallion_pipeline
├── dashboard/index.html              Torre de Control (HTML + SheetJS + Chart.js; lee el Gold en el navegador)
├── tests/                            pytest con datos sintéticos
└── data/                             NO se versiona (datos reales y nombres)
    ├── input/inputs_scm.xlsx
    └── gold/gold_scm.xlsx
```

## Uso

```bash
# 1) una vez: crear el Excel de inputs desde las fuentes
cd src
python -m scm.bootstrap_inputs --cuadro "<cuadro_margenes_mexico ok.xlsx>" \
  --asignacion "<ReporteAsignacion.xlsx>" --eficiencia "<EFICIENCIA CORREGIDA.xlsx>"

# 2) cada día: actualizar data/input/inputs_scm.xlsx y regenerar el Gold (~2 min)
python -m scm.run

# 3) abrir dashboard/index.html y cargar data/gold/gold_scm.xlsx

# pruebas
cd .. && python -m pytest -q
```

Con uv: `uv sync && uv run --directory src python -m scm.run`

## Subir a GitHub

```bash
git init && git add . && git commit -m "Sistema Clase Mundial: sprint 0"
gh repo create unilene/sistema-clase-mundial --private --source . --push
```

El repo debe ser **privado**. `data/` y `.env` están excluidos: nunca subas nombres de personas ni credenciales.
