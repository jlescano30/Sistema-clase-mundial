/* Informe Power BI : LC_Engaste
   Tabla del modelo  : BonoEngaste
   Origen            : Sql.Database("172.168.60.20", "PROD_UNILENE2")  (ERPBD\SQLSERVER = 172.168.60.20)
   .pbix modificado  : 2026-11-05 10:28
   Extraído          : 2026-11-08 con scripts/extraer_queries_pbix.py (pbixray). SQL nativo tal cual, sin cambios.
   SOLO LECTURA: no ejecutar nada que escriba en producción. */

SELECT 
    CodEngastador,
    convert(int,format(ED.FechaEngaste,'yyyyMMdd')) Fecha,
    rtrim(I.ITEM) Item,
    -- BonoMes: 
    SUM(CASE WHEN 1=1 ----los que pasan el filtro general
	THEN 
        IIF(CANTIDAD/NULLIF((DATEDIFF(MINUTE, ED.FechaInicio, ED.FechaFin)* (B.Und_h_Teórica / 60.0)),0) >= 0.65, Cuota_E1_65_S_und*(60*Cantidad/ DATEDIFF(MINUTE, ED.FechaInicio, ED.FechaFin) - B.Und_h_Base_55),
        IIF(CANTIDAD/NULLIF((DATEDIFF(MINUTE, ED.FechaInicio, ED.FechaFin)* (B.Und_h_Teórica / 60.0)),0) >= 0.70, Cuota_E2_70_S_und*(60*Cantidad/ DATEDIFF(MINUTE, ED.FechaInicio, ED.FechaFin) - B.Und_h_Base_55),
        IIF(CANTIDAD/NULLIF((DATEDIFF(MINUTE, ED.FechaInicio, ED.FechaFin)* (B.Und_h_Teórica / 60.0)),0) >= 0.75, Cuota_E3_75_S_und*(60*Cantidad/ DATEDIFF(MINUTE, ED.FechaInicio, ED.FechaFin) - B.Und_h_Base_55),
        IIF(CANTIDAD/NULLIF((DATEDIFF(MINUTE, ED.FechaInicio, ED.FechaFin)* (B.Und_h_Teórica / 60.0)),0) >= 0.80, Cuota_E4_80_S_und*(60*Cantidad/ DATEDIFF(MINUTE, ED.FechaInicio, ED.FechaFin) - B.Und_h_Base_55), 0 )))) END) AS Bono
FROM SatelliteCore.dbo.TBMEngasteDigitador ED WITH (NOLOCK)
LEFT JOIN PROD_UNILENE2.dbo.EP_PROGRAMACIONLOTE PL WITH (NOLOCK) ON ED.OrdenFabricacion = PL.NumeroLote
LEFT JOIN PROD_UNILENE2..wh_itemmast as I ON pl.ITEM=i.Item and I.ITEM LIKE 'PS%'
--LEFT JOIN SatelliteCore.dbo.MetaVelocidadEngaste MV WITH (NOLOCK) ON RTRIM(PL.Item) = RTRIM(MV.Item)
LEFT JOIN PROD_UNILENE2.dbo.PersonaMast PM WITH (NOLOCK) ON ED.CodEngastador=PM.Persona and pm.Persona!=24205
LEFT JOIN PROD_UNILENE2..EP_ITEMCOMPONENTE AS R WITH (NOLOCK) ON PL.ITEM =R.ITEM AND R.ITEMCOMPONENTE LIKE 'ISTAG%'
LEFT JOIN PROD_UNILENE2..wh_itemmast AS I2 WITH (NOLOCK) ON R.ITEMCOMPONENTE = I2.Item and I2.Item LIKE 'ISTAG%'
LEFT JOIN SatelliteCore..AlambresBonoCP AS B WITH (NOLOCK) ON cast(substring(I2.NumeroDeParte,10,3)/100.000 as decimal(10,3))= B.Alambre_mm and iif(substring(I.numerodeparte,18,1)='B','SI','NO') = B.Doble_Aguja
WHERE fechaengaste >= '2026-05-01'
AND ED.estado != 'E'
GROUP BY CodEngastador,
    convert(int,format(ED.FechaEngaste,'yyyyMMdd')),
    rtrim(I.ITEM) 
--order by  convert(int,format(ED.FechaEngaste,'yyyyMMdd'))
