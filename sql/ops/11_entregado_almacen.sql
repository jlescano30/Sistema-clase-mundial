/* =====================================================================================
   ops · PRODUCIDO (ingreso a control de calidad) Y ENTREGADO A ALMACÉN POR DÍA Y PROYECTO (suturas)
   Servidor 172.168.60.20 · PROD_UNILENE2 + SatelliteCore · SOLO LECTURA · Parámetros @desde, @hasta (día calendario del Kardex)
   Dos movimientos de Kardex, los mismos de Capacidad PCP:
     PRODUCIDA_CC      = NI / PRI hacia CONTRCALID          -> Capacidad PCP[EntregaCC]      -> «Cantidad Producida»
     ENTREGADA_ALMACEN = NI / CCI hacia ALMPRT, ALMLICIT, ALMSD, ALMDRO, ALMMAT, ALMPRO
                                                            -> Capacidad PCP[EntregaAlmacen] -> «Cantidad Entregada Almacén»
   Proyecto = misma regla que la query de Producción (TBDConfiguracion 86):
     MEX = el pedido de la OF (EP_ProgramacionLote.PedidoNumero) está en TBDConfiguracion 86 'PEDIDO'
     EXP = lote que empieza con PE (exportación, incluida la de veterinaria) · NAC = el resto
   LEFT JOIN directo: EP_ProgramacionLote tiene un solo registro por NumeroLote y la lista 86 un solo registro
   por pedido (validado 22/11: 150,245 = 150,245 y 60 = 60), así que no duplica cantidades.
   Sin RTRIM en las columnas de los JOIN/filtros (CHAR compara sin espacios finales) para que SQL Server use índices.
   Solo documentos procesados (TH.Estado = 'PR'), con lote, ítems de suturas (Familia MC..MD · Linea P).
   ===================================================================================== */
-- <parametros>
DECLARE @desde date = '2026-11-02', @hasta date = '2026-11-07';
-- </parametros>
SELECT CAST(K.Fecha AS date)                                              AS fecha,
       CASE WHEN TH.TransaccionCodigo = 'PRI' THEN 'PRODUCIDA_CC' ELSE 'ENTREGADA_ALMACEN' END AS movimiento,
       RTRIM(K.AlmacenCodigo)                                             AS almacen,
       CASE WHEN cf.ValorTexto1 IS NOT NULL THEN 'MEX' WHEN TD.Lote LIKE 'PE%' THEN 'EXP' ELSE 'NAC' END AS proyecto,
       SUM(K.Cantidad)                                                    AS cantidad,
       COUNT(DISTINCT TD.Lote)                                            AS lotes,
       COUNT(DISTINCT K.ReferenciaNumeroDocumento)                        AS documentos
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
  AND TH.Estado = 'PR' AND TH.TipoDocumento = 'NI'
  AND ((TH.TransaccionCodigo = 'PRI' AND K.AlmacenCodigo = 'CONTRCALID')
    OR (TH.TransaccionCodigo = 'CCI' AND K.AlmacenCodigo IN ('ALMPRT', 'ALMLICIT', 'ALMSD', 'ALMDRO', 'ALMMAT', 'ALMPRO')))
  AND IM.Familia IN ('MC', 'SC', 'SD', 'SO', 'SP', 'SR', 'ST', 'SV', 'MD') AND IM.Linea = 'P'
  AND TD.Lote IS NOT NULL
GROUP BY CAST(K.Fecha AS date), CASE WHEN TH.TransaccionCodigo = 'PRI' THEN 'PRODUCIDA_CC' ELSE 'ENTREGADA_ALMACEN' END,
         RTRIM(K.AlmacenCodigo),
         CASE WHEN cf.ValorTexto1 IS NOT NULL THEN 'MEX' WHEN TD.Lote LIKE 'PE%' THEN 'EXP' ELSE 'NAC' END
ORDER BY fecha, movimiento, almacen, proyecto;
