/* =====================================================================================
   ops · ESTERILIZACIÓN (ETO) POR DÍA
   Servidor 172.168.60.20 · SatelliteCore · SOLO LECTURA · Parámetros @desde, @hasta (día calendario de HoraInicio)
   Origen: programación de esterilización de Satélite (la única tabla de esterilizado que existe).
     TBMEsterilizacionProgramacion         = un ciclo por esterilizador (idMaquina), HoraInicio/HoraFin, Estado
     TBDEsterilizacionProgramacionDetalle  = contenedores (IdContenedor) que entraron en el ciclo
   Estados: EST = en esterilización/registrado · FIN = finalizado · DET = detenido · ELI = eliminado (se excluye).
   OJO: no registra UNIDADES de sutura (ni OF/lote), solo ciclos y contenedores. Para unidades, el líder registra en /pcp.
   ===================================================================================== */
-- <parametros>
DECLARE @desde date = '2026-11-02', @hasta date = '2026-11-08';
-- </parametros>
WITH c AS (
    SELECT p.IdEsterilizacion, p.idMaquina, p.HoraInicio, p.HoraFin, p.Estado,
           CAST(p.HoraInicio AS date) AS fecha,
           DATEDIFF(MINUTE, p.HoraInicio, ISNULL(p.HoraFin, p.HoraInicio)) / 60.0 AS horas,
           (SELECT COUNT(*) FROM SatelliteCore.dbo.TBDEsterilizacionProgramacionDetalle d WITH (NOLOCK)
             WHERE d.IdEsterilizacion = p.IdEsterilizacion AND ISNULL(d.Estado, '') <> 'ELI') AS contenedores
    FROM SatelliteCore.dbo.TBMEsterilizacionProgramacion p WITH (NOLOCK)
    WHERE p.HoraInicio >= @desde AND p.HoraInicio < DATEADD(DAY, 1, @hasta)
      AND ISNULL(p.Estado, '') <> 'ELI'
)
SELECT fecha,
       COUNT(*)                                        AS ciclos,
       COUNT(DISTINCT idMaquina)                       AS esterilizadores,
       SUM(contenedores)                               AS contenedores,
       CAST(SUM(horas) AS decimal(10,1))               AS horas_ciclo,
       SUM(CASE WHEN Estado = 'DET' THEN 1 ELSE 0 END) AS ciclos_detenidos
FROM c
GROUP BY fecha
ORDER BY fecha;
