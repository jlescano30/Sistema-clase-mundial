/* =====================================================================================
   ops · COLA DE ESTERILIZACIÓN (acondicionado listo, aún no recogido para esterilizar) — foto al momento
   Servidor 172.168.60.20 · SatelliteCore · SOLO LECTURA · @desde / @hasta no se usan (foto actual)
   Pantalla Satélite: Esterilizado > 1 Recoger = SP dbo.usp_Esterilizacion_Recoger_ListarDisponibles (@Tipo TODOS)
   Misma lógica sin tabla temporal: digitador Estado R, sin ciclo (IdEsterializacion NULL), contenedor dd-XX...,
   sin recojo vigente (TBMRecojoProducto REC/PRO/EST/DET/FIN) y tipo de contenedor configurado (BOLSA / BANDEJA).
   Una fila del SP = contenedor + fecha de acondicionado.
   ===================================================================================== */
-- <parametros>
DECLARE @desde date = '2026-11-02', @hasta date = '2026-11-10';
-- </parametros>
WITH disp AS (
    SELECT A.Bandeja, CONVERT(date, A.FechaProduccion) AS fecha_acond, A.Cantidad, C.ValorTexto3 AS tipo
    FROM SatelliteCore.dbo.TBMAcondicionadoDigitador A WITH (NOLOCK)
    JOIN SatelliteCore.dbo.TBDConfiguracion C WITH (NOLOCK)
      ON C.IdConfiguracion = 80 AND C.Grupo = 'CONFIGURACION_CONTENEDOR_ACONDICIONADO_ESTERILIZACION'
     AND C.Estado = 'A' AND C.ValorTexto1 = SUBSTRING(A.Bandeja, 4, 2)
    WHERE A.Estado = 'R' AND A.IdEsterializacion IS NULL
      AND A.Bandeja IS NOT NULL AND A.Bandeja <> '' AND A.FechaProduccion IS NOT NULL
      AND A.Bandeja LIKE '[0-9][0-9]-[A-Za-z][A-Za-z]%'
      AND NOT EXISTS (SELECT 1 FROM SatelliteCore.dbo.TBMRecojoProducto R WITH (NOLOCK)
                      WHERE R.Contenedor = A.Bandeja
                        AND CONVERT(date, R.FechaAcondicionado) = CONVERT(date, A.FechaProduccion)
                        AND R.Estado IN ('REC', 'PRO', 'EST', 'DET', 'FIN'))
)
SELECT tipo,
       COUNT(DISTINCT Bandeja + '|' + CONVERT(varchar(10), fecha_acond, 120)) AS contenedores,
       SUM(Cantidad)                                                          AS cantidad,
       MIN(fecha_acond)                                                       AS desde_acond
FROM disp
GROUP BY tipo
ORDER BY tipo;
