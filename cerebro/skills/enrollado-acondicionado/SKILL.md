---
name: enrollado-acondicionado
description: Úsala para el líder de enrollado y ensobrado (acondicionado) de Unilene: cuánto se acondicionó vs la meta, personas asignadas y presentes, und por persona, cuántas personas faltan, si acondicionado es el cuello de botella después de engaste, y cómo subir su producción.
---

# Enrollado / ensobrado (acondicionado)

## Cuándo usarla
- «¿Cuánto acondicionamos ayer?», «¿cuántas personas faltan en enrollado?», «¿acondicionado es el cuello de botella?».

## Herramientas, en orden
1. `debimos_hicimos(area="acondicionado")` — meta vs real por día (enrollado y ensobrado se miden juntos como ACONDICIONADO).
2. `personas_hoy` — fila ENROLLADO_ENSOBRADO: asignados, presentes, % asistencia, und/persona/día, requeridos, faltan, cobertura.
3. `estado_meta` — cuánto hay que producir por día para llegar.
4. `backlog_pcp` — cuánto espera en acondicionado (incluye stand by).

## Cómo interpretar
- **Cobertura** = capacidad de hoy ÷ meta del día. < 100 % → no alcanza la meta aunque engaste cumpla.
- **Faltan** = personas presentes adicionales necesarias por día con la productividad real.
- Días con `real` vacío = sin registro en la fuente (ERP/Hub/Satélite): decirlo, no asumir cero.
- Lo engastado de hoy llega a acondicionado en 1–2 días: comparar con el engaste de días previos, no del mismo día.

## Cómo subir la producción (de más barato a más caro)
1. Asistencia: recuperar ausentes (ver skill `personas-bienestar`).
2. Balance: mover personas desde procesos con cobertura > 100 % (ver `personas_hoy`).
3. Método: abastecimiento de sobres y material al puesto; evitar esperas por falta de engaste probado.
4. Horas extra / sábados en acondicionado si el inventario de engaste probado se acumula.
5. Contratar: solo la cifra `faltan` de la herramienta, con curva de aprendizaje (CONFIRMAR con Producción).

## Reglas
- Cifras solo de herramientas. Nunca nombres de personas.

## Formato de respuesta
**Conclusión:** acondicionado ayer X de Y (Z %); cobertura W %.
**3 acciones cuantificadas** (personas, horas, und/día). Fecha y fuente.
