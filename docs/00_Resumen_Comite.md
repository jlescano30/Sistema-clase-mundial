# Sistema de Producción Clase Mundial — Resumen para Comité

**Proyecto México · Licitación 28 M de suturas · 1.ª entrega 5 de enero de 2027**
Corte: 2026-11-02. Fuentes: `cuadro_margenes_mexico ok.xlsx`, asistencia del 02/11 y 899 registros reales de engaste (1-7 oct 2026).

## 1. La decisión que pedimos

> **Aprobar el plan de lunes a domingo, con feriados y horas extra (escenario E6), y contratar 57 engastadores que empiecen el 10 de noviembre.**
> La planta opera los 7 días y cada operario descansa un día rotativo a la semana.
> Con eso se fabrican **8.82 M de suturas al 5 de enero**, contra una meta de 8.8 M (5.5 M de licitación más 3.3 M de clientes regulares).

## 2. Por qué

| Escenario | Contratar | Producido al 5/1 | ¿Llega? | Horas pagadas por millón |
|---|---|---|---|---|
| E0 Actual (L-S, 45 engastadores) | 0 | 4.08 M (46%) | ❌ Terminaría el 15/03/2027 | 4,049 |
| E1 L-V, 2 turnos | aunque sean 200 | 6.40 M | ❌ Faltan máquinas | — |
| E2 L-S, 2 turnos | aunque sean 200 | 7.79 M | ❌ Faltan máquinas | — |
| E3 L-S, 2 turnos + HE | aunque sean 200 | 8.08 M | ❌ Faltan máquinas | — |
| E4 L-D, 2 turnos | +76 | 8.85 M | ✅ | 5,034 |
| E5 L-D + feriados | +65 | 8.82 M | ✅ | 5,209 |
| **E6 L-D + feriados + HE (recomendado)** | **+57** | **8.82 M** | ✅ | 5,155 |
| E7 = E6 con 75% de eficiencia y 90% de asistencia (meta) | +28 | 8.89 M | ✅ | 4,119 |

1. **Con 45 máquinas no alcanza trabajar de lunes a sábado.** Aunque se contrate sin límite, las máquinas por turno topan la producción. Solo operando los 7 días hay suficientes horas-máquina.
2. **E6 cuesta 2.4% más por millón que E4, pero exige 19 contrataciones menos** (57 contra 76). Reclutar y entrenar menos gente en una semana es el riesgo principal.
3. **La asistencia y la eficiencia son la palanca más barata.** Pasar de 64% a 75% de eficiencia y de 80% a 90% de asistencia reduce la contratación de 57 a 28 personas.
4. **Después de la 1.ª entrega**, sostener 2027 requiere ~48 asignados en engaste y 2028 ~58. Parte del personal nuevo puede rotar a acondicionado desde enero.

## 3. Supuestos que el comité debe validar

| Supuesto | Valor usado | Responsable |
|---|---|---|
| Asistencia esperada en engaste | 80% (hoy 62%: 28 de 45 el 02/11) | RRHH |
| Eficiencia de engaste | 64% (real, Σcantidad / Σesperada, 1-7 oct) | Producción |
| Velocidad por familia y calibre | Registros reales. 2 calibres supuestos: AP 6-0 y PP 7-0 | Ingeniería |
| Turnos | T1 07–17 h (9 h efectivas), HE 17–20 h (30% del T1), T2 19–05 h (9 h; confirmar refrigerio) | Producción / RRHH |
| Descanso semanal | En L-D cada persona descansa 1 día rotativo (planta opera 7 días); configurable | RRHH |
| Curva de aprendizaje de los nuevos | Semanas 1 a 6: 35%, 50%, 65%, 80%, 90%, 100% | Producción |
| Recargos | HE +28% promedio, domingo +100%, feriado +100% | RRHH |
| Producción normal 2027-2028 | 1.65 M/mes | Planeamiento |

**Ojo:** la HE del T1 (17–20 h) se cruza una hora con el T2 (desde 19 h). Si el T2 ocupa las 45 máquinas, esa hora de HE no tiene máquina.

## 4. Cómo se hará el seguimiento

- **Hoy (sprint 0):** un Excel de inputs (`inputs_scm.xlsx`) más el dashboard *Sistema de Producción Clase Mundial*: escenarios, contratación, avance por persona y real contra plan.
- **Sprint 1–2:** la producción real se carga sola desde el Lakehouse (DS_Engaste / DS_Acondicionado, los mismos datos del Power BI "App Proceso Operaciones"), junto con la asistencia de DS_AsistenciaOperaciones.
- **Sprint 3–4:** agente IA en Teams con informe diario: "¿cumplimos ayer?, ¿por qué?, ¿qué hago mañana?".

## 5. Lo que pedimos además de la contratación

1. Ingeniería: velocidades de AP 6-0 y PP 7-0, y tasas de acondicionado (enrollado, sellado, ETO, encajado). Sin ellas no se sabe si el **siguiente** cuello de botella es acondicionado.
2. RRHH: plan de asistencia (meta 90%) y confirmación de recargos y refrigerio del T2.
3. TI: permiso de lectura al Excel de SharePoint por Graph y un esquema escribible `gold_stg` en 60.28.
