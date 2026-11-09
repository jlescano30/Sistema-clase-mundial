/* =====================================================================================
   ops · PEDIDOS INGRESADOS POR DÍA Y TIPO DE VENTA (suturas)
   Servidor 172.168.60.20 · PROD_UNILENE2 · SOLO LECTURA · Parámetros @desde, @hasta (día calendario)
   Origen Power BI: Capacidad PCP[Pedidos] -> medida [Cantidad Pedidos Ingresados] (tarjeta «Cantidad pedidos»).
   Regla del .pbix: pedidos APROBADOS (EP_PEDIDO.ESTADO = 'AP') por FECHAPREPARACION, ítems de suturas
   (Familia MC,SC,SD,SO,SP,SR,ST,SV,MD · Linea P). Ojo: el pendiente (09) usa estado <> 'AN' (incluye otros estados).
   Tipo de venta agrupado como TipoVenta del .pbix (Servicios/Refacturación/Muestra/Online/Consignación -> Compra Directa).
   ===================================================================================== */
-- <parametros>
DECLARE @desde date = '2026-11-02', @hasta date = '2026-11-07';
-- </parametros>
SELECT CAST(ep.FECHAPREPARACION AS date)                                   AS fecha,
       ep.TIPOVENTA                                                        AS id_tipo_venta,
       CASE WHEN RTRIM(tv.DescripcionLocal) IN ('Servicios', 'Refacturación', 'Venta Muestra', 'Venta Online',
                                               'Venta Consignacion', 'Venta Online Referido') THEN 'Compra Directa'
            WHEN RTRIM(tv.DescripcionLocal) = 'Vent. Horizontal produc.' THEN 'Venta Horizontal'
            ELSE RTRIM(tv.DescripcionLocal) END                            AS tipo_venta,
       SUM(epd.CANTIDADPEDIDA)                                             AS cantidad_pedida,
       COUNT(DISTINCT ep.PEDIDONUMERO)                                     AS pedidos
FROM PROD_UNILENE2.dbo.EP_PEDIDODETALLE epd WITH (NOLOCK)
JOIN PROD_UNILENE2.dbo.EP_PEDIDO ep WITH (NOLOCK)
  ON epd.COMPANIASOCIO = ep.COMPANIASOCIO AND epd.PEDIDONUMERO = ep.PEDIDONUMERO AND ep.ESTADO = 'AP'
JOIN PROD_UNILENE2.dbo.WH_ItemMast im WITH (NOLOCK)
  ON RTRIM(epd.ITEM) = RTRIM(im.Item) AND im.Familia IN ('MC', 'SC', 'SD', 'SO', 'SP', 'SR', 'ST', 'SV', 'MD') AND im.Linea = 'P'
LEFT JOIN PROD_UNILENE2.dbo.CO_TipoVenta tv WITH (NOLOCK) ON tv.TipoVenta = ep.TIPOVENTA
WHERE ep.FECHAPREPARACION >= @desde AND ep.FECHAPREPARACION < DATEADD(DAY, 1, @hasta)
GROUP BY CAST(ep.FECHAPREPARACION AS date), ep.TIPOVENTA, tv.DescripcionLocal
ORDER BY fecha, tipo_venta;
