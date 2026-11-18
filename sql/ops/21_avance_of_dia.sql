/* =====================================================================================
   ops · AVANCE POR DÍA, ETAPA Y ORDEN DE FABRICACIÓN (para el combo México / nacional / exportación)
   Servidor 172.168.60.20 · SatelliteCore · SOLO LECTURA · Parámetros @desde, @hasta (día calendario)
   Mismas tablas y filtros que el «Hicimos» de cada área, pero por OF; la Torre cruza la OF con el UNIFICADO PCP
   (México / canal) y suma por segmento. La suma de todas las OF = el «Hicimos» total del área.
     ENGASTE        = 01_engaste_dia_turno.sql = SP usp_Satelite_ReporteEngasteDigitador 'P': Estado R, TipoProceso P,
                    día laborable FechaInicio − 7 h (07:00–06:59), OF con ítem y familia (INNER JOIN del SP)
     ACONDICIONADO  TBMAcondicionadoDigitador, Estado R, TipoProceso P, FechaProduccion, Cantidad (= pantalla Satélite, filtro Producción)
     ESTERILIZADO   unidades de los contenedores de los ciclos iniciados ese día (= 13_esterilizacion_dia.sql)
     SECADO         unidades de las bandejas de los ciclos de secado de ese día (= 15_secado_dia.sql)
   El PT (encajado) por OF ya sale de 14_entregado_almacen_lote.sql.
   cliente_id / tipo_ref (EP_ProgramacionLote del ERP): segmento de las OF nuevas que el PCP todavía no tiene.
   ===================================================================================== */
-- <parametros>
DECLARE @desde date = '2026-11-02', @hasta date = '2026-11-15';
-- </parametros>
WITH x AS (
SELECT CAST(DATEADD(HOUR, -7, ed.FechaInicio) AS date) AS fecha, 'ENGASTE' AS etapa, RTRIM(ed.OrdenFabricacion) AS orden_fabricacion,
       SUM(ed.Cantidad) AS cantidad
FROM SatelliteCore.dbo.TBMEngasteDigitador ed WITH (NOLOCK)
JOIN PROD_UNILENE2.dbo.EP_ProgramacionLote pl0 WITH (NOLOCK) ON pl0.NumeroLote = ed.OrdenFabricacion
JOIN PROD_UNILENE2.dbo.WH_ItemMast im WITH (NOLOCK) ON im.Item = pl0.Item
JOIN PROD_UNILENE2.dbo.WH_ClaseFamilia cf WITH (NOLOCK) ON cf.Linea = im.Linea AND cf.Familia = im.Familia
JOIN PROD_UNILENE2.dbo.WH_ClaseSubFamilia csf WITH (NOLOCK) ON csf.Linea = im.Linea AND csf.Familia = im.Familia AND csf.SubFamilia = im.SubFamilia
WHERE ed.Estado = 'R' AND ed.TipoProceso = 'P'
  AND ed.FechaInicio >= DATEADD(HOUR, 7, CAST(@desde AS datetime)) AND ed.FechaInicio < DATEADD(HOUR, 31, CAST(@hasta AS datetime))
GROUP BY CAST(DATEADD(HOUR, -7, ed.FechaInicio) AS date), RTRIM(ed.OrdenFabricacion)
UNION ALL
SELECT CAST(a.FechaProduccion AS date), 'ACONDICIONADO', RTRIM(a.OrdenFabricacion), SUM(a.Cantidad)
FROM SatelliteCore.dbo.TBMAcondicionadoDigitador a WITH (NOLOCK)
JOIN PROD_UNILENE2.dbo.EP_ProgramacionLote plx WITH (NOLOCK) ON plx.NumeroLote = a.OrdenFabricacion     -- INNER JOIN del SP de Satélite
JOIN PROD_UNILENE2.dbo.WH_ItemMast imx WITH (NOLOCK) ON imx.Item = plx.Item
JOIN PROD_UNILENE2.dbo.WH_ClaseFamilia cfx WITH (NOLOCK) ON cfx.Linea = imx.Linea AND cfx.Familia = imx.Familia
JOIN PROD_UNILENE2.dbo.WH_ClaseSubFamilia csfx WITH (NOLOCK) ON csfx.Linea = imx.Linea AND csfx.Familia = imx.Familia AND csfx.SubFamilia = imx.SubFamilia
WHERE a.Estado = 'R' AND a.TipoProceso = 'P' AND a.FechaProduccion >= @desde AND a.FechaProduccion < DATEADD(DAY, 1, @hasta)
GROUP BY CAST(a.FechaProduccion AS date), RTRIM(a.OrdenFabricacion)
UNION ALL
SELECT CAST(M.HoraInicio AS date), 'ESTERILIZADO', RTRIM(A.OrdenFabricacion), SUM(A.Cantidad)
FROM SatelliteCore.dbo.TBMEsterilizacionProgramacion M WITH (NOLOCK)
JOIN SatelliteCore.dbo.TBDEsterilizacionProgramacionDetalle D WITH (NOLOCK)
  ON D.IdEsterilizacion = M.IdEsterilizacion AND D.Estado IN ('PRO', 'EST', 'DET', 'FIN')
JOIN SatelliteCore.dbo.TBMAcondicionadoDigitador A WITH (NOLOCK)
  ON A.Bandeja = D.IdContenedor AND A.Estado = 'R' AND A.IdEsterializacion = D.IdEsterilizacion
WHERE M.Estado IN ('PRO', 'EST', 'DET', 'FIN') AND M.HoraInicio >= @desde AND M.HoraInicio < DATEADD(DAY, 1, @hasta)
GROUP BY CAST(M.HoraInicio AS date), RTRIM(A.OrdenFabricacion)
UNION ALL
SELECT CAST(ISNULL(P.FechaInicio, P.FechaFin) AS date), 'SECADO', RTRIM(D.Lote), SUM(ISNULL(D.Cantidad, 0))
FROM SatelliteCore.dbo.ProgramacionSecado P WITH (NOLOCK)
JOIN SatelliteCore.dbo.ProgramacionSecadoDet D WITH (NOLOCK) ON D.IdSecado = P.IdSecado
WHERE RTRIM(ISNULL(P.EstadoSecado, '')) <> 'ELI'
  AND ISNULL(P.FechaInicio, P.FechaFin) >= @desde AND ISNULL(P.FechaInicio, P.FechaFin) < DATEADD(DAY, 1, @hasta)
GROUP BY CAST(ISNULL(P.FechaInicio, P.FechaFin) AS date), RTRIM(D.Lote)
)
-- Segmento desde producción (ERP) para las OF que aún no están en el PCP: ReferenciaTipo EXP = exportación
-- (México incluido; la Torre separa México por el código de cliente), LIC / NOR / STP = nacional. Sin nombres.
SELECT x.fecha, x.etapa, x.orden_fabricacion, x.cantidad, pl.Cliente AS cliente_id, RTRIM(pl.ReferenciaTipo) AS tipo_ref
FROM x
LEFT JOIN PROD_UNILENE2.dbo.EP_ProgramacionLote pl WITH (NOLOCK)
  ON pl.CompaniaSocio = '01000000' AND pl.NumeroLote = x.orden_fabricacion;
