# 08 · Torre de control diaria y asistente IA

## Qué responde

| Pregunta de Gerencia | Dónde se ve | Tabla Gold |
|---|---|---|
| ¿Cumplimos la meta o no? | Semáforo y titular | `dim_estado_general` |
| ¿Cuánto produjimos la semana pasada, ayer, hoy y en el mes? | KPIs y tabla de periodos | `agg_periodos` |
| ¿Cuántas personas hay en cada etapa? ¿Cuántas faltan? | Ciclo de vida y personas por etapa | `fact_ciclo_dia`, `agg_personal_proceso` |
| ¿Qué hacemos para cumplir? (HE, noche, domingos, máquinas, contratar) | Recomendaciones y planes operativos | `fact_recomendaciones`, `fact_planes_operativos` |
| Cualquier otra pregunta | Asistente IA | todas las anteriores (por herramientas) |

## Flujo

```
Hub de Datos (CSV)  ─┐
UNIFICADO PCP.xlsm  ─┼─ scm.ingest ─ inputs_scm.xlsx ─ scm.run ─┬─ monitor (personas, productividad, matriz)
Control diario.xlsx ─┘                                         ├─ ciclo   (etapa x día: meta, plan PCP, real, personas)
                                                               └─ asesor  (semáforo, planes, recomendaciones, FAQ)
                                                                     │
                                         gold_scm.xlsx / gold_scm.* ─┴─ /api/torre ─ torre.html
                                                                        /api/asistente ─ scm.agente ─ Claude (herramientas)
```

## Reglas del asesor (`scm/asesor.py`)

| Concepto | Cálculo |
|---|---|
| Requerido por día | (meta total al 05/01 − PT real acumulado desde el 03/11) ÷ días laborables restantes del plan (L-D) |
| Ritmo real | Promedio de PT de los últimos 10 días trabajados (L-S) × 6/7 para pasarlo a día calendario |
| Semáforo | VERDE si ritmo ≥ requerido · AMARILLO si ≥ 85% · ROJO si es menor |
| Capacidad de la planta | La menor capacidad entre los procesos (asignados × und/persona real): el cuello de botella |
| Horas extra | 3 h (17-20) sobre la fracción T1 del cuello de botella; factor 1 + %T1 × 3/9 |
| Planes operativos | Capacidad del cuello × días (L-V 5, L-S 6, L-D 7) × HE; con o sin contratar los faltantes. Se elige el más barato que cumple |
| Máquinas | Comprar solo si los engastadores requeridos superan 45 máquinas × 2 turnos; si no, completar el T2 |
| Plan PCP de hoy | Horas estándar de engaste programadas vs presentes × 9.1 h |
| Paros | Días hábiles con engaste menor al 30% de la mediana de 3 semanas |

Las cifras son deterministas. El mismo módulo genera `faq_asistente`: son las respuestas que da el chat cuando no hay IA.

## Asistente IA (`scm/agente.py`)

- **Modelo:** `claude-opus-5-5` con `output_config.effort = "low"` (chat), configurable en `SCM_MODELO_IA`. Tiene activado el fallback del servidor (`fallbacks: "default"`) ante rechazos de los clasificadores.
- **Bucle:** manual de *tool use*, con un máximo de 8 vueltas.
- **Herramientas (solo lectura del Gold):** `estado_general`, `produccion_periodo`, `ciclo_por_dia`, `personas_por_proceso`, `planes_operativos`, `recomendaciones`, `pedidos`, `datos_faltantes`.
- **System prompt:** primero la conclusión, luego 2 a 4 acciones cuantificadas, cifras solo de herramientas, advertir los datos preliminares.
- **Sin clave, o si la API falla o rechaza:** responde `responder_sin_llm` con la pregunta frecuente más parecida.
- **Pruebas:** `tests/test_torre.py` prueba el bucle con un cliente falso (sin red ni costo).

**Gobierno de datos.** A la API de Anthropic solo van cifras agregadas y nombres de clientes y pedidos; no van nombres de personas. Confirmar con Seguridad de la Información antes de activarlo en producción.

## Endpoints

| Método | Ruta | Uso |
|---|---|---|
| GET | `/torre` | Página de la torre (logo Unilene, web y celular, claro y oscuro) |
| GET | `/api/torre` | Datos de la torre |
| POST | `/api/asistente` | `{"pregunta": "...", "historial": [...]}` → `{"respuesta", "modo": "ia"\|"reglas", "herramientas"}` |

## Operación

1. **Diario:** el job de `docker-compose` ejecuta `ingest`, `run` y `reporte_torre`. El Hub de Datos se refresca de madrugada, así que conviene reingestar a las 09:00 (asistencia del T1 marcada) y a las 12:00 (engaste del día anterior ya digitado).
2. **Link para todos:** publicar `http://172.168.20.34:8080/torre` con Entra ID Application Proxy (doc 05) y agregarlo como pestaña "Sitio web" en Teams › Torre de control.
3. **Gerente:** abre el link, lee el titular y pregunta en el chat ("¿vamos a cumplir esta semana?", "¿qué hacemos?").
