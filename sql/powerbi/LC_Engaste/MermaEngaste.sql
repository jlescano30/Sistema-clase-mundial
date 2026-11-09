/* Informe Power BI : LC_Engaste
   Tabla del modelo  : MermaEngaste
   Origen            : Sql.Database("172.168.60.20", "PROD_UNILENE2")  (ERPBD\SQLSERVER = 172.168.60.20)
   .pbix modificado  : 2026-11-05 10:28
   Extraído          : 2026-11-08 con scripts/extraer_queries_pbix.py (pbixray). SQL nativo tal cual, sin cambios.
   SOLO LECTURA: no ejecutar nada que escriba en producción. */

SELECT e.CodPersona,RTRIM(PL.ITEM) CodItem, EA.MERMA,EA.CANTIDAD,cast(format( EA.FechaInicio,'yyyyMMdd') as int) fecha
FROM Satellitecore.dbo.TBDEngasteAvances EA WITH (NOLOCK)
INNER JOIN Satellitecore.dbo.TBMEngaste E WITH (NOLOCK)
	ON E.Id=EA.IdEngaste
LEFT JOIN PROD_UNILENE2.dbo.EP_PROGRAMACIONLOTE PL WITH (NOLOCK)
 ON E.OrdFabricacion = PL.NumeroLote
where EA.estado='I' and CAST(EA.FechaInicio AS DATE) >=  '2026-04-28'
