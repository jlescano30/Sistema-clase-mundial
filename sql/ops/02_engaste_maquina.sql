/* =====================================================================================
   ops · ENGASTE POR MÁQUINA (uso, disponibilidad, OEE)
   Servidor 172.168.60.20 · SatelliteCore + PROD_UNILENE2 · SOLO LECTURA · Parámetros @desde, @hasta (día de Satélite)
   Mismo día y filtros que 01_engaste_dia_turno.sql (SP de Satélite). Máquina normalizada a PREE-nn como LC_Engaste.
   KPI de LC_Engaste (página Máquinas), calculados en scm/ops.py con estas columnas:
     Uso           = Σ minutos (con máquina) / 60 / (máquinas del día × 9,1 h)
     Disponibilidad = máquinas usadas en el día / 36 (constante del informe; la Torre usa 45 máquinas: CONFIRMAR)
     OEE           = Eficiencia × Uso × (1 − Merma)
   ===================================================================================== */
-- <parametros>
DECLARE @desde date = '2026-11-02', @hasta date = '2026-11-07';
-- </parametros>
WITH reg AS (
    SELECT CAST(DATEADD(HOUR, -7, ed.FechaInicio) AS date)                          AS fecha,
           CASE WHEN DATEPART(HOUR, ed.FechaInicio) BETWEEN 7 AND 18 THEN 'DIA' ELSE 'NOCHE' END AS turno,
           m0.cruda AS maquina_cruda, mq.maquina, ed.Cantidad, ed.CodEngastador,
           DATEDIFF(MINUTE, ed.FechaInicio, ed.FechaFin) AS minutos, std.und_h
    FROM SatelliteCore.dbo.TBMEngasteDigitador ed WITH (NOLOCK)
    JOIN PROD_UNILENE2.dbo.EP_ProgramacionLote pl WITH (NOLOCK) ON pl.NumeroLote = ed.OrdenFabricacion
    JOIN PROD_UNILENE2.dbo.WH_ItemMast im WITH (NOLOCK)         ON im.Item = pl.Item
    JOIN PROD_UNILENE2.dbo.WH_ClaseFamilia cf WITH (NOLOCK)     ON cf.Linea = im.Linea AND cf.Familia = im.Familia
    JOIN PROD_UNILENE2.dbo.WH_ClaseSubFamilia csf WITH (NOLOCK) ON csf.Linea = im.Linea AND csf.Familia = im.Familia
                                                               AND csf.SubFamilia = im.SubFamilia
    CROSS APPLY (SELECT UPPER(LTRIM(RTRIM(ISNULL(ed.CodMaquinaEngaste, '')))) AS cruda) m0
    CROSS APPLY (SELECT CASE WHEN PATINDEX('%[0-9]%', m0.cruda) > 0
                             THEN SUBSTRING(m0.cruda, PATINDEX('%[0-9]%', m0.cruda), 10) END AS s) m1
    CROSS APPLY (SELECT TRY_CAST(LEFT(m1.s, PATINDEX('%[^0-9]%', m1.s + 'x') - 1) AS int) AS n) m2
    CROSS APPLY (SELECT CASE WHEN m0.cruda IN ('', 'SN', 'PORT1', 'PORT02') OR m0.cruda LIKE 'PREP%' THEN NULL
                             WHEN m0.cruda = 'PGEN-15' THEN 'PGEN-15'
                             WHEN LEN(m0.cruda) > 3 AND m0.cruda NOT LIKE '%[^0-9]%' THEN NULL
                             WHEN m2.n IS NULL OR m2.n = 0 THEN NULL
                             ELSE 'PREE-' + CASE WHEN m2.n < 10 THEN '0' ELSE '' END + CAST(m2.n AS varchar(5))
                        END AS maquina) mq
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
SELECT fecha, turno, maquina,
       SUM(Cantidad)                                          AS cantidad,
       COUNT(*)                                               AS registros,
       COUNT(DISTINCT CodEngastador)                          AS engastadores,
       SUM(minutos)                                           AS minutos,
       SUM(CASE WHEN und_h IS NOT NULL THEN Cantidad END)     AS cantidad_con_estandar,
       CAST(SUM(minutos * und_h / 60.0) AS decimal(18,2))     AS cantidad_esperada,
       MIN(maquina_cruda)                                     AS ejemplo_codigo_digitado
FROM reg
GROUP BY fecha, turno, maquina
ORDER BY fecha, turno, maquina;
