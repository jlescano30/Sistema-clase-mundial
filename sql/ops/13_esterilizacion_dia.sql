/* =====================================================================================
   ops · ESTERILIZACIÓN (ETO) POR DÍA — ciclos, contenedores y UNIDADES
   Servidor 172.168.60.20 · SatelliteCore · SOLO LECTURA · Parámetros @desde, @hasta (día de HoraInicio)
   Pantalla Satélite: Producción > Esterilizado (listadoEsterilizacion) = SP dbo.usp_Esterilizacion_Esterilizacion_Listar
     Cantidad = Σ TBMAcondicionadoDigitador.Cantidad (Estado R) de los contenedores (bolsas / bandejas) del ciclo
     Estados válidos PRO (lista para ejecutar), EST (en esterilización), DET (detenida), FIN (finalizada); ELI se excluye.
   Diferencia con el SP: el SP cruza el contenedor solo por código (p. ej. 10-SA1, que se repite cada mes el día 10);
   aquí además se exige A.IdEsterializacion = ciclo (como SecadoPendiente_List) para no sumar bolsas de otro mes.
   Día = fecha de HoraInicio del ciclo.
   ===================================================================================== */
-- <parametros>
DECLARE @desde date = '2026-11-02', @hasta date = '2026-11-10';
-- </parametros>
WITH ciclo AS (
    SELECT M.IdEsterilizacion, M.IdMaquina, M.Estado, CAST(M.HoraInicio AS date) AS fecha,
           DATEDIFF(MINUTE, M.HoraInicio, ISNULL(M.HoraFin, M.HoraInicio)) / 60.0 AS horas
    FROM SatelliteCore.dbo.TBMEsterilizacionProgramacion M WITH (NOLOCK)
    WHERE M.Estado IN ('PRO', 'EST', 'DET', 'FIN')
      AND M.HoraInicio >= @desde AND M.HoraInicio < DATEADD(DAY, 1, @hasta)
), carga AS (
    SELECT D.IdEsterilizacion, COUNT(DISTINCT D.IdContenedor) AS contenedores,
           SUM(A.Cantidad) AS cantidad, COUNT(DISTINCT A.OrdenFabricacion) AS lotes
    FROM SatelliteCore.dbo.TBDEsterilizacionProgramacionDetalle D WITH (NOLOCK)
    JOIN ciclo c ON c.IdEsterilizacion = D.IdEsterilizacion
    LEFT JOIN SatelliteCore.dbo.TBMAcondicionadoDigitador A WITH (NOLOCK)
           ON A.Bandeja = D.IdContenedor AND A.Estado = 'R' AND A.IdEsterializacion = D.IdEsterilizacion
    WHERE D.Estado IN ('PRO', 'EST', 'DET', 'FIN')
    GROUP BY D.IdEsterilizacion
)
SELECT c.fecha,
       COUNT(*)                                          AS ciclos,
       COUNT(DISTINCT c.IdMaquina)                       AS esterilizadores,
       SUM(ISNULL(k.contenedores, 0))                    AS contenedores,
       SUM(ISNULL(k.cantidad, 0))                        AS cantidad,
       SUM(ISNULL(k.lotes, 0))                           AS lotes,
       CAST(SUM(c.horas) AS decimal(10,1))               AS horas_ciclo,
       SUM(CASE WHEN c.Estado = 'DET' THEN 1 ELSE 0 END) AS ciclos_detenidos,
       SUM(CASE WHEN c.Estado = 'FIN' THEN 1 ELSE 0 END) AS ciclos_finalizados
FROM ciclo c
LEFT JOIN carga k ON k.IdEsterilizacion = c.IdEsterilizacion
GROUP BY c.fecha
ORDER BY c.fecha;
