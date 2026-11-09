---
name: probado
description: Úsala para el líder de probado de Unilene: probadores (18 en total por planta y turno), prueba con biotensil, digitación y subida de lo producido a Satélite, retrasos de digitación, por qué el engaste aparece bajo en Satélite, y cuántos probadores se necesitan por turno o con 3 turnos.
---

# Probado (probadores y digitación)

## Cuándo usarla
- «¿Cuántos probadores necesito?», «¿por qué Satélite muestra poco engaste?», «¿la noche ya digitó?».
- Probado como cuello de botella del engaste; organización de la digitación.

## Cómo funciona
- 18 probadores: 7 en planta 1, 7 en planta 2 y 4 en turno noche.
- Cada probador **prueba con biotensil** (resistencia del engaste), **digita** y **sube lo producido a Satélite** (SatelliteCore, SP `dbo.usp_Satelite_ReporteEngasteDigitador`).
- Lo que el probador no sube **no existe** para la Torre: la meta se mide con lo digitado. Día de Satélite 07:00–06:59.
- Referencia derivada de los estándares (CONFIRMAR con Producción): planta 1 ≈ 57,500 por turno ÷ 7 probadores ≈ 8,200 por probador; planta 2 ≈ 59,500 ÷ 7 ≈ 8,500; noche ≈ 24,000 ÷ 4 = 6,000.

## Herramientas, en orden
1. `parte_diario` — engaste por turno; si un turno aparece en blanco o muy bajo → digitación pendiente.
2. `debimos_hicimos(area="probado")` — usa el engaste digitado (probado no tiene registro propio en el Gold).
3. `personas_hoy` — asistencia del proceso de engaste (los probadores están dentro de engaste).
4. `simular(turnos=3, ...)` — si se evalúan 3 turnos: cada turno extra necesita probadores (la herramienta lo alerta).

## Cómo interpretar
- Engaste del día muy por debajo del promedio de los 5 días previos, con máquinas registradas normales → **retraso de digitación**, no caída de producción.
- Turno noche vacío por la mañana = normal hasta que se digite; el parte lo marca **EN CURSO**.
- Si el probado no da abasto, se acumula engaste sin probar: el engaste real de planta será mayor que Satélite y el ciclo a acondicionado se retrasa.

## Qué hacer
1. Cierre de digitación por turno: todo lo probado se sube antes del fin del turno (meta: 0 lotes pendientes al cambio de turno).
2. Balancear probadores según máquinas activas (más máquinas en noche → más probadores en noche).
3. Si se suman turnos o máquinas, sumar probadores en la misma proporción y capacitar en biotensil antes.

## Reglas
- Cifras solo de herramientas; la referencia por probador es derivada y debe decirse «referencia, CONFIRMAR».
- Nunca nombres de probadores o digitadores: solo códigos.

## Formato de respuesta
**Conclusión** (¿es producción o es digitación?) + **3 acciones cuantificadas** + fecha y fuente.
