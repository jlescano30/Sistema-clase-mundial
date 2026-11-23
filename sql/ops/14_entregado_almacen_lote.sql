/* =====================================================================================
   ops · PRODUCTO TERMINADO ENTREGADO A ALMACÉN POR DÍA Y LOTE (México / exportación / nacional)
   Servidor 172.168.60.20 · PROD_UNILENE2 + SatelliteCore · SOLO LECTURA · Parámetros @desde, @hasta (día calendario del Kardex)
   Mismo movimiento que 11_entregado_almacen.sql (NI / CCI hacia almacenes de PT = Capacidad PCP «Cantidad Entregada
   Almacén»), pero por lote. El lote es la OF.
   proyecto = misma regla que la query de Producción (la Torre la usa para el PT de cada proyecto):
     MEX = el pedido de la OF (EP_ProgramacionLote.PedidoNumero) está en TBDConfiguracion 86 'PEDIDO'
     EXP = lote que empieza con PE (exportación, incluida la de veterinaria) · NAC = el resto
   LEFT JOIN directo: un registro por NumeroLote y uno por pedido en la lista 86 (validado), no duplica.
   cliente_id / tipo_ref / pedido quedan como respaldo (backlog de pedidos y trazabilidad).
   ===================================================================================== */
-- <parametros>
DECLARE @desde date = '2026-11-02', @hasta date = '2026-11-08';
-- </parametros>
SELECT CAST(K.Fecha AS date)          AS fecha,
       RTRIM(TD.Lote)                 AS lote,
       RTRIM(K.AlmacenCodigo)         AS almacen,
       pl.Cliente                     AS cliente_id,  -- código del cliente de la OF (sin nombre)
       RTRIM(pl.ReferenciaTipo)       AS tipo_ref,    -- EXP = exportación (incl. México) · LIC/NOR/STP = nacional
       RTRIM(pl.PedidoNumero)         AS pedido,
       CASE WHEN cf.ValorTexto1 IS NOT NULL THEN 'MEX' WHEN TD.Lote LIKE 'PE%' THEN 'EXP' ELSE 'NAC' END AS proyecto,
       SUM(K.Cantidad)                AS cantidad
FROM PROD_UNILENE2.dbo.WH_Kardex K WITH (NOLOCK)
JOIN PROD_UNILENE2.dbo.WH_TransaccionHeader TH WITH (NOLOCK)
  ON K.ReferenciaCompaniaSocio = TH.CompaniaSocio AND K.ReferenciaTipoDocumento = TH.TipoDocumento
 AND K.ReferenciaNumeroDocumento = TH.NumeroDocumento
JOIN PROD_UNILENE2.dbo.WH_TransaccionDetalle TD WITH (NOLOCK)
  ON TD.CompaniaSocio = K.ReferenciaCompaniaSocio AND TD.TipoDocumento = K.ReferenciaTipoDocumento
 AND TD.NumeroDocumento = K.ReferenciaNumeroDocumento AND TD.Secuencia = K.ReferenciaSecuencia
JOIN PROD_UNILENE2.dbo.WH_ItemMast IM WITH (NOLOCK)   ON K.Item = IM.Item
JOIN PROD_UNILENE2.dbo.WH_AlmacenMast AM WITH (NOLOCK) ON K.AlmacenCodigo = AM.AlmacenCodigo
LEFT JOIN PROD_UNILENE2.dbo.EP_ProgramacionLote pl WITH (NOLOCK)
       ON pl.CompaniaSocio = '01000000' AND pl.NumeroLote = TD.Lote
LEFT JOIN SatelliteCore.dbo.TBDConfiguracion cf WITH (NOLOCK)
       ON cf.IdConfiguracion = 86 AND cf.Grupo = 'PEDIDO' AND cf.ValorTexto1 = pl.PedidoNumero
WHERE K.Fecha >= @desde AND K.Fecha < DATEADD(DAY, 1, @hasta)
  AND AM.CompaniaSocio = '01000000'
  AND TH.Estado = 'PR' AND TH.TipoDocumento = 'NI' AND TH.TransaccionCodigo = 'CCI'
  AND K.AlmacenCodigo IN ('ALMPRT', 'ALMLICIT', 'ALMSD', 'ALMDRO', 'ALMMAT', 'ALMPRO')
  AND IM.Familia IN ('MC', 'SC', 'SD', 'SO', 'SP', 'SR', 'ST', 'SV', 'MD') AND IM.Linea = 'P'
  AND TD.Lote IS NOT NULL
GROUP BY CAST(K.Fecha AS date), RTRIM(TD.Lote), RTRIM(K.AlmacenCodigo), pl.Cliente, RTRIM(pl.ReferenciaTipo),
         RTRIM(pl.PedidoNumero),
         CASE WHEN cf.ValorTexto1 IS NOT NULL THEN 'MEX' WHEN TD.Lote LIKE 'PE%' THEN 'EXP' ELSE 'NAC' END
ORDER BY fecha, lote;
