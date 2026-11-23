/* =====================================================================================
   ops · FLUJO POR PROYECTO (MEX / EXP / NAC) Y ETAPA, POR DÍA · cantidad y personas
   Servidor 172.168.60.20 · SatelliteCore + PROD_UNILENE2 · SOLO LECTURA (NOLOCK) · Parámetros @desde, @hasta
   Proyecto = MISMA regla que la columna «Proyecto» de los reportes Excel de Satélite (validado 23/11 al 100 %):
     MEX = el pedido de la OF (EP_ProgramacionLote.PedidoNumero) está en TBDConfiguracion 86 'PEDIDO'
     EXP = OF que empieza con PE · NAC = el resto
   Etapas (mismas reglas que las pantallas / reportes de Satélite):
     PROGRAMADO    TBDDividirProgramacion (Estado A, FechaInicio)                      = query de Producción «programación»
     ENGASTE       TBMEngasteDigitador (Estado R, TipoProceso P, día 07:00–06:59 por FechaInicio, INNER JOIN del SP)
                   = Reporte Engaste Digitador (01/11 07:00 – 23/11 06:59: 1,851,871 = 1,851,871)
     ACONDICIONADO TBMAcondicionadoDigitador (Estado R, TipoProceso P, FechaProduccion, INNER JOIN del SP)
                   = Reporte Acondicionado Digitador (01/11 – 23/11: 1,963,850 = 1,963,850); incluye el ensachetado
     ENSACHETADO   el mismo digitador, solo Mesa 101 / 102 / 103 (es parte de ACONDICIONADO, no se suma aparte)
     ESTERILIZADO  carga de los ciclos (TBMEsterilizacionProgramacion) por HoraInicio  (= 13_esterilizacion_dia)
     SECADO        ProgramacionSecado / Det por FechaInicio (= 15_secado_dia)
   personas = personas distintas que registraron (engastador / sellador); sin nombres.
   Rendimiento: rangos de fecha abiertos en columnas sin funciones (usa índices), sin RTRIM en los JOIN,
   un LEFT JOIN a EP_ProgramacionLote (1 fila por lote) y a la lista 86 (1 fila por pedido) al final.
   ===================================================================================== */
