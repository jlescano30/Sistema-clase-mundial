# Tiempos PCP · medidas DAX relevantes

Extraídas del .pbix (08/11/2026). Tabla `SeguimietoProduccion` = mismo SQL que en Capacidad PCP (≈600 líneas; ejecuta
`prod_unilene2..usp_Satelite_ReporteMateriaPrimaFaltante2` a una #temp). Grano: una fila por OF loteada o por línea de
pedido aprobada con saldo sin programar. `Producto` filtra suturas (DPRO_ORDE_AGRUPADOR = '01. SUTURAS', ItemTipo PT).

## Columnas calculadas (días)

Si la fecha final falta se usa **ayer** (`TODAY() - 1`); si la final es anterior a la inicial, 0.

| Columna | Fórmula |
|---|---|
| TMG Pedido Activacion | `DATEDIFF(FechaPedido, COALESCE(FechaActivacion, TODAY()-1), DAY)` |
| TMG Activacion Loteo | en blanco si no hay FechaActivacion; si no `DATEDIFF(FechaActivacion, COALESCE(FechaLoteo, TODAY()-1), DAY)` |
| TMG Loteo Entrega | en blanco si no hay FechaLoteo; si no `DATEDIFF(FechaLoteo, COALESCE(FechaEntregaAlmacen, TODAY()-1), DAY)` |
| TMG Pedido Entrega | `DATEDIFF(FechaPedido, COALESCE(FechaEntregaAlmacen, TODAY()-1), DAY)` |
| Agrupadores | Pedido-Activación / Pedido-Entrega: 0–10, 11–15, 16–20, 21+ días · Activación-Loteo: 0, 1–2, 3–10, 11–20, 20+ |

Fechas del SQL: FechaPedido = EP_PEDIDO.FECHAPREPARACION · FechaActivacion = MAX(UNILENE_REPORTEADOR..TBMHistoricoMPFaltaante.FechaRegistro)
del pedido+ítem, o la fecha del pedido si nunca faltó MP · FechaLoteo = EP_PROGRAMACIONLOTE.FECHAPRODUCCION ·
FechaEntregaAlmacen = MAX(TBDLOControlCalidadDetalle.FechaTraslado) del lote.

## Medidas

| Medida | Fórmula | Qué es |
|---|---|---|
| Tiempo Pedido Activacion | `AVERAGEX(SUMMARIZE(SeguimietoProduccion, PEDIDONUMERO, "tiempo", MAX([TMG Pedido Activacion])), [tiempo])` | Promedio por **pedido** del máximo de días pedido → activación. |
| Tiempo Activacion Loteo | ídem con `TMG Activacion Loteo`, solo filas con FechaActivacion, fecha por `FechaAct` (USERELATIONSHIP) | |
| Tiempo Loteo Entrega | ídem con `TMG Loteo Entrega`, solo filas con FechaLoteo, fecha por `FechaLot` | |
| Tiempo Pedido Entrega | ídem con `TMG Pedido Entrega` | |
| Lotes | `COUNTROWS(SeguimietoProduccion)` | |
| % … (TV) | `DIVIDE([Lotes], CALCULATE(COUNTROWS(...), REMOVEFILTERS(Agrupador…)))` | Participación de cada tramo de días. |
| PendienteActivacion | Σ CANTIDAD con FechaPedido ≤ corte y sin activar al corte | |
| Tiempo Máximo Loteo | `3` | Umbral (días) del informe. |

Equivalente en vivo: `sql/ops/12_tiempos_activacion.sql` + `ops.resumen_tiempos()` (mismas reglas de días y promedio por pedido).
