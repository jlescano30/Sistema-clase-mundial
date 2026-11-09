/* Informe Power BI : Capacidad PCP
   Tabla del modelo  : EntregaAlmacen
   Origen            : Sql.Database("ERPBD\SQLSERVER", "Prod_Unilene2")  (ERPBD\SQLSERVER = 172.168.60.20)
   .pbix modificado  : 2026-11-03 11:50
   Extraído          : 2026-11-08 con scripts/extraer_queries_pbix.py (pbixray). SQL nativo tal cual, sin cambios.
   SOLO LECTURA: no ejecutar nada que escriba en producción. */

SELECT 
	K.Item, 
	RTRIM(TD.Lote) Lote , 
	K.Condicion, 
	K.Periodo, 
	CAST(K.Fecha as DATE) Fecha,
	K.ReferenciaTipoDocumento, 
	K.ReferenciaNumeroDocumento,
	K.TransaccionCodigo, 
	K.PrecioUnitario, 
	K.Cantidad,
	K.MontoTotal, 
	K.PrecioUnitarioDolares, 
	K.MontoTotalDolares,
	K.AlmacenCodigo, 
	TH.FechaDocumento,
	TH.ReferenciaTipoDocumento ReferenciaTipoDocumento2,
	TH.ReferenciaNumeroDocumento ReferenciaNumeroDocumento2,
	TH.Companiasocio,
	IM.DescripcionLocal,
	IAL.LoteFabricacion LoteProduccion
FROM WH_Kardex K WITH(NOLOCK)
INNER JOIN WH_TransaccionHeader TH WITH(NOLOCK)
	ON K.ReferenciaCompaniaSocio = TH.CompaniaSocio 
	AND K.ReferenciaTipoDocumento = TH.TipoDocumento 
	AND K.ReferenciaNumeroDocumento = TH.NumeroDocumento
INNER JOIN WH_TransaccionDetalle TD WITH(NOLOCK)
	ON TD.CompaniaSocio = K.ReferenciaCompaniaSocio 
	AND TD.TipoDocumento = K.ReferenciaTipoDocumento 
	AND TD.NumeroDocumento = K.ReferenciaNumeroDocumento 
	AND TD.Secuencia = K.ReferenciaSecuencia 
INNER JOIN WH_ItemMast IM WITH(NOLOCK) 
	ON K.Item = IM.Item
INNER JOIN WH_AlmacenMast AM WITH(NOLOCK) 
	ON K.AlmacenCodigo= AM.AlmacenCodigo
LEFT JOIN WH_ItemAlmacenLote IAL WITH(NOLOCK)
	ON IAL.Item = K.Item 
	AND IAL.Condicion = K.Condicion 
	AND IAL.AlmacenCodigo = K.AlmacenCodigo
	AND IAL.Lote = K.Lote 
WHERE K.Periodo >= '202602' 
AND AM.CompaniaSocio = '01000000'
AND TH.Estado='PR'
AND TH.TipoDocumento='NI'
AND TH.TransaccionCodigo IN ('CCI')
AND RTRIM(K.AlmacenCodigo) in ('ALMPRT','ALMLICIT','ALMSD','ALMDRO','ALMMAT','ALMPRO')
AND IM.Familia in ('MC','SC','SD','SO','SP','SR','ST','SV','MD')  
AND IM.linea='P'
AND TD.Lote IS NOT NULL
