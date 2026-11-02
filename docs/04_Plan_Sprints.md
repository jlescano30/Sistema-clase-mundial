# 04 · Plan de sprints

Sprints de una semana. Meta: el comité decide con datos desde hoy, y la producción real se carga sola desde el sprint 1.

| Sprint | Fechas | Entregable | Hecho cuando |
|---|---|---|---|
| **0** | 02–06 nov | Excel de inputs, motor de escenarios, Gold en Excel, dashboard, docs del comité | Comité aprueba escenario y contratación |
| **1** | 09–13 nov | `run.py` lee DS_Engaste / DS_Acondicionado (60.28) y el Excel de SharePoint por Graph. Asistencia desde DS_AsistenciaOperaciones. Real vs. plan diario | Dashboard muestra el real de ayer sin pegar nada |
| **2** | 16–20 nov | `DS_SCM_*` en el pipeline (metadatos + SQL), carril intradía de 15 min, plan por lote desde EP_PROGRAMACIONLOTE. Tasas de acondicionado | Datos al día; cuello de botella por proceso |
| **3** | 23–27 nov | Optimizador de lotes (OR-Tools): secuencia por calibre para reducir setup y merma; plan de mañana por turno y máquina | Planeamiento usa el plan sugerido |
| **4** | 30 nov–04 dic | Agente IA en Teams (LangGraph + Claude): informe de las 07:00 y preguntas en lenguaje natural. Nivel L1: solo sugiere | Informe diario en el canal *Torre de control* |
| 5+ | dic | Pronóstico de asistencia por día de la semana, Monte Carlo de probabilidad de cumplir, evals del agente | Probabilidad de llegar al 5/1 visible a diario |

## Backlog priorizado

1. [S1] Conector Graph al Excel de SharePoint (`Sites.Selected`).
2. [S1] Lector de DS_Engaste y DS_Acondicionado en `src/scm/sources.py`, con cuenta de solo lectura.
3. [S1] Cruce de eficiencia individual por `CodPersona` (hoy se hace por nombre).
4. [S1] Reglas de alertas sobre el real (§5 del doc 01) en el Gold, para que dashboard y agente usen la misma fuente.
5. [S2] Agregar `metadatos_scm.json` al pipeline y los SQL de Gold.
6. [S2] Tasas de acondicionado desde `DS_Acondicionado.Velocidad`.
7. [S3] Optimizador de programación (CP-SAT).
8. [S4] Agente de Teams con evals (20 preguntas reales).

## Roles

| Rol | Persona / área |
|---|---|
| Sponsor | Gerencia General |
| Dueño del producto | Jefe de Proyecto México |
| Datos e IA | Data & Analytics (Ruben Quispe) |
| Planeamiento y Producción | Plan diario, lotes, tasas |
| RRHH | Personal, asistencia, contratación |
| TI | Permisos de Graph, `gold_stg` en 60.28 |
