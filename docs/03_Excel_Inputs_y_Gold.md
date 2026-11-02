# 03 · Excel de inputs y modelo Gold (diccionario)

## Excel de inputs: `data/input/inputs_scm.xlsx`

Es el **único archivo que se actualiza a mano**. Cada hoja es una tabla de Excel. **No cambiar nombres de hojas ni de columnas.**

| Hoja | Contenido | Actualiza | Frecuencia |
|---|---|---|---|
| `cfg_parametros` | fecha de inicio, hito, máquinas, asistencia, eficiencia base, fecha de ingreso de nuevos, recargos, % HE | Jefe de proyecto | Al cambiar |
| `cfg_turnos` | T1 07–17, HE 17–20, T2 19–05, horas efectivas | Producción | Al cambiar |
| `cfg_escenarios` | días (L-V/L-S/L-D), feriados 0/1, HE 0/1, eficiencia, asistencia, contratar 0/1, activo | Comité | Por comité |
| `cal_feriados` | Feriados de Perú 2026–2028 | RRHH | Anual |
| `meta_entregas` | Metas con fecha límite: 1.ª entrega, mensual 2027 y 2028, normales nov/dic | Comercial / Planeamiento | Al cambiar |
| `mix_licitacion` | Unidades por entrega × familia × calibre | Comercial | Al cambiar |
| `tasa_engaste` | Segundos por unidad por familia × calibre, eficiencia histórica y fuente | Ingeniería | Mensual |
| `tasa_procesos` | Tasas de acondicionado, ETO y encajado (**faltan**) | Ingeniería | Mensual |
| `personal` | Código, nombre, proceso, turno, tipo (ACTUAL/NUEVO), fecha de ingreso, HE, eficiencia histórica | RRHH | Diaria |
| `curva_aprendizaje` | % de eficiencia por semana para los nuevos | Producción | Al cambiar |
| `maquinas` | 45 máquinas PREE-xx y su estado | Mantenimiento | Diaria |
| `produccion_real` | **Mismas columnas que el BD del Power BI** (Fecha … CantidadEsperada) | Automático o pegado | Diaria |
| `asistencia_real` | fecha, cod_persona, turno, proceso, estado | Automático (DS_AsistenciaOperaciones) | Diaria |

Para agregar un escenario: copia una fila de `cfg_escenarios`, cambia el `escenario_id`, deja `activo = 1` y vuelve a correr `python -m scm.run`.

## Excel Gold: `data/gold/gold_scm.xlsx`

Lo genera el motor. Es lo que lee el dashboard. **No se edita a mano.**

| Hoja | Grano | Columnas clave |
|---|---|---|
| `meta` | clave-valor | meta_hito1, fecha_hito1, generado, escenario_recomendado |
| `agg_escenarios` | escenario | nuevos_a_contratar, producido_al_hito1, cumple, fecha_fin_8_8M, costo_hora_por_millon, asignados_necesarios_2027/2028, recomendado, supone_mejora |
| `recomendaciones` | mensaje | tipo (ALERTA/RECOMENDACION/META/ESCENARIO/DATO/RIESGO), título, detalle |
| `fact_sim_escenario_dia` | escenario × día | laborable, presentes_t1/t2, horas_efectivas, unidades, horas_pagadas, acumulado |
| `fact_sim_persona_dia` | escenario × día × persona | turno, tipo, horas_efectivas, eficiencia, unidades |
| `dim_persona` | persona | plantilla de engaste del escenario recomendado (actuales + nuevos) y personal de otros procesos |
| `fact_demanda` | meta | horas estándar requeridas por fecha límite |
| `fact_real_persona_dia` | día × persona × actividad | unidades, merma, esperada, horas, eficiencia (desde produccion_real) |
| `fact_real_dia` | día | unidades, merma, eficiencia |
| `dim_tasa_engaste` | familia × calibre | copia de las tasas usadas |

## Rutina diaria (Sprint 0)

1. 07:30 · RRHH actualiza `personal` (altas de nuevos con `fecha_ingreso`).
2. 07:30 · Exportar el BD del Power BI (día anterior) y pegarlo en `produccion_real`.
3. `cd src && python -m scm.run` (unos 2 minutos).
4. Abrir `dashboard/index.html` y cargar `data/gold/gold_scm.xlsx`.
5. Revisar "Avance real vs. plan" y las recomendaciones; acordar acciones en la reunión diaria.
