---
name: materia-prima-backlog
description: Úsala para preguntas del backlog del PCP y materia prima en Unilene: órdenes en stand by, sin materia prima (sin MP), en control de calidad, por lotear, en proceso de fabricación; qué va y qué no va al programa de producción; backlog por etapa (engaste, acondicionado, encajado) y por canal (exportación, licitaciones, stock).
---

# Materia prima y backlog del PCP

## Cuándo usarla
- «¿Qué está en stand by?», «¿qué no tiene materia prima?», «¿qué va y qué no va esta semana?», «¿cuánto backlog hay en engaste?».

## Herramienta: `backlog_pcp`
Devuelve:
- `foto_pcp` — foto del UNIFICADO PCP (hoja REPORTE DE BACKLOG): backlog por etapa y canal con stand by; pedidos por estado (Sin MP, Control de calidad, Por lotear, En proceso de fabricación); meta PCP de noviembre. Trae su **fecha**.
- `ordenes_por_condicion` — órdenes del plan PCP por condición (EN PROD, STAND BY, SIN MP) y cantidad.
- `ordenes_detenidas_top` — las 15 OF detenidas de mayor cantidad (por código de sutura).
- `que_va_y_que_no` — regla de cada estado.

## Qué va y qué no va
| Estado | ¿Va? | Quién lo destraba |
|---|---|---|
| EN PROD / en proceso | Sí, se programa y cuenta para la meta | Producción |
| STAND BY | No, hasta que se libere | Comercial / PCP |
| SIN MP | No, falta materia prima | Compras / Logística (fecha de llegada) |
| Control de calidad | Cuando Calidad libere | Calidad |
| Por lotear | Cuando PCP asigne lote | PCP |

## Cómo interpretar
- Capacidad sin backlog liberado = máquinas paradas: si sube el «Sin MP», la meta está en riesgo aunque haya gente.
- México va primero si su avance está atrasado (ver `estado_meta.mexico`).
- La foto del PCP es del día que dice `fecha`; si tiene más de 2 días, pedir actualización a PCP.

## Reglas
- Cifras solo de la herramienta; no inventar fechas de llegada de MP.
- Nunca nombres de personas.

## Formato de respuesta
**Conclusión** (cuánto está detenido y por qué) + **3 acciones cuantificadas** (liberar X de stand by, MP para Y, lotear Z) + fecha de la foto.
