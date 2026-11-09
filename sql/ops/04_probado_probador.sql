/* =====================================================================================
   ops · PROBADO POR PROBADOR (solo códigos)
   Servidor 172.168.60.20 · SatelliteCore + PROD_UNILENE2 · SOLO LECTURA · Parámetros @desde, @hasta (día de Satélite)
   En Satélite cada registro de engaste lleva quién lo probó (CodProbador) y en qué máquina (CodMaquinaProbado):
   la cantidad probada = la cantidad engastada del registro. Mismo día y filtros que el SP de Satélite.
   ===================================================================================== */
-- <parametros>
DECLARE @desde date = '2026-11-02', @hasta date = '2026-11-07';
-- </parametros>
SELECT CAST(DATEADD(HOUR, -7, ed.FechaInicio) AS date)                                AS fecha,
       CASE WHEN DATEPART(HOUR, ed.FechaInicio) BETWEEN 7 AND 18 THEN 'DIA' ELSE 'NOCHE' END AS turno,
       CAST(ed.CodProbador AS varchar(20))                                              AS cod_probador,
       UPPER(LTRIM(RTRIM(ISNULL(ed.CodMaquinaProbado, ''))))                            AS maquina_probado,
       SUM(ed.Cantidad)                                                                 AS cantidad_probada,
       COUNT(*)                                                                         AS registros,
       COUNT(DISTINCT ed.CodEngastador)                                                 AS engastadores_atendidos,
       MAX(ed.FechaRegistro)                                                            AS ultimo_registro
FROM SatelliteCore.dbo.TBMEngasteDigitador ed WITH (NOLOCK)
JOIN PROD_UNILENE2.dbo.EP_ProgramacionLote pl WITH (NOLOCK) ON pl.NumeroLote = ed.OrdenFabricacion
JOIN PROD_UNILENE2.dbo.WH_ItemMast im WITH (NOLOCK)         ON im.Item = pl.Item
JOIN PROD_UNILENE2.dbo.WH_ClaseFamilia cf WITH (NOLOCK)     ON cf.Linea = im.Linea AND cf.Familia = im.Familia
JOIN PROD_UNILENE2.dbo.WH_ClaseSubFamilia csf WITH (NOLOCK) ON csf.Linea = im.Linea AND csf.Familia = im.Familia
                                                           AND csf.SubFamilia = im.SubFamilia
WHERE ed.Estado = 'R'
  AND ed.FechaInicio >= DATEADD(HOUR, 7, CAST(@desde AS datetime))
  AND ed.FechaInicio <  DATEADD(HOUR, 31, CAST(@hasta AS datetime))
GROUP BY CAST(DATEADD(HOUR, -7, ed.FechaInicio) AS date),
         CASE WHEN DATEPART(HOUR, ed.FechaInicio) BETWEEN 7 AND 18 THEN 'DIA' ELSE 'NOCHE' END,
         CAST(ed.CodProbador AS varchar(20)), UPPER(LTRIM(RTRIM(ISNULL(ed.CodMaquinaProbado, ''))))
ORDER BY fecha, turno, cantidad_probada DESC;