-- <parametros>
DECLARE @desde date = '2026-11-01', @hasta date = '2026-11-22';
-- </parametros>
WITH x AS (
    SELECT CAST(dv.FechaInicio AS date) AS fecha, 'PROGRAMADO' AS etapa, dv.OrdenFabricacion AS of_,
           dv.Cantidad AS cantidad, CAST(NULL AS int) AS persona
    FROM SatelliteCore.dbo.TBDDividirProgramacion dv WITH (NOLOCK)
    WHERE dv.Estado = 'A' AND dv.Cantidad <> 0
      AND dv.FechaInicio >= @desde AND dv.FechaInicio < DATEADD(DAY, 1, @hasta)
    UNION ALL
    SELECT CAST(DATEADD(HOUR, -7, ed.FechaInicio) AS date), 'ENGASTE', ed.OrdenFabricacion, ed.Cantidad, ed.CodEngastador
    FROM SatelliteCore.dbo.TBMEngasteDigitador ed WITH (NOLOCK)
    JOIN PROD_UNILENE2.dbo.EP_ProgramacionLote pl0 WITH (NOLOCK) ON pl0.NumeroLote = ed.OrdenFabricacion
    JOIN PROD_UNILENE2.dbo.WH_ItemMast im WITH (NOLOCK) ON im.Item = pl0.Item
    JOIN PROD_UNILENE2.dbo.WH_ClaseFamilia cf WITH (NOLOCK) ON cf.Linea = im.Linea AND cf.Familia = im.Familia
    JOIN PROD_UNILENE2.dbo.WH_ClaseSubFamilia csf WITH (NOLOCK)
      ON csf.Linea = im.Linea AND csf.Familia = im.Familia AND csf.SubFamilia = im.SubFamilia
    WHERE ed.Estado = 'R' AND ed.TipoProceso = 'P'
      AND ed.FechaInicio >= DATEADD(HOUR, 7, CAST(@desde AS datetime)) AND ed.FechaInicio < DATEADD(HOUR, 31, CAST(@hasta AS datetime))
    UNION ALL
    SELECT a.FechaProduccion, e.etapa, a.OrdenFabricacion, a.Cantidad, a.CodigoSellador
    FROM SatelliteCore.dbo.TBMAcondicionadoDigitador a WITH (NOLOCK)
    JOIN PROD_UNILENE2.dbo.EP_ProgramacionLote plx WITH (NOLOCK) ON plx.NumeroLote = a.OrdenFabricacion
    JOIN PROD_UNILENE2.dbo.WH_ItemMast imx WITH (NOLOCK) ON imx.Item = plx.Item
    JOIN PROD_UNILENE2.dbo.WH_ClaseFamilia cfx WITH (NOLOCK) ON cfx.Linea = imx.Linea AND cfx.Familia = imx.Familia
    JOIN PROD_UNILENE2.dbo.WH_ClaseSubFamilia csfx WITH (NOLOCK)
      ON csfx.Linea = imx.Linea AND csfx.Familia = imx.Familia AND csfx.SubFamilia = imx.SubFamilia
    CROSS APPLY (SELECT CASE WHEN LTRIM(RTRIM(a.Mesa)) IN ('101', '102', '103') THEN 1 ELSE 0 END AS ensachetado) m
    -- cada registro de ensachetado sale dos veces: en ACONDICIONADO (total de Satélite) y en ENSACHETADO (detalle)
    CROSS APPLY (SELECT 'ACONDICIONADO' AS etapa UNION ALL SELECT 'ENSACHETADO' WHERE m.ensachetado = 1) e
    WHERE a.Estado = 'R' AND a.TipoProceso = 'P'
      AND a.FechaProduccion >= @desde AND a.FechaProduccion < DATEADD(DAY, 1, @hasta)
    UNION ALL
    SELECT CAST(M.HoraInicio AS date), 'ESTERILIZADO', A.OrdenFabricacion, A.Cantidad, CAST(NULL AS int)
    FROM SatelliteCore.dbo.TBMEsterilizacionProgramacion M WITH (NOLOCK)
    JOIN SatelliteCore.dbo.TBDEsterilizacionProgramacionDetalle D WITH (NOLOCK)
      ON D.IdEsterilizacion = M.IdEsterilizacion AND D.Estado IN ('PRO', 'EST', 'DET', 'FIN')
    JOIN SatelliteCore.dbo.TBMAcondicionadoDigitador A WITH (NOLOCK)
      ON A.Bandeja = D.IdContenedor AND A.Estado = 'R' AND A.IdEsterializacion = D.IdEsterilizacion
    WHERE M.Estado IN ('PRO', 'EST', 'DET', 'FIN') AND M.HoraInicio >= @desde AND M.HoraInicio < DATEADD(DAY, 1, @hasta)
    UNION ALL
    SELECT CAST(ISNULL(P.FechaInicio, P.FechaFin) AS date), 'SECADO', D.Lote, ISNULL(D.Cantidad, 0), CAST(NULL AS int)
    FROM SatelliteCore.dbo.ProgramacionSecado P WITH (NOLOCK)
    JOIN SatelliteCore.dbo.ProgramacionSecadoDet D WITH (NOLOCK) ON D.IdSecado = P.IdSecado
    WHERE ISNULL(P.EstadoSecado, '') <> 'ELI'
      AND ISNULL(P.FechaInicio, P.FechaFin) >= @desde AND ISNULL(P.FechaInicio, P.FechaFin) < DATEADD(DAY, 1, @hasta)
)
, y AS (
    SELECT x.*, CASE WHEN c86.ValorTexto1 IS NOT NULL THEN 'MEX' WHEN x.of_ LIKE 'PE%' THEN 'EXP' ELSE 'NAC' END AS proyecto
    FROM x
    LEFT JOIN PROD_UNILENE2.dbo.EP_ProgramacionLote pl WITH (NOLOCK)
           ON pl.CompaniaSocio = '01000000' AND pl.NumeroLote = x.of_
    LEFT JOIN SatelliteCore.dbo.TBDConfiguracion c86 WITH (NOLOCK)
           ON c86.IdConfiguracion = 86 AND c86.Grupo = 'PEDIDO' AND c86.ValorTexto1 = pl.PedidoNumero
)
-- proyecto TOT = todas las OF del día: sus personas son las DISTINTAS (una persona trabaja en varios proyectos)
SELECT fecha, etapa, ISNULL(proyecto, 'TOT') AS proyecto,
       SUM(cantidad)            AS cantidad,
       COUNT(DISTINCT persona)  AS personas,
       COUNT(DISTINCT of_)      AS ofs
FROM y
GROUP BY GROUPING SETS ((fecha, etapa, proyecto), (fecha, etapa))
ORDER BY fecha, etapa, proyecto;
