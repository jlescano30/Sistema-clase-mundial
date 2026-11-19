---
name: datos-fuentes
description: Úsala cuando pregunten de dónde sale un número de la Torre de Control de Unilene o por qué dos reportes no coinciden: Satélite vs Power BI vs Hub de Datos vs PCP vs ERP, el día de Satélite de 07:00 a 06:59, dato en curso o preliminar, digitación pendiente, fecha de actualización del Gold, y qué datos faltan.
---

# Datos y fuentes

## Cuándo usarla
- «¿De dónde sale este número?», «¿por qué Power BI dice otra cosa?», «¿el dato de hoy está completo?», «¿qué falta registrar?».

## Fuentes (de la más directa a la menos)
| Dato | Fuente | Notas |
|---|---|---|
| Engaste (total, turno, máquina, México) | **Satélite** (SatelliteCore, SP `dbo.usp_Satelite_ReporteEngasteDigitador`) | Manda en engaste. Lo digita el probador. |
| Acondicionado, esterilizado, PT | ERP PROD_UNILENE2 / **Hub de Datos** | PT se registra por lote (saltos). |
| Asistencia y personas | Hub de Datos (asistencia) y ReporteAsignacion | Preliminar antes de las marcaciones. |
| Plan, backlog, OF, México | **PCP** (UNIFICADO PCP en SharePoint) | Foto con fecha. |
| Tableros históricos | **Power BI** | Se refresca con retraso; no es la fuente del día. |
| Meta | Excel 01.Original (General · Resumen), `scm/metas.py` | 9,692,912 de PT al 05/01/2027 (engaste 7,342,912). |
| Clima | Open-Meteo | Pronóstico, sin API key. |

## Reglas de tiempo
- **Día de Satélite: 07:00 a 06:59.** El turno noche (19:00–06:59) cuenta en el día en que empezó.
- El día de hoy siempre está **EN CURSO**: no se suma al acumulado ni se compara con la meta completa.
- La Torre se actualiza con ⟳ Actualizar o cada 30 min en el servidor; el campo `fecha_datos`/`generado` dice cuándo.

## Por qué no coinciden
- Satélite vs Power BI: Power BI aún no se refrescó, o usa día calendario 00:00–23:59 en lugar de 07:00–06:59.
- Satélite vs lo que dice planta: falta digitar (probadores).
- PT vs encajado del día: PT entra por lote.
- Hub vs Satélite en engaste: en los días que trae el SP, Satélite reemplaza al Hub.

## Herramientas
1. `estado_meta` / `parte_diario` — traen `fuente_datos` y la fecha del dato.
2. `preguntar_asistente("¿Qué datos faltan?")` — el tablero lista fuentes, hasta qué fecha llegan y qué falta registrar.

## Reglas
- Nunca «corregir» un número a mano: explicar la diferencia y quién debe registrar el dato (Producción, PCP, TI).
- Nunca nombres de personas (las tablas con nombres no se exponen al asistente).

## Formato de respuesta
**Conclusión** (cuál es el dato correcto y por qué) + **3 acciones** (quién registra qué, para cuándo) + fecha de cada fuente.
