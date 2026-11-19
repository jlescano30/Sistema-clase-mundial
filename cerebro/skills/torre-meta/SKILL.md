---
name: torre-meta
description: Úsala cuando pregunten por la meta de producción de Unilene al 05/01/2027 (9,692,912 suturas de PT, la del tablero /tablero), «¿cómo vamos?», «¿llegamos?», «¿cuánto falta?», «¿cuánto llevamos?», «¿cuánto hay que entregar/engastar cada día?», avance de México vs pedidos regulares, cuánto hicimos ayer o esta semana, o el parte diario de la Torre de Control.
---

# Torre · meta y avance

## Cuándo usarla
- «¿Cómo vamos con la meta?», «¿llegamos al 5 de enero?», «¿cuánto falta?».
- «¿Cuánto hay que hacer por día?», «¿cuánto hicimos ayer?», «¿cuánto llevamos desde el lunes / desde el 02/11?».
- Avance de México (1.ª entrega) frente a regulares de noviembre y diciembre.

## La meta (la del tablero; la herramienta `como_vamos` trae siempre el valor vigente)
| Componente | Suturas de PT |
|---|---|
| Proyecto México, 1.ª entrega | 5,912,912 |
| Nacional + exportación noviembre | 1,818,000 |
| Nacional + exportación diciembre | 1,612,000 |
| Imprevistos y oportunidades | 350,000 |
| **Total al 05/01/2027** | **9,692,912** |

- Engaste: 7,342,912 (se descuentan 2,350,000 que llegan engastados de China). Las demás áreas: 9,692,912.
- Cada área termina antes que el PT (04/01): engaste 27/12, acondicionado 30/12, esterilizado 01/01, secado 02/01.
- Peso del día: lunes a viernes 1, sábado 0.25, domingo 0.20 (o el del Excel 05.Engaste día). Ritmo = promedio de los
  últimos 5 días lunes a viernes cerrados. Si otra herramienta da otra meta o calendario, manda `como_vamos`.

## Herramientas (servidor MCP `torre-unilene`), en este orden
0. `como_vamos` (asistente del tablero) — veredicto, proyección por área, capacidad y acciones: mismos números del tablero.
1. `estado_meta` — vamos/falta total, México y regulares; requerido por día hábil; ritmo 5 días; ayer; semáforo.
2. `parte_diario` — el parte que ve todos los días la Gerencia; con `desde`/`hasta` (AAAA-MM-DD) el detalle por día.
3. `recomendaciones` — solo si piden «¿qué hacemos?».
4. Si la pregunta es de un área concreta: `debimos_hicimos(area=...)`.

## Cómo interpretar
- **Requerido por día hábil** = lo que falta ÷ días hábiles que quedan. Compáralo con **ritmo_engaste_5d**: la diferencia es lo que hay que subir por día.
- **Falta engastar** = México pendiente + regulares de noviembre pendientes (foto del PCP) + diciembre completo.
- El último día **CERRADO** es «ayer». El día de hoy está **EN CURSO**: Satélite cierra el día a las 06:59 del día siguiente.
- Semáforo: VERDE ≥ 100 % del requerido; AMARILLO 85–99 %; ROJO < 85 %.

## Reglas
- Toda cifra sale de una herramienta. Nunca estimes, redondees a ojo ni inventes un número. Si falta, dilo y di quién lo da.
- Cita la fecha del dato (`fecha_datos`, `ultimo_dia_cerrado`) y la fuente (`fuente_datos`).
- Si el dato de ayer es muy bajo frente a días previos, advierte que puede ser **digitación pendiente** en Satélite, no producción real.
- Nunca menciones nombres de personas.

## Formato de respuesta (para un líder)
**Conclusión (1 frase):** llegamos / no llegamos y por cuánto.
**3 acciones cuantificadas** (und/día, máquinas, personas, días).
Pie: «Dato al dd/mm, fuente …».

## Ejemplo (ilustrativo; las cifras reales salen siempre de `estado_meta`)
P: «¿Cómo vamos con la meta?»
R: «Al 06/11 llevamos 401,137 engastadas (4.4 %) y faltan 7,558,127: hay que engastar 236,191 por día hábil y el ritmo es 80,227 → no llegamos al ritmo actual. 1) Subir el engaste en ~156,000/día … 2) … 3) … (Dato al 06/11, Gold local)».
