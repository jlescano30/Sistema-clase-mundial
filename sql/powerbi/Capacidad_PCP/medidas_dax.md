# Capacidad PCP · medidas DAX relevantes

Extraídas del .pbix (03/11/2026). Página «Producción»: tarjetas + tabla por fecha (Engaste / Operarios en Engaste /
Engaste real operario día / Enrollado / Operarios en Enrollado) + tabla de capacidad. Todas las «… hoy» toman
`MAX(Calendario[Date])` del contexto (la última fecha del filtro, normalmente HOY).

## Tarjetas

| Tarjeta en pantalla | Medida | Fórmula | Origen |
|---|---|---|---|
| Operarios en planilla (dd mmm) | `Operarios Planta hoy` | `CALCULATE(SUM(Asistencia[Asistio]) + DIVIDE(SUM(OperariosPCPSuturas[Horas Trabajadas]), 8), Calendario[Date] = MAX(Calendario[Date]))` | Asistencia de los 6 centros de proceso (4 Engaste, 21 Enrollado, 7 Encajado, 6 Secado, 10 Soporte, 8 Adm) + services (horas/8) del Excel «Información operarios PCP Suturas.xlsx». |
| Pendiente de producción | `Pendiente Producción` (→ `Pendiente Producción hoy`) | `SUM(PendientesProduccion[PendienteAlCierreDelDia])` | SQL PendientesProduccion: pedido acumulado 2026 − entregado a almacén acumulado. |
| Cantidad producida | `Cantidad Producida` | `SUM(EntregaCC[Cantidad])` | Kardex NI/PRI → CONTRCALID (ingreso a control de calidad). |
| Cantidad pedidos | `Cantidad Pedidos Ingresados` | `SUM(Pedidos[Cantidad])` | Pedidos aprobados por fecha de preparación. |
| Entregada almacén | `Cantidad Entregada Almacén` | `SUM(EntregaAlmacen[Cantidad])` | Kardex NI/CCI → ALMPRT, ALMLICIT, ALMSD, ALMDRO, ALMMAT, ALMPRO. |
| Días para finalizar | `Dias para finalizar hoy` | `INT([Pendiente Producción] / [Produccion Estimada])` (vacío sáb/dom) | |

## Tabla por fecha (engaste / enrollado)

| Columna | Medida | Fórmula |
|---|---|---|
| Engaste | `Engaste` | `SUM(Engaste[CantidadProbada])` — TBMEngasteDigitador por **FechaEngaste** (día calendario), Estado ≠ 'E', sin cruzar OF (desde 01/05/2026; antes, TBDEngasteAvances). |
| Operarios en Engaste | `Operarios en Engaste` | `CALCULATE([Operarios en Planta], Asistencia[IdClasificacionArea] = 1)` = asistió del centro 4 (todas sus áreas: engaste T1/T2, especialidad, probado, líder, digitación) + services/8. |
| Engaste real operario día | `Engaste Real Operario Dia` | `DIVIDE([Engaste], [Operarios en Engaste])` |
| Enrollado | `Enrollado` | `SUM(Enrollado[CANTIDAD])` — hasta 17/05/2026 Excel «INGRESO UNIFICADO AE.xlsm» (\\172.168.20.23); desde 18/05 consulta «Enrollado (2)» = TBMAcondicionadoDigitador `Cantidad − MermaSobre` por FechaProduccion. |
| Operarios en Enrollado | `Operarios en Enrollado` | `CALCULATE([Operarios en Planta], Asistencia[IdClasificacionArea] = 2)` (centro 21). |

## Capacidad

| Medida | Fórmula |
|---|---|
| Operarios en Planta | `SUM(Asistencia[Asistio]) + DIVIDE(SUM(OperariosPCPSuturas[Horas Trabajadas]), 8)` |
| Operarios Planilla | `SUM(Asistencia[Asistio])` |
| Operarios Planilla hoy | `SUM(Asistencia[Total])` al último día (programados) |
| Operarios falta hoy | `SUM(Injustificados) + SUM(Operarios Services) − Horas Trabajadas/8` al último día |
| Operarios Inactivos hoy | `SUM(Vacaciones) + SUM(Permisos)` al último día |
| Valor de Cantidad Días Límite | `SELECTEDVALUE('Cantidad Días Límite'[Cantidad Días Límite], 15)` (segmentador 10–25 días) |
| Producción diaria para acabar en días límite | `DIVIDE([Pendiente Producción], días límite)` |
| Produccion estimada operario dia | `SUM(OperariosPCPSuturas[Produccion estimada operario dia])` (Excel, dato manual) |
| Operarios Requeridos | `DIVIDE([Producción diaria para acabar en días límite], [Produccion estimada operario dia])` |
| Produccion Estimada | `[Operarios Planilla] * [Produccion estimada operario dia]` |
| Producción Real Operario Dia | `DIVIDE([Cantidad Entregada Almacén], [Operarios Planilla])` |
| % cump operarios | `DIVIDE([Operarios Planta hoy], [Operarios Requeridos Prom. Diario])` |
| Falta MP | Σ SeguimietoProduccion[CANTIDAD] con FechaPedido ≤ corte y (sin FechaActivacion o FechaActivacion ≥ corte) |
| Cantidad Sin MP / x Lotear / Control de Calidad | `evolutivoPCP[Pendiente Produccion]` (hoja «evol» del UNIFICADO PCP.xlsm) por proceso |

Calendario: `SmartCalendarUDF(2026-01-01, 2028-12-31, …, "PE", feriados)` → columna `DiaLaboral` usada en filtros.
