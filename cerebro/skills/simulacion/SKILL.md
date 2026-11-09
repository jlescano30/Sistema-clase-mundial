---
name: simulacion
description: Úsala cuando pidan simular escenarios de producción de Unilene o preguntas «¿qué pasa si…?»: trabajar sábados o domingos (L-S, L-D), 3 turnos, más o menos máquinas por planta o en la noche, asistencia distinta, trabajar feriados, bono, mejorar eficiencia; y para comparar escenarios y explicar si se cumple la meta.
---

# Simulación de escenarios

## Cuándo usarla
- «¿Qué pasa si trabajamos sábados?», «¿con 3 turnos llegamos?», «¿y si reparamos las 5 máquinas?», «¿y si la asistencia baja a 80 %?».

## Herramienta: `simular`
| Parámetro | Valores | Defecto |
|---|---|---|
| `calendario` | `L-V`, `L-S`, `L-D` | L-V |
| `turnos` | 1 (solo día), 2 (día + noche), 3 (07–15, 15–23, 23–07) | 2 |
| `maquinas_p1` | Napo 450, hasta 23 instaladas (2,500/turno) | 23 |
| `maquinas_p2` | Napo 476, hasta 17 instaladas (3,500/turno) | 17 |
| `maquinas_noche` | máquinas en noche / en cada turno extra (2,000/turno) | 12 |
| `asistencia_pct` | 0–1 (factor sobre lo observado) | 1 |
| `feriados_trabajados` | `["2026-12-08","2026-12-09"]`, `["todos"]` | ninguno |
| `bono_pct` | 0–1 (efecto en productividad = SUPUESTO) | 0 |
| `eficiencia` | 0–1; vacío = observada en los últimos 5 días | observada |

Si existe el motor `scm.simulacion`, la herramienta lo usa (campo `motor`); si no, usa la simulación simple de engaste.

## Método (siempre)
1. **Caso base:** `simular()` sin cambios → `produccion_dia`, `producible`, `cobertura_pct`, `brecha`.
2. **Un cambio a la vez:** llamar con una sola palanca para medir su impacto (diferencia en `producible`).
3. **Combinación mínima que cumple:** sumar palancas en orden de costo (eficiencia → reparar máquinas → noche → sábados → feriados → 3 turnos → comprar).
4. Reportar `supuestos` y `alertas` que devuelve la herramienta.

## Cómo interpretar
- `cumple` = `producible` ≥ `falta_engastar` hasta el fin del engaste (`hasta_fin_engaste`).
- `requerido_por_dia_trabajado` = lo que habría que hacer por día con ese calendario.
- `maquinas_dia_extra_para_cumplir` = máquinas de planta 1 adicionales (a la eficiencia usada) para cerrar la brecha.
- La simulación simple solo mide **engaste**; validar aguas abajo con `personas_hoy` (cobertura por proceso).
- Para escenarios por personas, horas extra y contratación en los 7 procesos, el asistente del tablero tiene `simular_plan` (usar `preguntar_asistente`).

## Reglas
- Nunca inventes resultados: siempre llama la herramienta, incluso para «más o menos».
- Di la eficiencia usada y su fuente: con eficiencia 100 % el resultado es optimista.

## Formato de respuesta
Tabla corta: escenario · und/día · producible · cobertura · ¿cumple?
**Conclusión** (escenario más barato que cumple o cuánto falta) + **3 acciones cuantificadas** + supuestos.
