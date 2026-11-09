/* =====================================================================================
   ops · TIEMPOS PEDIDO -> ACTIVACIÓN -> LOTEO -> ENTREGA A ALMACÉN (suturas)
   Servidor 172.168.60.20 · PROD_UNILENE2 + SatelliteCore + UNILENE_REPORTEADOR · SOLO LECTURA
   Parámetros @desde, @hasta = rango de FECHA DE PEDIDO (EP_PEDIDO.FECHAPREPARACION)
   Origen Power BI: Tiempos PCP / Capacidad PCP [SeguimietoProduccion] (≈600 líneas: EXEC usp_Satelite_ReporteMateriaPrimaFaltante2
   a #temp, factibilidad de MP, agrupadores comerciales...). Aquí se deja SOLO lo que alimenta los tiempos:
     FechaPedido     = EP_PEDIDO.FECHAPREPARACION
     FechaActivacion = MAX(UNILENE_REPORTEADOR.TBMHistoricoMPFaltaante.FechaRegistro) del pedido+ítem; si no hay, = FechaPedido
                       (el pedido queda «activado» cuando deja de faltar materia prima)
     FechaLoteo      = EP_PROGRAMACIONLOTE.FECHAPRODUCCION (líneas aún sin lotear: NULL)
     FechaEntregaAlmacen = MAX(TBDLOControlCalidadDetalle.FechaTraslado) del lote (REFERENCIANUMERO)
   Días (columnas TMG del .pbix): si la fecha final falta se usa AYER (TODAY()−1), y si es anterior a la inicial = 0.
   Medida «Tiempo Pedido Activacion» = promedio por PEDIDO del máximo de días (lo calcula scm/ops.py).
   Grano: una fila por OF loteada + una por línea de pedido aprobada con saldo sin programar (como el UNION del .pbix).
   Sin datos personales: no se devuelve cliente ni vendedor.
   ===================================================================================== */
-- <parametros>
DECLARE @desde date = '2026-11-02', @hasta date = '2026-11-07';
-- </parametros>
WITH lineas AS (
    -- (a) OF ya loteadas
    SELECT pl.PEDIDONUMERO AS pedido, pl.ITEM AS item, pl.NUMEROLOTE AS orden_fabricacion, pl.REFERENCIANUMERO AS lote,
           pe.FECHAPREPARACION AS fecha_pedido, pl.FECHAPRODUCCION AS fecha_loteo,
           CAST(pl.CANTIDADPROGRAMADA AS int) AS cantidad, pe.TIPOVENTA AS tipo_venta
    FROM PROD_UNILENE2.dbo.EP_PROGRAMACIONLOTE pl WITH (NOLOCK)
    JOIN PROD_UNILENE2.dbo.EP_PEDIDO pe WITH (NOLOCK) ON pe.PEDIDONUMERO = pl.PEDIDONUMERO
    WHERE pl.COMPANIASOCIO = '01000000' AND pl.ESTADO <> 'AN'
      AND pe.FECHAPREPARACION >= @desde AND pe.FECHAPREPARACION < DATEADD(DAY, 1, @hasta)
    UNION ALL
    -- (b) líneas aprobadas con cantidad aún sin programar
    SELECT epd.PEDIDONUMERO, epd.ITEMGENERICO, NULL, NULL, ep.FECHAPREPARACION, NULL,
           CAST(epd.CANTIDADPEDIDA AS int), ep.TIPOVENTA
    FROM PROD_UNILENE2.dbo.EP_PEDIDODETALLE epd WITH (NOLOCK)
    JOIN PROD_UNILENE2.dbo.EP_PEDIDO ep WITH (NOLOCK)
      ON epd.COMPANIASOCIO = ep.COMPANIASOCIO AND epd.PEDIDONUMERO = ep.PEDIDONUMERO
    WHERE ep.COMPANIASOCIO = '01000000' AND ep.ESTADO = 'AP' AND epd.CANTIDADPEDIDA - epd.CANTIDADPROGRAMADA > 0
      AND ep.FECHAPREPARACION >= @desde AND ep.FECHAPREPARACION < DATEADD(DAY, 1, @hasta)
), base AS (
    SELECT l.*,
           ISNULL(act.fecha_activacion, l.fecha_pedido) AS fecha_activacion,
           cc.fecha_entrega_almacen
    FROM lineas l
    JOIN PROD_UNILENE2.dbo.WH_ItemMast im WITH (NOLOCK)
      ON im.Item = l.item AND im.Linea = 'P' AND im.Familia IN ('MC', 'SC', 'SD', 'SO', 'SP', 'SR', 'ST', 'SV', 'MD')
    OUTER APPLY (SELECT MAX(mf.FechaRegistro) AS fecha_activacion
                 FROM UNILENE_REPORTEADOR.dbo.TBMHistoricoMPFaltaante mf WITH (NOLOCK)
                 WHERE mf.PEDIDONUMERO = l.pedido AND mf.Item = l.item) act
    OUTER APPLY (SELECT MAX(cd.FechaTraslado) AS fecha_entrega_almacen
                 FROM SatelliteCore.dbo.TBMLOControlCalidad c WITH (NOLOCK)
                 JOIN SatelliteCore.dbo.TBDLOControlCalidadDetalle cd WITH (NOLOCK) ON cd.ControlNumero = c.ControlNumero
                 WHERE l.lote IS NOT NULL AND c.Lote = l.lote) cc
)
SELECT pedido, item, orden_fabricacion, tipo_venta, cantidad,
       CAST(fecha_pedido AS date)          AS fecha_pedido,
       CAST(fecha_activacion AS date)      AS fecha_activacion,
       CAST(fecha_loteo AS date)           AS fecha_loteo,
       CAST(fecha_entrega_almacen AS date) AS fecha_entrega_almacen,
       d.dias_pedido_activacion,
       d.dias_activacion_loteo,
       d.dias_loteo_entrega,
       d.dias_pedido_entrega
FROM base
CROSS APPLY (SELECT CAST(DATEADD(DAY, -1, GETDATE()) AS date) AS ayer) h
CROSS APPLY (SELECT
    dias_pedido_activacion = CASE WHEN ISNULL(CAST(fecha_activacion AS date), h.ayer) < CAST(fecha_pedido AS date) THEN 0
                                  ELSE DATEDIFF(DAY, fecha_pedido, ISNULL(CAST(fecha_activacion AS date), h.ayer)) END,
    dias_activacion_loteo  = CASE WHEN fecha_activacion IS NULL THEN NULL
                                  WHEN ISNULL(CAST(fecha_loteo AS date), h.ayer) < CAST(fecha_activacion AS date) THEN 0
                                  ELSE DATEDIFF(DAY, fecha_activacion, ISNULL(CAST(fecha_loteo AS date), h.ayer)) END,
    dias_loteo_entrega     = CASE WHEN fecha_loteo IS NULL THEN NULL
                                  WHEN ISNULL(CAST(fecha_entrega_almacen AS date), h.ayer) < CAST(fecha_loteo AS date) THEN 0
                                  ELSE DATEDIFF(DAY, fecha_loteo, ISNULL(CAST(fecha_entrega_almacen AS date), h.ayer)) END,
    dias_pedido_entrega    = CASE WHEN ISNULL(CAST(fecha_entrega_almacen AS date), h.ayer) < CAST(fecha_pedido AS date) THEN 0
                                  ELSE DATEDIFF(DAY, fecha_pedido, ISNULL(CAST(fecha_entrega_almacen AS date), h.ayer)) END
) d
ORDER BY fecha_pedido, pedido, orden_fabricacion;
