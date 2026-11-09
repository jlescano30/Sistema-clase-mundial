/* =====================================================================================
   ops · OPERARIOS DE ENGASTE POR DÍA (solo CÓDIGOS de persona; sin nombres)
   Servidor 172.168.60.20 · SatelliteCore + PROD_UNILENE2 · SOLO LECTURA · Parámetros @desde, @hasta (día de Satélite)
   Una fila por día · turno · engastador (CodEngastador = PersonaMast.Persona). Mismo día y filtros que el SP de Satélite.
   Sirve para: engastadores con registro, und/persona·día, eficiencia por persona (Σcant_std / Σesperada) y bono.
   Ojo: «Operarios en Engaste» de Capacidad PCP NO sale de aquí: es la ASISTENCIA (08_asistencia_area.sql, centro 4).
   ===================================================================================== */
-- <parametros>
DECLARE @desde date = '2026-11-02', @hasta date = '2026-11-07';
-- </parametros>
WITH reg AS (
    SELECT CAST(DATEADD(HOUR, -7, ed.FechaInicio) AS date)                          AS fecha,
           CASE WHEN DATEPART(HOUR, ed.FechaInicio) BETWEEN 7 AND 18 THEN 'DIA' ELSE 'NOCHE' END AS turno,
           CAST(ed.CodEngastador AS varchar(20)) AS cod_engastador, ed.Cantidad, ed.OrdenFabricacion,
           DATEDIFF(MINUTE, ed.FechaInicio, ed.FechaFin) AS minutos, std.und_h, ed.FechaInicio, ed.FechaFin
    FROM SatelliteCore.dbo.TBMEngasteDigitador ed WITH (NOLOCK)
    JOIN PROD_UNILENE2.dbo.EP_ProgramacionLote pl WITH (NOLOCK) ON pl.NumeroLote = ed.OrdenFabricacion
    JOIN PROD_UNILENE2.dbo.WH_ItemMast im WITH (NOLOCK)         ON im.Item = pl.Item
    JOIN PROD_UNILENE2.dbo.WH_ClaseFamilia cf WITH (NOLOCK)     ON cf.Linea = im.Linea AND cf.Familia = im.Familia
    JOIN PROD_UNILENE2.dbo.WH_ClaseSubFamilia csf WITH (NOLOCK) ON csf.Linea = im.Linea AND csf.Familia = im.Familia
                                                               AND csf.SubFamilia = im.SubFamilia
    OUTER APPLY (SELECT TOP 1 ISNULL(b.[Und_h_Teórica], b2.[Und_h_Teórica]) AS und_h
                 FROM PROD_UNILENE2.dbo.EP_ITEMCOMPONENTE r WITH (NOLOCK)
                 JOIN PROD_UNILENE2.dbo.WH_ItemMast i2 WITH (NOLOCK) ON i2.Item = r.ITEMCOMPONENTE
                 LEFT JOIN SatelliteCore.dbo.AlambresBonoCP b WITH (NOLOCK)
                        ON CAST(SUBSTRING(i2.NumeroDeParte, 10, 3) / 100.000 AS decimal(10,3)) = b.Alambre_mm
                       AND IIF(SUBSTRING(im.NumeroDeParte, 18, 1) = 'B', 'SI', 'NO') = b.Doble_Aguja
                 LEFT JOIN SatelliteCore.dbo.AlambresBonoCP b2 WITH (NOLOCK)
                        ON CAST(SUBSTRING(i2.NumeroDeParte, 10, 3) / 100.000 AS decimal(10,3)) + 0.01 = b2.Alambre_mm
                       AND IIF(SUBSTRING(im.NumeroDeParte, 18, 1) = 'B', 'SI', 'NO') = b2.Doble_Aguja
                 WHERE r.ITEM = im.Item AND r.ITEMCOMPONENTE LIKE 'ISTAG%' AND im.Item LIKE 'PS%'
                 ORDER BY CASE WHEN ISNULL(b.[Und_h_Teórica], b2.[Und_h_Teórica]) IS NULL THEN 1 ELSE 0 END) std
    WHERE ed.Estado = 'R'
      AND ed.FechaInicio >= DATEADD(HOUR, 7, CAST(@desde AS datetime))
      AND ed.FechaInicio <  DATEADD(HOUR, 31, CAST(@hasta AS datetime))
)
SELECT fecha, turno, cod_engastador,
       SUM(Cantidad)                                          AS cantidad,
       COUNT(*)                                               AS registros,
       COUNT(DISTINCT OrdenFabricacion)                       AS ordenes,
       SUM(minutos)                                           AS minutos,
       SUM(CASE WHEN und_h IS NOT NULL THEN Cantidad END)     AS cantidad_con_estandar,
       CAST(SUM(minutos * und_h / 60.0) AS decimal(18,2))     AS cantidad_esperada,
       MIN(FechaInicio)                                       AS primer_inicio,
       MAX(FechaFin)                                          AS ultimo_fin
FROM reg
GROUP BY fecha, turno, cod_engastador
ORDER BY fecha, turno, cantidad DESC;
