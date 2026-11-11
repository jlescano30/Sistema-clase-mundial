/* =====================================================================================
   ops · PROBADO POR DÍA (registro del probador)
   Servidor 172.168.60.20 · SatelliteCore + PROD_UNILENE2 · SOLO LECTURA · Parámetros @desde, @hasta (día de registro)
   Pantalla Satélite: Producción > Engaste > Engastes probados = SP dbo.usp_ReporteEngastesProbados
     TBDEngasteAvances (Estado I) + TBMEngaste, por CAST(FechaHoraRegistro AS date), con los mismos INNER JOIN del SP
     (persona, OF en EP_ProgramacionLote 01000000, ítem, primer evento I de TBDEngaste). Sin nombres.
   Es un registro distinto del digitador de engaste (TBMEngasteDigitador): lo llena el probador al probar.
   ===================================================================================== */
-- <parametros>
DECLARE @desde date = '2026-11-02', @hasta date = '2026-11-10';
-- </parametros>
WITH x AS (
    SELECT CAST(a.FechaHoraRegistro AS date) AS fecha, b.CodPersona, b.OrdFabricacion, b.Id AS IdAsignacion,
           a.UsuarioRegistro, a.Cantidad, a.Merma, a.MermaMesa
    FROM SatelliteCore.dbo.TBDEngasteAvances a WITH (NOLOCK)
    JOIN SatelliteCore.dbo.TBMEngaste b WITH (NOLOCK) ON b.Id = a.IdEngaste
    WHERE a.Estado = 'I'
      AND a.FechaHoraRegistro >= @desde AND a.FechaHoraRegistro < DATEADD(DAY, 1, @hasta)
)
SELECT x.fecha,
       SUM(x.Cantidad)                     AS cantidad_probada,
       SUM(ISNULL(x.Merma, 0))             AS merma_probado,
       SUM(ISNULL(x.MermaMesa, 0))         AS merma_mesa,
       COUNT(DISTINCT x.UsuarioRegistro)   AS probadores,
       COUNT(DISTINCT x.CodPersona)        AS engastadores,
       COUNT(*)                            AS registros
FROM x
JOIN PROD_UNILENE2.dbo.PersonaMast p WITH (NOLOCK)          ON p.Persona = x.CodPersona
JOIN PROD_UNILENE2.dbo.EP_ProgramacionLote pl WITH (NOLOCK) ON pl.CompaniaSocio = '01000000' AND pl.NumeroLote = x.OrdFabricacion
JOIN PROD_UNILENE2.dbo.WH_ItemMast im WITH (NOLOCK)         ON im.Item = pl.Item
WHERE EXISTS (SELECT 1 FROM SatelliteCore.dbo.TBDEngaste e WITH (NOLOCK) WHERE e.IdEngaste = x.IdAsignacion AND e.Evento = 'I')
GROUP BY x.fecha
ORDER BY x.fecha;
