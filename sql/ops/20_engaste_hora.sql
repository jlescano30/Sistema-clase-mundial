/* =====================================================================================
   ops · ENGASTE POR HORA Y PLANTA (seguimiento en vivo del día)
   Servidor 172.168.60.20 · SatelliteCore · SOLO LECTURA · Parámetros @desde, @hasta (día de registro)
   Fuente en vivo: TBDEngasteAvances Estado I (lo registra el probador al probar cada avance; misma tabla que la pantalla
   «Engastes probados»). El digitador de engaste (TBMEngasteDigitador, cifra de Power BI) se carga horas después
   (los registros del 12/11 se digitaron el 13/11 03:00–05:00), por eso NO sirve para ver el día hora por hora.
   Planta y turno = área asignada ese día al engastador (TBMAsignacionArea, pantalla «Asignación de personal»):
     ENGASTE - NAPO 450 … = Planta 1 (dado redondo) · ENGASTE - NAPO 476 … = Planta 2 (dado cuadrado) ·
     ENGASTE - TURNO 2 NOCHE = noche · el resto (especialidad, líder, insertado) = otros.
   ===================================================================================== */
-- <parametros>
DECLARE @desde date = '2026-11-13', @hasta date = '2026-11-13';
-- </parametros>
WITH av AS (
    SELECT CAST(a.FechaHoraRegistro AS date) AS fecha, DATEPART(HOUR, a.FechaHoraRegistro) AS hora,
           a.Cantidad, b.Maquina, b.CodPersona
    FROM SatelliteCore.dbo.TBDEngasteAvances a WITH (NOLOCK)
    JOIN SatelliteCore.dbo.TBMEngaste b WITH (NOLOCK) ON b.Id = a.IdEngaste
    WHERE a.Estado = 'I' AND a.FechaHoraRegistro >= @desde AND a.FechaHoraRegistro < DATEADD(DAY, 1, @hasta)
)
SELECT av.fecha, av.hora,                    -- hora NULL = total del día del grupo (máquinas y personas distintas)
       gg.g                                      AS grupo,
       SUM(av.Cantidad)                          AS cantidad,
       COUNT(DISTINCT av.Maquina)                AS maquinas,
       COUNT(DISTINCT av.CodPersona)             AS engastadores,
       COUNT(*)                                  AS registros
FROM av
OUTER APPLY (SELECT TOP 1 c.NombreArea
             FROM SatelliteCore.dbo.TBMAsignacionArea s WITH (NOLOCK)
             JOIN SatelliteCore.dbo.TBMArea c WITH (NOLOCK) ON c.IdArea = s.IdArea
             WHERE s.IdEmpleado = av.CodPersona AND s.Estado <> 'I'
               AND s.FechaAsignacion >= av.fecha AND s.FechaAsignacion < DATEADD(DAY, 1, CAST(av.fecha AS datetime))
             ORDER BY s.FechaAsignacion DESC) ar
CROSS APPLY (SELECT CASE WHEN ar.NombreArea LIKE '%NOCHE%' THEN 'NOCHE'
                         WHEN ar.NombreArea LIKE 'ENGASTE%450%' THEN 'NAPO_450'
                         WHEN ar.NombreArea LIKE 'ENGASTE%476%' THEN 'NAPO_476'
                         ELSE 'OTROS' END AS g) gg
GROUP BY GROUPING SETS ((av.fecha, av.hora, gg.g), (av.fecha, gg.g))
ORDER BY av.fecha, av.hora, grupo;
