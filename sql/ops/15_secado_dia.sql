/* =====================================================================================
   ops · SECADO POR DÍA — ciclos, bandejas y UNIDADES
   Servidor 172.168.60.20 · SatelliteCore · SOLO LECTURA · Parámetros @desde, @hasta (día de FechaInicio)
   Pantalla Satélite: Producción > Secado (programación / reporte) = SP dbo.usp_Secado_Reporte (primer resultado)
     ProgramacionSecado (un ciclo por máquina) + ProgramacionSecadoDet (bandejas: Lote, ITEM, Cantidad)
     Día = ISNULL(FechaInicio, FechaFin), igual que el filtro del SP. Estados CONF, PRO, INI, SEC, FIN, DET; ELI se excluye.
   OJO: NO se usa usp_Secado_Programacion_Listar porque ese SP hace UPDATE (pasa INI a SEC). Aquí solo lectura.
   ===================================================================================== */
-- <parametros>
DECLARE @desde date = '2026-11-02', @hasta date = '2026-11-10';
-- </parametros>
SELECT CAST(ISNULL(P.FechaInicio, P.FechaFin) AS date)                                AS fecha,
       COUNT(DISTINCT P.IdSecado)                                                     AS ciclos,
       COUNT(DISTINCT P.IdMaquina)                                                    AS maquinas,
       COUNT(D.IdSecadoDet)                                                           AS bandejas,
       SUM(ISNULL(D.Cantidad, 0))                                                     AS cantidad,
       COUNT(DISTINCT NULLIF(D.Lote, ''))                                             AS lotes,
       COUNT(DISTINCT CASE WHEN RTRIM(P.EstadoSecado) IN ('SEC', 'FIN') THEN P.IdSecado END) AS ciclos_terminados,
       SUM(CASE WHEN RTRIM(P.EstadoSecado) IN ('SEC', 'FIN') THEN ISNULL(D.Cantidad, 0) ELSE 0 END) AS cantidad_terminada
FROM SatelliteCore.dbo.ProgramacionSecado P WITH (NOLOCK)
JOIN SatelliteCore.dbo.ProgramacionSecadoDet D WITH (NOLOCK) ON D.IdSecado = P.IdSecado
WHERE RTRIM(ISNULL(P.EstadoSecado, '')) <> 'ELI'
  AND ISNULL(P.FechaInicio, P.FechaFin) >= @desde
  AND ISNULL(P.FechaInicio, P.FechaFin) <  DATEADD(DAY, 1, @hasta)
GROUP BY CAST(ISNULL(P.FechaInicio, P.FechaFin) AS date)
ORDER BY fecha;
