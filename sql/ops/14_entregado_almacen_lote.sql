/* =====================================================================================
   ops · PRODUCTO TERMINADO ENTREGADO A ALMACÉN POR DÍA Y LOTE (para separar México / regulares)
   Servidor 172.168.60.20 · PROD_UNILENE2 · SOLO LECTURA · Parámetros @desde, @hasta (día calendario del Kardex)
   Mismo movimiento que 11_entregado_almacen.sql (NI / CCI hacia almacenes de PT = Capacidad PCP «Cantidad Entregada
   Almacén»), pero por lote. El lote es la OF: la Torre lo cruza con el PCP (OF -> segmento LICITACION_MX / REGULAR).
   ===================================================================================== */
-- <parametros>
DECLARE @desde date = '2026-11-02', @hasta date = '2026-11-08';
-- </parametros>
SELECT CAST(K.Fecha AS date)        AS fecha,
       RTRIM(TD.Lote)               AS lote,
       RTRIM(K.AlmacenCodigo)       AS almacen,
       MAX(pl.Cliente)              AS cliente_id,  -- código del cliente de la OF (sin nombre)
       MAX(RTRIM(pl.ReferenciaTipo)) AS tipo_ref,   -- EXP = exportación (incl. México) · LIC/NOR/STP = nacional
       SUM(K.Cantidad)              AS cantidad
FROM PROD_UNILENE2.dbo.WH_Kardex K WITH (NOLOCK)
JOIN PROD_UNILENE2.dbo.WH_TransaccionHeader TH WITH (NOLOCK)
  ON K.ReferenciaCompaniaSocio = TH.CompaniaSocio AND K.ReferenciaTipoDocumento = TH.TipoDocumento
 AND K.ReferenciaNumeroDocumento = TH.NumeroDocumento
JOIN PROD_UNILENE2.dbo.WH_TransaccionDetalle TD WITH (NOLOCK)
  ON TD.CompaniaSocio = K.ReferenciaCompaniaSocio AND TD.TipoDocumento = K.ReferenciaTipoDocumento
 AND TD.NumeroDocumento = K.ReferenciaNumeroDocumento AND TD.Secuencia = K.ReferenciaSecuencia
JOIN PROD_UNILENE2.dbo.WH_ItemMast IM WITH (NOLOCK)   ON K.Item = IM.Item
JOIN PROD_UNILENE2.dbo.WH_AlmacenMast AM WITH (NOLOCK) ON K.AlmacenCodigo = AM.AlmacenCodigo
LEFT JOIN PROD_UNILENE2.dbo.EP_ProgramacionLote pl WITH (NOLOCK) ON pl.CompaniaSocio = '01000000' AND pl.NumeroLote = RTRIM(TD.Lote)
WHERE K.Fecha >= @desde AND K.Fecha < DATEADD(DAY, 1, @hasta)
  AND AM.CompaniaSocio = '01000000'
  AND TH.Estado = 'PR' AND TH.TipoDocumento = 'NI' AND TH.TransaccionCodigo = 'CCI'
  AND RTRIM(K.AlmacenCodigo) IN ('ALMPRT', 'ALMLICIT', 'ALMSD', 'ALMDRO', 'ALMMAT', 'ALMPRO')
  AND IM.Familia IN ('MC', 'SC', 'SD', 'SO', 'SP', 'SR', 'ST', 'SV', 'MD') AND IM.Linea = 'P'
  AND TD.Lote IS NOT NULL
GROUP BY CAST(K.Fecha AS date), RTRIM(TD.Lote), RTRIM(K.AlmacenCodigo)
ORDER BY fecha, lote;
