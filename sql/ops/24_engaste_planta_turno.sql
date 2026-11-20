/* =====================================================================================
   ops · ENGASTE POR DÍA, PLANTA Y TURNO (Directorio: P1 turno 1 · P2 turno 1 · turno 2 noche)
   Servidor 172.168.60.20 · SatelliteCore + PROD_UNILENE2 · SOLO LECTURA · Parámetros @desde, @hasta (día de Satélite)

   Mismo universo que 01_engaste_dia_turno.sql (= SP usp_Satelite_ReporteEngasteDigitador 'P', pantalla «Listado de
   engastes»): día 07:00–06:59, Estado R, TipoProceso P y la OF con ítem / familia / subfamilia (INNER JOIN del SP).
   La suma de los grupos de un día = el Hicimos de engaste de la Torre (01_engaste_dia_turno), sin perder unidades.
   Grupo:
     T2     = turno NOCHE (inicio 19:00–06:59), como el turno del SP.
     P2_T1  = turno DÍA y el engastador está asignado ese día a un área NAPO 476 (Planta 2, dado cuadrado).
     P1_T1  = turno DÍA y área NAPO 450 (Planta 1, dado redondo). Especialidad / líder / sin asignación: planta de la
              máquina (donde más se usó de día en el periodo); si la máquina no se reconoce, Planta 1.
   Asignación = TBMAsignacionArea (pantalla «Asignación de personal»), Estado <> 'I'.
   engastadores = personas distintas con registro en el digitador · maquinas = PREE-nn distintas (limpieza de LC_Engaste).
   Sin nombres: solo conteos.
   ===================================================================================== */
-- <parametros>
DECLARE @desde date = '2026-11-02', @hasta date = '2026-11-19';
-- </parametros>
WITH reg AS (
    SELECT CAST(DATEADD(HOUR, -7, ed.FechaInicio) AS date)                          AS fecha,
           CASE WHEN DATEPART(HOUR, ed.FechaInicio) BETWEEN 7 AND 18 THEN 'DIA' ELSE 'NOCHE' END AS turno,
           ed.Cantidad, ed.CodEngastador, mq.maquina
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
    WHERE ed.Estado = 'R' AND ed.TipoProceso = 'P'
      AND ed.FechaInicio >= DATEADD(HOUR, 7, CAST(@desde AS datetime))
      AND ed.FechaInicio <  DATEADD(HOUR, 31, CAST(@hasta AS datetime))
), conarea AS (
    SELECT r.*, ar.NombreArea
    FROM reg r
    OUTER APPLY (SELECT TOP 1 c.NombreArea
                 FROM SatelliteCore.dbo.TBMAsignacionArea s WITH (NOLOCK)
                 JOIN SatelliteCore.dbo.TBMArea c WITH (NOLOCK) ON c.IdArea = s.IdArea
                 WHERE s.IdEmpleado = r.CodEngastador AND s.Estado <> 'I'
                   AND s.FechaAsignacion >= r.fecha AND s.FechaAsignacion < DATEADD(DAY, 1, CAST(r.fecha AS datetime))
                 ORDER BY s.FechaAsignacion DESC) ar
), mapa AS (   -- planta de cada máquina según su uso de día en el periodo
    SELECT maquina,
           CASE WHEN SUM(CASE WHEN NombreArea LIKE '%476%' THEN 1 ELSE 0 END)
                   > SUM(CASE WHEN NombreArea LIKE '%450%' THEN 1 ELSE 0 END) THEN 'P2' ELSE 'P1' END AS planta
    FROM conarea
    WHERE turno = 'DIA' AND maquina IS NOT NULL AND (NombreArea LIKE '%450%' OR NombreArea LIKE '%476%')
    GROUP BY maquina
), g AS (
    SELECT c.fecha, c.Cantidad, c.CodEngastador, c.maquina,
           CASE WHEN c.turno = 'NOCHE' THEN 'T2'
                WHEN c.NombreArea LIKE '%476%' THEN 'P2_T1'
                WHEN c.NombreArea LIKE '%450%' THEN 'P1_T1'
                ELSE ISNULL(m.planta, 'P1') + '_T1' END AS grupo
    FROM conarea c
    LEFT JOIN mapa m ON m.maquina = c.maquina
)
SELECT fecha, grupo,
       SUM(Cantidad)                  AS cantidad,
       COUNT(DISTINCT CodEngastador)  AS engastadores,
       COUNT(DISTINCT maquina)        AS maquinas,
       COUNT(*)                       AS registros
FROM g
GROUP BY fecha, grupo
ORDER BY fecha, grupo;
