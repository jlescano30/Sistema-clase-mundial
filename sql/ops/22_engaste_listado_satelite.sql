/* =====================================================================================
   ops · ENGASTE COMO LO MUESTRA EL «LISTADO DE ENGASTES» DE SATÉLITE (columna de cuadre)
   Servidor 172.168.60.20 (ERPBD\SQLSERVER) · SatelliteCore + PROD_UNILENE2 · SOLO LECTURA
   Parámetros: @desde, @hasta (DATE)

   La pantalla y el «Exportar Excel» del Listado de engastes filtran por FechaEngaste = la fecha que TECLEA el
   digitador. La Torre (01_engaste_dia_turno.sql = SP usp_Satelite_ReporteEngasteDigitador 'P') usa el día laborable
   de FechaInicio: de 07:00 a 06:59. El turno noche que empieza después de las 00:00 suele teclearse con la fecha
   siguiente, así que el Listado lo muestra un día después que la Torre.
   Ejemplo 17/11/2026: Listado 114,382 (310 registros) = Torre 102,384
                       + 13,201 (35 registros del turno noche del 16/11, de 00:00 a 06:55, tecleados 17/11)
                       − 1,203 (4 registros que empezaron el 18/11 a las 06:50–06:55, tecleados 18/11).
   El total de un rango largo es el mismo; solo cambia el día en que cae el turno noche.
   Mismos filtros que el SP: Estado R, TipoProceso P e INNER JOIN de la OF con el ERP.
   ===================================================================================== */
-- <parametros>
DECLARE @desde date = '2026-11-02', @hasta date = '2026-11-07';
-- </parametros>
SELECT ed.FechaEngaste    AS fecha_tecleada,
       COUNT(*)           AS registros,
       SUM(ed.Cantidad)   AS cantidad
FROM SatelliteCore.dbo.TBMEngasteDigitador ed WITH (NOLOCK)
JOIN PROD_UNILENE2.dbo.EP_ProgramacionLote pl WITH (NOLOCK) ON pl.NumeroLote = ed.OrdenFabricacion
JOIN PROD_UNILENE2.dbo.WH_ItemMast im WITH (NOLOCK)         ON im.Item = pl.Item
JOIN PROD_UNILENE2.dbo.WH_ClaseFamilia cf WITH (NOLOCK)     ON cf.Linea = im.Linea AND cf.Familia = im.Familia
JOIN PROD_UNILENE2.dbo.WH_ClaseSubFamilia csf WITH (NOLOCK) ON csf.Linea = im.Linea AND csf.Familia = im.Familia
                                                           AND csf.SubFamilia = im.SubFamilia
WHERE ed.Estado = 'R' AND ed.TipoProceso = 'P'
  AND ed.FechaEngaste BETWEEN @desde AND @hasta
GROUP BY ed.FechaEngaste
ORDER BY ed.FechaEngaste;
