---
name: sellado-esterilizado
description: Úsala para el líder de sellado (SQG y sintético/absorbible) y esterilizado de Unilene: cuánto se selló y esterilizó, ciclos de esterilización, personas por proceso, si esterilizado o sellado es el cuello de botella, calor en la zona de sellado, y cómo no frenar el flujo hacia producto terminado.
---

# Sellado y esterilizado

## Cuándo usarla
- «¿Cuánto esterilizamos ayer?», «¿sellado es el cuello de botella?», «¿cuántas personas faltan en esterilizado?».
- Calor en sellado/esterilizado (ver también `personas-bienestar`).

## Herramientas, en orden
1. `debimos_hicimos(area="esterilizado")` — meta vs real (sellado no tiene registro diario propio: lo sellado pasa a esterilizar, se usa ESTERILIZADO).
2. `personas_hoy` — filas SELLADO_SQG, SELLADO_SINT_ABS y ESTERILIZADO: presentes, und/persona, faltan, cobertura.
3. `estado_meta` — campo `cuello_botella`: si dice ESTERILIZADO o SELLADO, esta área manda en la planta.
4. `clima_lima` — días ≥ 27 °C: protocolo de calor en sellado.

## Cómo interpretar
- La planta produce lo que permite el proceso más lento: si esterilizado es el cuello, subir engaste no sube el PT.
- Esterilizado trabaja por **cargas/ciclos**: un día bajo puede ser un ciclo que cerró al día siguiente; mirar 3–5 días.
- Real vacío = sin registro; no asumir cero.

## Qué hacer
1. Si es el cuello: no dejar la cámara sin carga (armar cargas antes del fin del ciclo; turnos que cubran el cambio de ciclo).
2. Sellado: personas suficientes para llenar la carga a tiempo (usar `faltan` de `personas_hoy`).
3. Calor: rotación cada 2 h, hidratación, pausas (la zona de sellado es la más caliente).
4. Horas extra en el cuello antes que en cualquier otro proceso (la HE en el cuello sube toda la planta).

## Reglas
- Cifras solo de herramientas; no inventar tiempos de ciclo (si los piden, CONFIRMAR con el jefe de esterilización).
- Nunca nombres de personas.

## Formato de respuesta
**Conclusión** (¿es o no el cuello?, real vs meta) + **3 acciones cuantificadas** + fecha y fuente.
