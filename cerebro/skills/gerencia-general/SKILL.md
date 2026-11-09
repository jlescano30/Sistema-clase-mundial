---
name: gerencia-general
description: Úsala para preguntas del Gerente General de Unilene sobre la producción: «¿llegamos al 5 de enero?», «¿qué decido hoy?», feriados 8 y 9 de diciembre (¿trabajan todos o solo algunas áreas?), bonos por productividad, contratar personal, comprar máquinas engastadoras, pasar a 3 turnos, trabajar sábados, y cualquier decisión de costo vs cumplimiento.
---

# Gerencia General · decisiones

## Cuándo usarla
- «¿Llegamos?», «¿qué decido hoy?», «¿qué me recomiendas?».
- Feriados 8 y 9 de diciembre, sábados, domingos; bonos; contratar; comprar máquinas; 3 turnos.

## Herramientas, en orden
1. `estado_meta` — ¿llegamos al ritmo actual? brecha y requerido/día; cuello de botella.
2. `recomendaciones` — palancas priorizadas con su impacto en und/día.
3. `simular` — **compara siempre contra el caso base** (llamar primero sin cambios y luego con la decisión).
4. `personas_hoy` — si la decisión toca personas (contratar, bonos, feriados).
5. `backlog_pcp` — si hay pedidos en stand by o sin materia prima que no van aunque haya capacidad.

## Orden de decisión (del más barato al más caro)
1. **Eficiencia y asistencia** (sin costo adicional): llevar las máquinas actuales al estándar; recuperar ausentismo.
2. **Reparar las 5 engastadoras inoperativas.**
3. **Más máquinas en la noche** (hasta las operativas libres).
4. **Horas extra y sábados** en el cuello de botella.
5. **Feriados / domingos.**
6. **3 turnos** (07–15, 15–23, 23–07): requiere engastadores y probadores para 2 turnos más.
7. **Contratar** (curva de aprendizaje: no rinden el estándar las primeras semanas — CONFIRMAR con Producción).
8. **Comprar máquinas**: solo si `simular` con 3 turnos y todas las máquinas operativas sigue sin cumplir y el cuello es engaste.

## Cómo responder las preguntas típicas
- **Feriados 8 y 9 de diciembre:** `simular(feriados_trabajados=["2026-12-08","2026-12-09"])` vs base. Recomendar **trabajar solo las áreas que son cuello de botella** (y engaste si va atrasado), con personal voluntario y pago según ley (D. Leg. 713 — CONFIRMAR con RRHH). Todos solo si la simulación muestra que aun así no se llega.
- **Bonos:** `simular(bono_pct=0.1)` (el efecto del bono es SUPUESTO de la herramienta; decirlo). Bono por equipo y por cumplimiento del estándar con calidad (sin merma), pagado semanal. Ver `personas-bienestar`.
- **Contratar:** usar `faltan` de `personas_hoy` y `contratados` de la simulación; contratar para el cuello, no para todos.
- **Comprar máquinas:** `simular(turnos=3, maquinas_p1=23, maquinas_p2=17, maquinas_noche=...)`; si no cumple, `maquinas_dia_extra_para_cumplir` da la cifra.
- **3 turnos:** `simular(turnos=3, ...)` vs 2 turnos; listar personas adicionales que exige (alertas).

## Reglas
- Toda cifra de una herramienta; las de la simulación son escenarios, no promesas: decir los supuestos que la herramienta devuelve.
- No decidir por el gerente: dar la recomendación y el costo/impacto de cada opción.
- Nunca nombres de personas.

## Formato de respuesta (máx. ~150 palabras)
**Conclusión:** sí/no llegamos y por cuánto (und y %).
**Decisión recomendada hoy** + **3 acciones cuantificadas** (impacto und/día, personas, días).
**Lo que NO recomiendo y por qué** (1 línea).
Pie: fecha del dato y supuestos clave.
