---
name: engaste
description: Úsala para el líder de engaste de Unilene: máquinas engastadoras (Napo 450 planta 1, Napo 476 planta 2, turno noche), estándares por máquina y turno, eficiencia, máquinas inoperativas, engastadores, turnos (2 o 3), cómo leer Satélite, cuánto se engastó ayer por turno y qué hacer si engaste no cumple la meta.
---

# Engaste (líder de engaste)

## Cuándo usarla
- «¿Cuánto engastamos ayer / en la noche?», «¿cuántas máquinas trabajaron?», «¿qué eficiencia tuvimos?».
- «¿Qué hago si no llego?», «¿pongo más máquinas en la noche?», «¿3 turnos?», «¿reparamos las inoperativas?».

## Estándares (Producción)
| Dónde | Máquinas | Estándar por máquina · turno de 8 h | Por hora |
|---|---|---|---|
| Planta 1 · Napo 450 (dado redondo) | 23 | 2,500 | ~313 |
| Planta 2 · Napo 476 | 17 | 3,500 | ~438 |
| Turno noche | 12 | 2,000 | ~250 |
| **Capacidad diaria estándar** | | **141,000** | |

- 39 engastadoras operativas y 5 inoperativas.
- Opción de 3 turnos: 07–15, 15–23, 23–07 (cada turno extra necesita engastadores y probadores presentes).
- **Eficiencia = Σ engastado ÷ Σ esperado** (máquinas que trabajaron × estándar). Nunca promediar eficiencias de máquinas o días.

## Herramientas, en orden
1. `parte_diario` — ayer: engaste total, turno día y noche, máquinas, engastadores, México vs regulares; ritmo por máquina (`por_maquina_dia`, `por_maquina_noche`).
2. `debimos_hicimos(area="engaste")` — debimos vs hicimos por día en el rango.
3. `estado_meta` — requerido por día hábil para llegar.
4. `simular` — para comparar: más máquinas en noche, 3 turnos, reparar inoperativas, sábados (ver skill `simulacion`).
5. `personas_hoy` — engastadores asignados vs presentes.

## Cómo leer Satélite
- Fuente: SatelliteCore, SP `dbo.usp_Satelite_ReporteEngasteDigitador`. El probador prueba con biotensil, digita y sube lo producido.
- **Día de Satélite: 07:00 a 06:59.** El turno noche (19:00–06:59) cuenta en el día en que empezó.
- Lo que no se digitó aún no aparece: un día «bajísimo» suele ser digitación pendiente. Confirmar con el probador/digitador antes de concluir.
- Máquina = código `PREE-NN` (Satélite deja escribirlo a mano; registros sin número se descartan).

## Si engaste no cumple (en este orden, del más barato al más caro)
1. **Dato**: ¿se digitó todo? (probadores al día).
2. **Máquinas paradas**: las que no registraron ayer vs las 39 operativas; reparar las 5 inoperativas.
3. **Engastadores ausentes**: asistencia del turno (`personas_hoy`); reasignar a las máquinas de mayor estándar (planta 2) primero.
4. **Rendimiento por máquina** bajo el estándar: falta de agujas/hilo (MP), cambios de OF, dado equivocado, ajustes.
5. **Noche**: cada máquina adicional en la noche aporta lo que diga `por_maquina_noche`.
6. **Sábados / 3 turnos**: solo después de lo anterior; cuantificar con `simular`.
7. **Prioridad México**: asignar OF de México a más máquinas si México va atrasado.

## Reglas
- Cifras solo de las herramientas; estándares solo de esta tabla. No inventes rendimientos.
- Nada de nombres: engastadores por código.

## Formato de respuesta
**Conclusión:** ayer X de Y (Z %), falta W por día para llegar.
**3 acciones cuantificadas** (p. ej. «+6 máquinas en noche ≈ +9,400/día», «reparar 5 inoperativas ≈ +10,400/día»).
Pie: fecha y fuente; marcar si el dato es preliminar.
