/* =====================================================================================
   ops · ENGASTE POR DÍA Y TURNO (seguimiento operativo en vivo)
   Servidor 172.168.60.20 (ERPBD\SQLSERVER) · lee SatelliteCore + PROD_UNILENE2 · SOLO LECTURA
   Parámetros: @desde, @hasta (DATE, día de Satélite)

   = HICIMOS DE ENGASTE DE LA TORRE. Regla = SP oficial dbo.usp_Satelite_ReporteEngasteDigitador con @TipoProceso = 'P'
   (pantalla Satélite «Listado de engastes», corregida el 18/11/2026); se replica en SELECT, la Torre nunca ejecuta el SP:
     día = CAST(DATEADD(HOUR, -7, FechaInicio) AS DATE)  -> el día va de 07:00 a 06:59 del día siguiente
     Estado = 'R', TipoProceso = 'P' (Producción) y la OF debe existir en EP_ProgramacionLote + WH_ItemMast +
     familia/subfamilia (INNER JOIN del SP). Para reproducir el día D en Satélite: desde D 07:00 hasta D+1 06:59.
   Turno: DIA = inicio 07:00–18:59 · NOCHE = inicio 19:00–06:59 (la madrugada pertenece al día anterior)
   Eficiencia Power BI (LC_Engaste[Eficiencia] = DIVIDE([Engastes], SUM(Engaste[TiempoMin]))) =
     Σ cantidad_pbi / Σ cantidad_esperada  -> cantidad_pbi = unidades de ítems PS% con componente ISTAG (universo del .pbix),
     cantidad_esperada = minutos × und/h teórica (AlambresBonoCP) / 60.
   Nunca promediar eficiencias.
   Origen Power BI: LC_Engaste[Engaste] (estándar und/h) + SP de Satélite (día y filtros).
   ===================================================================================== */
-- <parametros>
DECLARE @desde date = '2026-11-02', @hasta date = '2026-11-07';
-- </parametros>
WITH reg AS (
    SELECT CAST(DATEADD(HOUR, -7, ed.FechaInicio) AS date)                          AS fecha,
           CASE WHEN DATEPART(HOUR, ed.FechaInicio) BETWEEN 7 AND 18 THEN 'DIA' ELSE 'NOCHE' END AS turno,
           ed.Cantidad, ed.CodEngastador, ed.CodProbador, mq.maquina,
           DATEDIFF(MINUTE, ed.FechaInicio, ed.FechaFin)                              AS minutos,
           std.und_h, std.universo_pbi, ed.FechaRegistro
    FROM SatelliteCore.dbo.TBMEngasteDigitador ed WITH (NOLOCK)
    JOIN PROD_UNILENE2.dbo.EP_ProgramacionLote pl WITH (NOLOCK) ON pl.NumeroLote = ed.OrdenFabricacion
    JOIN PROD_UNILENE2.dbo.WH_ItemMast im WITH (NOLOCK)         ON im.Item = pl.Item
    JOIN PROD_UNILENE2.dbo.WH_ClaseFamilia cf WITH (NOLOCK)     ON cf.Linea = im.Linea AND cf.Familia = im.Familia
    JOIN PROD_UNILENE2.dbo.WH_ClaseSubFamilia csf WITH (NOLOCK) ON csf.Linea = im.Linea AND csf.Familia = im.Familia
                                                               AND csf.SubFamilia = im.SubFamilia
    -- máquina normalizada a PREE-nn (misma limpieza que LC_Engaste: SN / PREP / PORT / código de persona -> NULL)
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
    -- und/h teórica por alambre y simple/doble aguja (TOP 1: no duplica si el ítem tiene más de un ISTAG)
    OUTER APPLY (SELECT TOP 1 ISNULL(b.[Und_h_Teórica], b2.[Und_h_Teórica]) AS und_h, 1 AS universo_pbi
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
    WHERE ed.Estado = 'R' AND ed.TipoProceso = 'P'
      AND ed.FechaInicio >= DATEADD(HOUR, 7, CAST(@desde AS datetime))      -- sargable: 07:00 de @desde
      AND ed.FechaInicio <  DATEADD(HOUR, 31, CAST(@hasta AS datetime))     -- hasta 06:59 del día siguiente a @hasta
)
SELECT fecha, turno,
       SUM(Cantidad)                                          AS cantidad,
       COUNT(*)                                               AS registros,
       COUNT(DISTINCT CodEngastador)                          AS engastadores,
       COUNT(DISTINCT CodProbador)                            AS probadores,
       COUNT(DISTINCT maquina)                                AS maquinas,
       SUM(minutos)                                           AS minutos,
       SUM(CASE WHEN und_h IS NOT NULL THEN Cantidad END)     AS cantidad_con_estandar,
       SUM(CASE WHEN universo_pbi = 1 THEN Cantidad END)      AS cantidad_pbi,          -- ítem PS% con ISTAG = [Engastes] de LC_Engaste
       CAST(SUM(minutos * und_h / 60.0) AS decimal(18,2))     AS cantidad_esperada,
       MAX(FechaRegistro)                                     AS ultimo_registro
FROM reg
GROUP BY fecha, turno
ORDER BY fecha, turno;
