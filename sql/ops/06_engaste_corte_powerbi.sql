/* =====================================================================================
   ops · ENGASTE CON EL CORTE DE POWER BI (solo para conciliar; NO es la cifra oficial)
   Servidor 172.168.60.20 · SatelliteCore · SOLO LECTURA · Parámetros @desde, @hasta (día CALENDARIO)
   Replica la tabla Engaste de «Capacidad PCP» (sql/powerbi/Capacidad_PCP/Engaste.sql):
     día = TBMEngasteDigitador.FechaEngaste = fecha calendario de FechaInicio (00:00–23:59)
     Estado <> 'E', sin cruzar OF/ítem.
   Por eso la madrugada (00:00–06:59) del turno noche cae en el día SIGUIENTE en Power BI y en el MISMO día en Satélite.
   Verificado 08/11/2026: 02/11 86 134 · 03/11 105 977 · 04/11 115 070 · 05/11 103 788 = cifras de Capacidad PCP.
   ===================================================================================== */
-- <parametros>
DECLARE @desde date = '2026-11-02', @hasta date = '2026-11-07';
-- </parametros>
SELECT CAST(ed.FechaEngaste AS date)              AS fecha,
       SUM(ed.Cantidad)                           AS cantidad,
       COUNT(*)                                   AS registros,
       COUNT(DISTINCT ed.CodEngastador)           AS engastadores,
       SUM(CASE WHEN DATEPART(HOUR, ed.FechaInicio) < 7 THEN ed.Cantidad ELSE 0 END) AS cantidad_madrugada,
       MAX(ed.FechaRegistro)                      AS ultimo_registro
FROM SatelliteCore.dbo.TBMEngasteDigitador ed WITH (NOLOCK)
WHERE ed.Estado <> 'E'
  AND ed.FechaEngaste >= @desde AND ed.FechaEngaste < DATEADD(DAY, 1, @hasta)
GROUP BY CAST(ed.FechaEngaste AS date)
ORDER BY fecha;
