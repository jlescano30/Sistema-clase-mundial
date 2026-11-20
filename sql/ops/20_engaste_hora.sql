/* =====================================================================================
   ops · ENGASTE POR HORA, TURNO Y PLANTA (seguimiento en vivo)
   Servidor 172.168.60.20 · SatelliteCore · SOLO LECTURA · Parámetros @desde, @hasta (día de Satélite)
   Fuente en vivo: TBDEngasteAvances Estado I (lo registra el probador al probar cada avance; misma tabla que la pantalla
   «Engastes probados»). El digitador de engaste (TBMEngasteDigitador, cifra de Power BI) se carga horas después
   (los registros del 12/11 se digitaron el 13/11 03:00–05:00), por eso NO sirve para ver el día hora por hora.
   Turno = área asignada ese día al engastador (TBMAsignacionArea, pantalla «Asignación de personal»):
     T1 = ENGASTE - NAPO 450 … / ENGASTE - NAPO 476 … · T2 = ENGASTE - TURNO 2 NOCHE · OTROS = especialidad, líder, insertado.
   Planta: en T1 sale del área (Napo 450 = Planta 1, dado redondo · Napo 476 = Planta 2, dado cuadrado). El área de noche no
   dice la planta, así que en T2 sale de la MÁQUINA: cada máquina toma la planta donde más se usó de día en los últimos
   21 días (TBMEngaste.Maquina). Máquina que nunca se usó de día = Napo 450 (hoja Datos de 05.Engaste: de noche solo
   trabaja Napo 450). Especialidad / líder (turno 1) = planta de su máquina.
   Día = DÍA DE SATÉLITE (igual que el SP del Listado de engastes): de 07:00 a 06:59 del día siguiente
     fecha = CAST(DATEADD(HOUR, -7, FechaHoraRegistro) AS date) · hora = hora del reloj (0–23). Así el turno 1
     (07:00–18:59) y el turno 2 noche (19:00–06:59 del día siguiente) quedan en el MISMO día (cambio del 20/11/2026;
     antes el día era calendario 00:00–23:59 y la madrugada del T2 caía en el día siguiente).
   grupo = T1_NAPO_450 · T1_NAPO_476 · T2_NAPO_450 · T2_NAPO_476. hora NULL = total del día.
   ===================================================================================== */
-- <parametros>
DECLARE @desde date = '2026-11-13', @hasta date = '2026-11-13';
-- </parametros>
WITH base AS (
    SELECT CAST(DATEADD(HOUR, -7, a.FechaHoraRegistro) AS date) AS fecha, DATEPART(HOUR, a.FechaHoraRegistro) AS hora,
           a.Cantidad, b.Maquina, b.CodPersona
    FROM SatelliteCore.dbo.TBDEngasteAvances a WITH (NOLOCK)
    JOIN SatelliteCore.dbo.TBMEngaste b WITH (NOLOCK) ON b.Id = a.IdEngaste
    WHERE a.Estado = 'I' AND a.FechaHoraRegistro >= DATEADD(DAY, -21, CAST(@desde AS datetime))
      AND a.FechaHoraRegistro < DATEADD(HOUR, 31, CAST(@hasta AS datetime))   -- hasta 06:59 del día siguiente a @hasta
), conarea AS (
    SELECT x.*, ar.NombreArea
    FROM base x
    OUTER APPLY (SELECT TOP 1 c.NombreArea
                 FROM SatelliteCore.dbo.TBMAsignacionArea s WITH (NOLOCK)
                 JOIN SatelliteCore.dbo.TBMArea c WITH (NOLOCK) ON c.IdArea = s.IdArea
                 WHERE s.IdEmpleado = x.CodPersona AND s.Estado <> 'I'
                   AND s.FechaAsignacion >= x.fecha AND s.FechaAsignacion < DATEADD(DAY, 1, CAST(x.fecha AS datetime))
                 ORDER BY s.FechaAsignacion DESC) ar
), mapa AS (   -- planta de cada máquina según su uso de día
    SELECT Maquina,
           CASE WHEN SUM(CASE WHEN NombreArea LIKE 'ENGASTE%476%' THEN 1 ELSE 0 END)
                   > SUM(CASE WHEN NombreArea LIKE 'ENGASTE%450%' THEN 1 ELSE 0 END) THEN 'NAPO_476' ELSE 'NAPO_450' END AS planta
    FROM conarea
    WHERE NombreArea NOT LIKE '%NOCHE%' AND (NombreArea LIKE 'ENGASTE%450%' OR NombreArea LIKE 'ENGASTE%476%')
    GROUP BY Maquina
), av AS (
    SELECT c.fecha, c.hora, c.Cantidad, c.Maquina, c.CodPersona,
           CASE WHEN c.NombreArea LIKE '%NOCHE%' THEN 'T2_' + ISNULL(CAST(m.planta AS varchar(20)), 'NAPO_450')
                WHEN c.NombreArea LIKE 'ENGASTE%450%' THEN 'T1_NAPO_450'
                WHEN c.NombreArea LIKE 'ENGASTE%476%' THEN 'T1_NAPO_476'
                ELSE 'T1_' + ISNULL(CAST(m.planta AS varchar(20)), 'NAPO_450') END AS grupo   -- especialidad / líder: planta de la máquina
    FROM conarea c
    LEFT JOIN mapa m ON m.Maquina = c.Maquina
    WHERE c.fecha >= @desde AND c.fecha <= @hasta
)
SELECT fecha, hora, grupo,
       SUM(Cantidad)               AS cantidad,
       COUNT(DISTINCT Maquina)     AS maquinas,
       COUNT(DISTINCT CodPersona)  AS engastadores,
       COUNT(*)                    AS registros
FROM av
GROUP BY GROUPING SETS ((fecha, hora, grupo), (fecha, grupo))
ORDER BY fecha, hora, grupo;
