/* Informe Power BI : Tiempos PCP
   Tabla del modelo  : Producto
   Origen            : Sql.Database("ERPBD\SQLSERVER", "SatelliteCore")  (ERPBD\SQLSERVER = 172.168.60.20)
   .pbix modificado  : 2026-11-08 12:21
   Extraído          : 2026-11-08 con scripts/extraer_queries_pbix.py (pbixray). SQL nativo tal cual, sin cambios.
   Nota              : después del SQL hay pasos M (ver <tabla>.m)
   SOLO LECTURA: no ejecutar nada que escriba en producción. */

select  rtrim(IM.ITEM) CODITEM,
	UPPER(RTRIM(IM.DescripcionLocal)) ITEM,
	RTRIM(IM.NUMERODEPARTE) NUMERODEPARTE,
	RTRIM(PR.LINEA_NEWCOMERCIAL) LINEA,
	RTRIM(PR.AGRUPADOR_NEWCOMERCIAL) AGRUPADOR,
	RTRIM(PR.SUB_AGRUPADOR_NEWCOMERCIAL) SUBAGRUPADOR,
	RTRIM(PR.DPRO_DESC_FAMILIA) FAMILIA,
	--SUBSTRING(IM.DescripcionLocal,1,CHARINDEX(' ',IM.DescripcionLocal)),
	--SUBSTRING(PR.DPRO_DESC_SUB_FAMILIA,1,CHARINDEX(' ',PR.DPRO_DESC_SUB_FAMILIA)),
	CASE WHEN SUBSTRING(PR.DPRO_DESC_SUB_FAMILIA,1,CHARINDEX(' ',PR.DPRO_DESC_SUB_FAMILIA)) IN ('ALAMBRE ','FLEXICATGUT ','HILOS ','ENDOBUTON ','NYLON ')
		THEN RTRIM(PR.DPRO_DESC_SUB_FAMILIA) 
		WHEN UPPER(RTRIM(SUBSTRING(IM.DescripcionLocal,1,CHARINDEX(' ',IM.DescripcionLocal))))='SEDA'
		THEN 'SEDA NEGRA TRENZADA'                               
		WHEN UPPER(RTRIM(SUBSTRING(IM.DescripcionLocal,1,CHARINDEX(' ',IM.DescripcionLocal))))='ÁCIDO'
		THEN 'ACIDO POLIGLICOLICO'                               
		ELSE RTRIM(PR.DPRO_DESC_SUB_FAMILIA) 
		END SUBFAMILIA
FROM PROD_UNILENE2.dbo.WH_ItemMast IM WITH (NOLOCK)
LEFT JOIN DM_VENTAS.dbo.DIM_PRODUCTO PR WITH (NOLOCK)
	ON RTRIM(PR.DPRO_CODIGO)=RTRIM(IM.ITEM)
LEFT JOIN [SatelliteCore].dbo.[TBDConfiguracion] CS WITH (NOLOCK)
    ON CS.ValorTexto1 = 'CLASIFSUTURA'
	AND CS.Estado = 'A' 
	AND CS.ValorTexto2 = substring(im.NumeroDeParte,3,2)
WHERE PR.DPRO_ORDE_AGRUPADOR='01. SUTURAS' and IM.ItemTipo='PT'
