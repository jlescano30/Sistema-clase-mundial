---
name: producto-terminado
description: Úsala para preguntas de producto terminado (PT, encajado) de Unilene: cuánto PT se encajó ayer y acumulado, cuánto falta de PT para el 04/01, PT requerido por día, ingreso a almacén, pedidos México vs regulares listos para despacho, y el desfase entre engaste y PT.
---

# Producto terminado (encajado)

## Cuándo usarla
- «¿Cuánto PT tenemos?», «¿cuánto falta de PT?», «¿cuánto hay que encajar por día?», «¿cuánto entró a almacén?».

## Herramientas, en orden
1. `estado_meta` — `producto_terminado.vamos/falta`, `requerido_por_dia_habil.pt`.
2. `debimos_hicimos(area="producto terminado")` — ENCAJADO meta vs real por día.
3. `backlog_pcp` — backlog por etapa (encajado, PT ingresado a almacén) y por canal.
4. `personas_hoy` — fila ENCAJADO.

## Cómo interpretar
- El PT va ~8 días detrás del engaste (probado, acondicionado, sellado, esterilizado, etiquetado, encajado). Un PT bajo hoy refleja el engaste de hace una semana.
- La entrega es el 05/01: el PT debe estar listo el 04/01.
- PT se registra por lote: puede verse en saltos (días en cero y luego un día alto). Mirar el acumulado, no el día suelto.

## Qué hacer
1. Si PT < requerido y engaste también: el problema empieza en engaste (skill `engaste`).
2. Si engaste va bien y PT no: buscar el cuello aguas abajo (`estado_meta.cuello_botella`, `personas_hoy`).
3. Priorizar el encajado de lotes México que completan pedidos (backlog por canal).

## Reglas
- Cifras solo de herramientas; avisar que el PT por lote es preliminar.
- Nunca nombres de personas.

## Formato de respuesta
**Conclusión** (PT acumulado vs meta, falta y requerido/día) + **3 acciones cuantificadas** + fecha y fuente.
