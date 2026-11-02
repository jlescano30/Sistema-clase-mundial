# 01 · Análisis de capacidad y escenarios

## 1. Demanda

| Hito / período | Licitación | Clientes regulares | Total | Fuente |
|---|---|---|---|---|
| 1.ª entrega, al 5/1/2027 | 5,500,027 | 1.6 M (nov) + 1.7 M (dic) | **8.8 M** | Diseño vista general O24, B63, B64 |
| 2027 (ene 15 días + feb–dic) | 8,871,861 (771,466/mes; ene 385,733) | 1.65 M/mes (supuesto) | ~28.7 M | Fila 37 |
| 2028 | 14,371,888 (1,197,657/mes) | 1.65 M/mes (supuesto) | ~34.2 M | Fila 50 |
| **Total adjudicado (promedio)** | **28,743,776** | | | Cuadro S5 |

Mix de la 1.ª entrega: nylon 46%, ácido poliglicólico 29%, poliglecaprone 12%, polipropileno 12%, poliéster 1%. Para 2027 y 2028 el pendiente de cada familia se reparte por calibre con el % del total adjudicado.

## 2. Capacidad de engaste (cuello de botella)

### 2.1 Productividad real, no la regla de 2,500

El Excel estimaba `personas × 2,500` por turno. Los registros reales (899 tramos, 43 engastadores, 44 máquinas, 1-7 oct) muestran:

| Métrica | Valor |
|---|---|
| Unidades por persona-día (mediana) | **1,917** |
| Horas registradas por persona-día | 7.2 |
| Eficiencia ponderada (Σcantidad / Σesperada) | **63.6%** |
| Merma ponderada | 1.5% |
| Velocidad estándar media | 397 und/h |

**La velocidad depende de familia y calibre.** Nylon y ácido poliglicólico de 2-0 a 4-0 van a 420–480 und/h estándar. Poliéster va a 140 und/h, y polipropileno fino o microcirugía (6-0, 7-0, 10-0) a 100–105 und/h. Por eso el modelo usa horas-hombre estándar por unidad **ponderadas por el mix** (`dim_tasa_engaste`), no una tasa única.

### 2.2 Fórmula del modelo (por persona y día)

```
unidades = horas_turno × asistencia × eficiencia × factor_persona ÷ horas_std_por_unidad(mix)
factor_persona = eficiencia_histórica / media   (actuales, acotado entre 0.6 y 1.4)
               = curva_aprendizaje[semana]      (nuevos)
tope: presentes por turno ≤ 45 máquinas (el exceso no produce)
```

### 2.3 Turnos configurados

| Turno | Horario | Horas efectivas | Nota |
|---|---|---|---|
| T1 | 07:00–17:00 | 9 | 1 h de almuerzo |
| HE | 17:00–20:00 | 3 | 30% del T1 (los de mayor eficiencia). Se cruza 1 h con el T2 |
| T2 | 19:00–05:00 | 9 | Confirmar refrigerio (10 h brutas) |

Días: L-V, L-S o L-D, con o sin feriados (calendario oficial de Perú en `cal_feriados`). Todo se configura en `cfg_escenarios`.
En L-D la planta opera los 7 días pero **cada persona descansa 1 día rotativo** (`descanso_rotativo = 1`). Así el domingo es un día normal, sin recargo. Con `descanso_rotativo = 0` todos trabajan 7 días y se paga el recargo por domingo.

## 3. Resultados

Ver la tabla en [00_Resumen_Comite.md](00_Resumen_Comite.md). Lectura:

- **E0, actual (45 personas, L-S): 4.08 M al 5/1 (46%).** La entrega se completaría el 15/03/2027.
- **L-V y L-S no llegan ni con 200 contrataciones:** el límite es de máquinas. Con 45 máquinas × 2 turnos solo alcanzan las horas si se trabaja todos los días.
- **E6, recomendado: +57 engastadores** (total 102, unos 51 por turno). Con 80% de asistencia y un día de descanso rotativo quedan ~35 presentes por turno, debajo del tope de 45, así que queda margen para ausentismo.
- **E4 (L-D sin feriados ni HE)** también llega, pero exige +76 personas. Es 2.4% más barato por millón, aunque contratar 19 personas más eleva el riesgo de reclutamiento.
- **Sostener 2027:** se necesitan ~48 asignados en engaste; en 2028, ~58. Pasado el pico de la 1.ª entrega, parte del personal nuevo puede rotar a acondicionado.
- **Sensibilidad:** cada semana de retraso en la contratación reduce la producción al 5/1. Si los nuevos entran después del 10/11, hay que volver a correr el modelo con la nueva `fecha_ingreso_nuevos`.

## 4. Simulación por persona

`fact_sim_persona_dia` trae, para el escenario recomendado y el E6, una fila por persona y día con horas, eficiencia y unidades esperadas. Es la línea base contra la que se compara el real de cada operario (`fact_real_persona_dia`).

## 5. Insights automáticos (reglas, no LLM)

| Regla | Mensaje |
|---|---|
| presentes < plan en un proceso | "En engaste faltaron N personas → capacidad perdida X und" |
| uso de máquinas < 70% | "N puestos-máquina libres: el cuello de botella son las personas" |
| eficiencia persona < 50% durante 3 días | "Operario X bajo estándar: reentrenar o reasignar" |
| merma del proceso > 2% | "Merma alta en sellado: revisar causa" |
| acumulado real < curva del escenario | "Fin proyectado DD/MM: N días de atraso" |
| escenario elegido ya no llega | "Cambiar a escenario Y o contratar N más" |

## 6. Limitaciones

1. Solo engaste tiene velocidades. Acondicionado, esterilización ETO y encajado quedan pendientes (`tasa_procesos`).
2. La eficiencia individual se cruza por nombre con los registros de octubre (39 de 45). En el Lakehouse se cruzará por `CodPersona`.
3. La asistencia se modela como valor esperado (80%), no por día de la semana. Mejora prevista: estimarla con el histórico de DS_AsistenciaOperaciones.
4. No modela cambios de calibre (setup) ni materiales. Sprint 3: optimizador de lotes con OR-Tools.
