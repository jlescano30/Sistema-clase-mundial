/* Informe Power BI : LC_Engaste
   Tabla del modelo  : Engaste
   Origen            : Sql.Database("172.168.60.20", "PROD_UNILENE2")  (ERPBD\SQLSERVER = 172.168.60.20)
   .pbix modificado  : 2026-11-05 10:28
   Extraído          : 2026-11-08 con scripts/extraer_queries_pbix.py (pbixray). SQL nativo tal cual, sin cambios.
   SOLO LECTURA: no ejecutar nada que escriba en producción. */

select 
	ED.OrdenFabricacion,
	cast(format( ED.fechaengaste,'yyyyMMdd') as int) fecha,
	RTRIM(PL.ITEM) CodItem,
	ED.Cantidad,
	ED.CodEngastador,
	ED.CodProbador,
	ED.CodMaquinaProbado,
	ED.FechaInicio,
	ED.FechaFin,
	DATEDIFF(MINUTE, ED.FechaInicio, ED.FechaFin)* ( ISNULL( B.Und_h_Teórica, B2.Und_h_Teórica) / 60.0) TiempoMin,
	DATEDIFF(MINUTE, ED.FechaInicio, ED.FechaFin) Minutos,
	CASE WHEN UPPER(CodMaquinaEngaste)='SN'
		THEN NULL
		WHEN left(CodMaquinaEngaste,4)='PREP'
		THEN NULL
		WHEN UPPER(CodMaquinaEngaste) in ('PORT1','PORT02')
		THEN NULL
		WHEN UPPER(CodMaquinaEngaste)='PGEN-15'
		THEN 'PGEN-15'
		WHEN PM.PERSONA IS NOT NULL AND LEN(CodMaquinaEngaste)>3
		THEN NULL 
		ELSE 'PREE-'+FORMAT(CAST(SUBSTRING(case when left(CodMaquinaEngaste,4)!='PREE' and left(CodMaquinaEngaste,3)='PRE' then replace(CodMaquinaEngaste,'PRE','PREE') else CodMaquinaEngaste end,CHARINDEX('-',case when CHARINDEX('-',case when left(CodMaquinaEngaste,4)!='PREE' and left(CodMaquinaEngaste,3)='PRE' then replace(CodMaquinaEngaste,'PRE','PREE') else CodMaquinaEngaste end)=0 then replace(case when left(CodMaquinaEngaste,4)!='PREE' and left(CodMaquinaEngaste,3)='PRE' then replace(CodMaquinaEngaste,'PRE','PREE') else CodMaquinaEngaste end,'PREE','PREE-') else case when left(CodMaquinaEngaste,4)!='PREE' and left(CodMaquinaEngaste,3)='PRE' then replace(CodMaquinaEngaste,'PRE','PREE') else CodMaquinaEngaste end end)+1,2) AS INT),'00')
		END CodMaquinaEngaste
from SatelliteCore.dbo.TBMEngasteDigitador ED WITH (NOLOCK)
LEFT JOIN PROD_UNILENE2.dbo.EP_PROGRAMACIONLOTE PL WITH (NOLOCK)
 ON ED.OrdenFabricacion = PL.NumeroLote
JOIN PROD_UNILENE2..wh_itemmast as I ON pl.ITEM=i.Item and I.ITEM LIKE 'PS%'
LEFT JOIN PROD_UNILENE2..EP_ITEMCOMPONENTE AS R WITH (NOLOCK) ON PL.ITEM =R.ITEM AND R.ITEMCOMPONENTE LIKE 'ISTAG%'
JOIN PROD_UNILENE2..wh_itemmast AS I2 WITH (NOLOCK) ON R.ITEMCOMPONENTE = I2.Item and I2.Item LIKE 'ISTAG%'
LEFT JOIN SatelliteCore..AlambresBonoCP AS B WITH (NOLOCK) ON cast(substring(I2.NumeroDeParte,10,3)/100.000 as decimal(10,3))= B.Alambre_mm and iif(substring(I.numerodeparte,18,1)='B','SI','NO') = B.Doble_Aguja
LEFT JOIN SatelliteCore..AlambresBonoCP AS B2 WITH (NOLOCK) ON cast(substring(I2.NumeroDeParte,10,3)/100.000 as decimal(10,3))+0.01= B2.Alambre_mm and iif(substring(I.numerodeparte,18,1)='B','SI','NO') = B2.Doble_Aguja
LEFT JOIN PROD_UNILENE2.dbo.PersonaMast PM WITH (NOLOCK) 
	ON CAST(PM.Persona AS VARCHAR)=CAST(ED.CodMaquinaEngaste AS VARCHAR)
where ED.estado!='E'
