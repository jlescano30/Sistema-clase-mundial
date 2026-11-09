# LC_Engaste · medidas DAX relevantes

Extraídas del .pbix (05/11/2026) con pbixray. Las tarjetas HTML (`HTML Tarjeta …`) solo envuelven estas medidas con
Hoy / Ayer / Mes (`Calendario[Date] = TODAY()`, `TODAY() - 1`, `DATESMTD`); no tienen lógica propia aparte del semáforo
de la tarjeta de engastes (< 55 % rojo, < 75 % ámbar, ≥ 75 % verde contra la meta).

**Día del informe:** `Engaste[fecha]` = `TBMEngasteDigitador.FechaEngaste` = día **calendario** de `FechaInicio` (00:00–23:59).
No es el día de Satélite (07:00–06:59). Ver docs/16.

| Medida | Fórmula | Qué es |
|---|---|---|
| Engastes | `SUM(Engaste[Cantidad])` | Unidades engastadas (Estado ≠ 'E', solo OF con ítem PS% y componente ISTAG). |
| Eficiencia | `DIVIDE([Engastes], SUM(Engaste[TiempoMin]))` | TiempoMin = minutos × Und_h_Teórica / 60 = cantidad esperada (AlambresBonoCP por alambre y simple/doble aguja). Σ/Σ. |
| Merma | `DIVIDE(SUM(MermaEngaste[MERMA]), SUM(MERMA) + SUM(CANTIDAD))` | Avances de probado (TBDEngasteAvances, Estado 'I'). |
| Productividad | `DIVIDE([Engastes], SUMX(SUMMARIZE(Engaste, fecha, "operarios", DISTINCTCOUNT(CodEngastador)), [operarios]) * 9.1)` | Und por operario·hora (9,1 h efectivas por persona·día). |
| Maquinas Engaste | `CALCULATE(DISTINCTCOUNT(Engaste[CodMaquinaEngaste]), CodMaquinaEngaste <> BLANK())` | Máquinas con registro (código normalizado PREE-nn). |
| Uso de Maquinas Engaste | `Σ_día(minutos con máquina / 60) / Σ_día([Maquinas Engaste] × 9.1)` | Horas usadas / horas disponibles de las máquinas que trabajaron. |
| Disponibilidad de Maquinas Engaste | `Σ_día [Maquinas Engaste] / Σ_día 36` | Máquinas usadas / 36 (constante fija del informe; la Torre modela 45 máquinas: CONFIRMAR cuál vale). |
| Eficiencia Integral de Máquina (OEE) | `[Eficiencia] * [Uso de Maquinas Engaste] * (1 - [Merma])` | OEE = rendimiento × uso × calidad. |
| Asistencia Engaste | `SUM(Asistencia[Asistio])` | Personas del centro de proceso 4 (SUTURAS - ENGASTE) con marcación ese día. En la tarjeta «Mes» es el **promedio diario** (`AVERAGEX`). |
| Inasistencia | `DIVIDE(SUM(Falto), SUM(Total) - SUM(Permisos) - SUM(Vacaciones))` | Falto = no marcó y no está justificado del todo. |
| Meta Engaste | `SUM(MetaEngaste[Cantidad])` | Σ Cantidad Programada de las OF cuya fecha ENGASTE (hoja PCP del UNIFICADO PCP.xlsm) es ese día. **Bug:** la fecha se arma `yyyy & "0" & M & dd` → 9 dígitos de octubre a diciembre: meta vacía (ver scm/pbix.py). |
| Avance meta | `DIVIDE([Engastes], [Meta Engaste])` | Cumplimiento. |
| MTD Engaste / MTD Meta Engaste | `TOTALMTD(...)` | Acumulado del mes. |
| Bono | `SUM(BonoEngaste[Bono])` | Bono por registro: si eficiencia ≥ 65/70/75/80 % → `Cuota_E{n} × (60 × Cantidad / minutos − Und_h_Base_55)` (AlambresBonoCP). Nota: los IIF están anidados de menor a mayor, así que siempre aplica la cuota del 65 %. |
| Lead Time Engaste por OF | `AVERAGEX(SUMMARIZE(Engaste, OF, "tiempo", DATEDIFF(MIN(FechaInicio), MAX(FechaFin), HOUR)), [tiempo])` | Horas desde el primer al último registro de la OF. |
| Engaste/Eficiencia/Merma/Bono Hoy · Ayer · Mensual | `CALCULATE([x], Calendario[Date] = TODAY())` / `TODAY()-1` / `DATESMTD` | Columnas de la página Engastador. |

Equivalente en vivo: `sql/ops/01..05` + `scm/ops.py` (día de Satélite). `eficiencia_pbi` en ops = Σcantidad / Σesperada como aquí.
