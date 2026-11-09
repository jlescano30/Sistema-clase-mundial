---
name: etiquetado-troquelado
description: Úsala para el líder de etiquetado y troquelado de Unilene: capacidad de cajas y soportes (referencia 200 mil en 24 h con 21 personas), personas en etiquetado, si etiquetado frena el producto terminado, y cómo organizar turnos para acompañar el ritmo de esterilizado y encajado.
---

# Etiquetado y troquelado

## Cuándo usarla
- «¿Etiquetado llega?», «¿cuántas personas necesito en etiquetado/troquelado?», «¿cuántas cajas y soportes salen por día?».

## Referencia de capacidad (Producción, CONFIRMAR)
- **~200,000 entre cajas y soportes en 24 h con 21 personas** → ≈ 9,500 por persona por día ≈ 8,300 por hora de planta.
- Comparar con el requerido de PT por día (`estado_meta.requerido_por_dia_habil.pt`).

## Herramientas, en orden
1. `estado_meta` — requerido de PT por día.
2. `personas_hoy` — fila ETIQUETADO: asignados, presentes, und/persona real, requeridos, faltan, cobertura.
3. `debimos_hicimos(area="etiquetado")` — etiquetado no tiene registro diario propio: se usa ENCAJADO (PT) como resultado.
4. `backlog_pcp` — cuánto espera en encajado.

## Cómo interpretar
- Si la cobertura de etiquetado ≥ 100 % y encajado está bajo, el problema no es etiquetado (mirar esterilizado o encajado).
- Si la referencia (200 mil / 24 h) supera el requerido de PT, etiquetado no debería ser el cuello: revisar abastecimiento de cajas/soportes impresos y material.

## Qué hacer
1. Asegurar cajas y soportes impresos para 2–3 días (evitar paradas por material).
2. Ajustar turnos a lo que sale de esterilizado (no etiquetar en vacío).
3. Si falta gente: la cifra `faltan` de `personas_hoy`; mover de procesos con cobertura > 100 %.

## Reglas
- La referencia 200 mil/24 h/21 personas es de Producción: decir «referencia, CONFIRMAR». Avance real solo de herramientas.
- Nunca nombres de personas.

## Formato de respuesta
**Conclusión** (¿etiquetado alcanza el requerido de PT?) + **3 acciones cuantificadas** + fecha y fuente.
