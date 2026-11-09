/* =====================================================================================
   ops · MERMA DE ENGASTE (avances de probado con merma)
   Servidor 172.168.60.20 · SatelliteCore · SOLO LECTURA · Parámetros @desde, @hasta
   Origen Power BI: LC_Engaste[MermaEngaste] = TBDEngasteAvances (Estado = 'I') + TBMEngaste.
   % merma = Σ merma / (Σ cantidad + Σ merma)  (medida [Merma] de LC_Engaste; no promediar porcentajes)
   Día: LC_Engaste usa el día CALENDARIO de EA.FechaInicio; aquí se entrega el día de Satélite (FechaInicio − 7 h)
   para que cuadre con el engaste del mismo día, y también fecha_calendario para comparar con Power BI.
   ===================================================================================== */
-- <parametros>
DECLARE @desde date = '2026-11-02', @hasta date = '2026-11-07';
-- </parametros>
SELECT CAST(DATEADD(HOUR, -7, ea.FechaInicio) AS date)  AS fecha,
       CAST(ea.FechaInicio AS date)                     AS fecha_calendario,
       CAST(e.CodPersona AS varchar(20))                AS cod_engastador,
       SUM(ea.Cantidad)                                 AS cantidad,
       SUM(ea.Merma)                                    AS merma,
       COUNT(*)                                         AS avances
FROM SatelliteCore.dbo.TBDEngasteAvances ea WITH (NOLOCK)
JOIN SatelliteCore.dbo.TBMEngaste e WITH (NOLOCK) ON e.Id = ea.IdEngaste
WHERE ea.Estado = 'I'
  AND ea.FechaInicio >= DATEADD(HOUR, 7, CAST(@desde AS datetime))
  AND ea.FechaInicio <  DATEADD(HOUR, 31, CAST(@hasta AS datetime))
GROUP BY CAST(DATEADD(HOUR, -7, ea.FechaInicio) AS date), CAST(ea.FechaInicio AS date), CAST(e.CodPersona AS varchar(20))
ORDER BY fecha, cod_engastador;
