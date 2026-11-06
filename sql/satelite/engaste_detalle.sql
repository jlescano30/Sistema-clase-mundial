/* Lectura de detalle que hace scm/satelite.py (parámetros: fecha inicio, fecha fin).
   Mismo corte que el SP usp_Satelite_ReporteEngasteDigitador: el día de Satélite va de 07:00 a 06:59. */
SELECT ed.CodigoEngaste, LTRIM(RTRIM(ed.OrdenFabricacion)) OrdenFabricacion,
       CAST(DATEADD(HOUR, -7, ed.FechaInicio) AS DATE) FechaEngaste, ed.FechaInicio, ed.FechaFin,
       ed.CodEngastador, ed.CodMaquinaEngaste, ed.CodProbador, ed.CodMaquinaProbado, ed.Cantidad,
       LTRIM(RTRIM(ed.TipoProceso)) TipoProceso
FROM dbo.TBMEngasteDigitador ed WITH (NOLOCK)
WHERE ed.Estado = 'R' AND CAST(DATEADD(HOUR, -7, ed.FechaInicio) AS DATE) BETWEEN @FechaInicio AND @FechaFin;
