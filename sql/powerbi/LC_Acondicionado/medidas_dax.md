# LC_Acondicionado · medidas DAX relevantes

Extraídas del .pbix (05/11/2026). Tabla de hechos `Acondicionado` = record de producción de Satélite
(TBMRecordProdCabecera/TBDRecordProdDetalle), actividades Enrollado (ENR), Ensobrado (ENS), Ensobrado AluPol (ALU),
Etiquetado AluPol (ETI). Día = `rc.Fecha` (día digitado, sin hora). Ojo: el informe trae copiadas varias visuales de
LC_Engaste (aparecen como «Engastes», «Eficiencia Engaste»; en este modelo apuntan a acondicionado o quedan rotas).

| Medida | Fórmula | Qué es |
|---|---|---|
| Acondicionado | `SUM(Acondicionado[Cantidad])` | Unidades (registros Estado ≠ 'E' y cantidad > 0). |
| Eficiencia | `DIVIDE([Acondicionado], SUM(Acondicionado[CantidadEsperada]))` | CantidadEsperada = segundos netos / segundos estándar por unidad (tiemposAcond_Det por codsut). Segundos netos = HoraFin − HoraInicio − cruce con break − cruce con almuerzo (TBDConfiguracion 78) − interrupción (`Tiempo` min). El numerador incluye unidades sin estándar. |
| Merma | `DIVIDE(SUM(Merma), SUM(Merma) + SUM(Cantidad))` | Merma de la actividad. |
| Productividad | `DIVIDE([Acondicionado], SUMX(SUMMARIZE(Acondicionado, fecha, "operarios", DISTINCTCOUNT(CodPersona)), [operarios]) * 9.1)` | Und por operario·hora. |
| Lead Time por Orden Fabricacion | `AVERAGEX(SUMMARIZE(OF, "tiempo", DATEDIFF(MIN(HoraInicioProceso), MAX(HoraFinProceso), HOUR)))` | Horas por OF (HoraInicio es solo hora: el cálculo cruza mal la medianoche). |
| Asistencia Engaste (sic) | `SUM(Asistencia[Asistio])` | Asistencia del centro de proceso 21 (SUTURAS - ENROLLADO), misma consulta que LC_Engaste. |
| Inasistencia | `DIVIDE(SUM(Falto), SUM(Total) - SUM(Permisos) - SUM(Vacaciones))` | |
| Meta Acondicionado | `SUM(MetaAcondicionado[Cantidad])` | Σ Cantidad Programada de las OF con fecha «ACOND,» ese día (UNIFICADO PCP.xlsm). Mismo bug de fecha de 9 dígitos que MetaEngaste. |
| Avance meta / MTD Acondicionado / MTD Meta | `DIVIDE`, `TOTALMTD` | |
| Acondicionado/Eficiencia/Merma Hoy · Ayer · Mensual | `CALCULATE([x], Calendario[Date] = TODAY())` … | Eficiencia Mensual usa `Calendario[MesActual] = TRUE()` en vez de DATESMTD. |

Verificado en vivo (08/11/2026) contra la consulta del .pbix: Enrollado 02/11 36 308 · 03/11 38 391 · 04/11 35 290 ·
05/11 36 721 con la misma cantidad esperada (66 110 / 68 039 / 55 060 / 55 600) → `sql/ops/07_acondicionado_dia.sql` cuadra.
El record de producción va con retraso de digitación (al 08/11 el último día cargado era el 05/11).
