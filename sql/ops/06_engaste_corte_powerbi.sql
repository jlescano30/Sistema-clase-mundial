/* =====================================================================================
   ops · ENGASTE CON EL CORTE DE POWER BI · SOLO PARA CONCILIAR (python -m scm.ops --probar). La Torre ya NO lo usa:
   desde el 18/11/2026 el Hicimos de engaste = 01_engaste_dia_turno.sql (SP de Satélite, día 07:00–06:59, Estado R, tipo P).
   Servidor 172.168.60.20 · SatelliteCore · SOLO LECTURA · Parámetros @desde, @hasta (día CALENDARIO)
   Replica la tabla Engaste de «Capacidad PCP» (sql/powerbi/Capacidad_PCP/Engaste.sql):
     día = TBMEngasteDigitador.FechaEngaste = fecha calendario de FechaInicio (00:00–23:59)
     Estado <> 'E', sin cruzar OF/ítem.
   Por eso la madrugada (00:00–06:59) del turno noche cae en el día SIGUIENTE en Power BI y en el MISMO día en Satélite.
   Eficiencia = LC_Engaste: Σ cantidad_pbi (ítems PS% con ISTAG) ÷ Σ cantidad_esperada (minutos × und/h teórica / 60).
   Verificado 09/11/2026: 02/11 86 134 · 03/11 105 977 · 04/11 115 070 · 05/11 103 963 · 06/11 109 498 · 07/11 25 368 ·
   08/11 11 664 · 09/11 18 319 = Capacidad PCP. Antes (08/11): 02/11 86 134 · 03/11 105 977 · 04/11 115 070 · 05/11 103 788 = cifras de Capacidad PCP.
   ===================================================================================== */
-- <parametros>
DECLARE @desde date = '2026-11-02', @hasta date = '2026-11-07';
-- </parametros>
WITH reg AS (
    SELECT CAST(ed.FechaEngaste AS date) AS fecha, ed.Cantidad, ed.CodEngastador, ed.FechaInicio, ed.FechaRegistro,
           DATEDIFF(MINUTE, ed.FechaInicio, ed.FechaFin) AS minutos, std.und_h, std.universo_pbi
    FROM SatelliteCore.dbo.TBMEngasteDigitador ed WITH (NOLOCK)
    OUTER APPLY (SELECT TOP 1 im.Item, im.NumeroDeParte
                 FROM PROD_UNILENE2.dbo.EP_ProgramacionLote pl WITH (NOLOCK)
                 JOIN PROD_UNILENE2.dbo.WH_ItemMast im WITH (NOLOCK) ON im.Item = pl.Item
                 WHERE pl.NumeroLote = ed.OrdenFabricacion) it
    -- und/h teórica por alambre y simple/doble aguja (misma regla que LC_Engaste y 01_engaste_dia_turno.sql)
    OUTER APPLY (SELECT TOP 1 ISNULL(b.[Und_h_Teórica], b2.[Und_h_Teórica]) AS und_h, 1 AS universo_pbi
                 FROM PROD_UNILENE2.dbo.EP_ITEMCOMPONENTE r WITH (NOLOCK)
                 JOIN PROD_UNILENE2.dbo.WH_ItemMast i2 WITH (NOLOCK) ON i2.Item = r.ITEMCOMPONENTE
                 LEFT JOIN SatelliteCore.dbo.AlambresBonoCP b WITH (NOLOCK)
                        ON CAST(SUBSTRING(i2.NumeroDeParte, 10, 3) / 100.000 AS decimal(10,3)) = b.Alambre_mm
                       AND IIF(SUBSTRING(it.NumeroDeParte, 18, 1) = 'B', 'SI', 'NO') = b.Doble_Aguja
                 LEFT JOIN SatelliteCore.dbo.AlambresBonoCP b2 WITH (NOLOCK)
                        ON CAST(SUBSTRING(i2.NumeroDeParte, 10, 3) / 100.000 AS decimal(10,3)) + 0.01 = b2.Alambre_mm
                       AND IIF(SUBSTRING(it.NumeroDeParte, 18, 1) = 'B', 'SI', 'NO') = b2.Doble_Aguja
                 WHERE r.ITEM = it.Item AND r.ITEMCOMPONENTE LIKE 'ISTAG%' AND it.Item LIKE 'PS%'
                 ORDER BY CASE WHEN ISNULL(b.[Und_h_Teórica], b2.[Und_h_Teórica]) IS NULL THEN 1 ELSE 0 END) std
    WHERE ed.Estado <> 'E'
      AND ed.FechaEngaste >= @desde AND ed.FechaEngaste < DATEADD(DAY, 1, @hasta)
)
SELECT fecha,
       SUM(Cantidad)                                                     AS cantidad,
       COUNT(*)                                                          AS registros,
       COUNT(DISTINCT CodEngastador)                                     AS engastadores,
       SUM(CASE WHEN DATEPART(HOUR, FechaInicio) < 7 THEN Cantidad ELSE 0 END) AS cantidad_madrugada,
       SUM(CASE WHEN universo_pbi = 1 THEN Cantidad END)                 AS cantidad_pbi,
       CAST(SUM(minutos * und_h / 60.0) AS decimal(18,2))                AS cantidad_esperada,
       MAX(FechaRegistro)                                                AS ultimo_registro
FROM reg
GROUP BY fecha
ORDER BY fecha;
