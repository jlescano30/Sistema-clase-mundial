/* =====================================================================================
   ops · COLA DE SECADO (bolsas esterilizadas o en esterilización, aún sin programar secado) — foto al momento
   Servidor 172.168.60.20 · SatelliteCore + PROD_UNILENE2 · SOLO LECTURA · @desde / @hasta no se usan (foto actual)
   Pantalla Satélite: Módulo de Secado > 1 Pendientes = SP dbo.SecadoPendiente_List (misma lógica, solo lectura):
     detalle de esterilización vigente (FIN/EST) de bolsas SA/PD/AS, ciclo con HoraFin >= 15/09/2026, lote no anulado,
     hebras absorbibles del SP, máquina configurada; sin programación de secado activa (CONF/PRO/INI/SEC) ni recepción (REC/PRO).
   BOLSAS y CANT. ACOND. = los contadores de la pantalla (verificado 11/11: 39 bolsas, 11 770).
   ===================================================================================== */
-- <parametros>
DECLARE @desde date = '2026-11-02', @hasta date = '2026-11-10';
-- </parametros>
WITH epd AS (
    SELECT EPD.IdEsterilizacion, EPD.IdContenedor,
           ROW_NUMBER() OVER (PARTITION BY EPD.IdEsterilizacion, EPD.IdContenedor
                              ORDER BY EPD.FechaRegistro DESC, EPD.IdEsterilizacionDetalle DESC) AS n
    FROM SatelliteCore.dbo.TBDEsterilizacionProgramacionDetalle EPD WITH (NOLOCK)
    WHERE EPD.Estado IN ('FIN', 'EST')
      AND LEFT(SUBSTRING(EPD.IdContenedor, CHARINDEX('-', EPD.IdContenedor) + 1, 100), 2) IN ('SA', 'PD', 'AS')
), pend AS (
    SELECT EP.IdEsterilizacion, EP.Estado AS estado_ester, e.IdContenedor, AD.Cantidad
    FROM epd e
    JOIN SatelliteCore.dbo.TBMEsterilizacionProgramacion EP WITH (NOLOCK) ON EP.IdEsterilizacion = e.IdEsterilizacion AND e.n = 1
    JOIN SatelliteCore.dbo.TBMAcondicionadoDigitador AD WITH (NOLOCK)
      ON AD.IdEsterializacion = e.IdEsterilizacion AND AD.Bandeja = e.IdContenedor
    JOIN PROD_UNILENE2.dbo.EP_ProgramacionLote PL WITH (NOLOCK)
      ON AD.OrdenFabricacion = PL.NUMEROLOTE AND PL.COMPANIASOCIO = '01000000' AND PL.ESTADO <> 'AN'
    JOIN PROD_UNILENE2.dbo.WH_ITEMMAST W WITH (NOLOCK)
      ON PL.ITEM = W.Item
     AND SUBSTRING(W.NumeroDeParte, 3, 2) IN ('AP','AG','PD','AA','AI','AX','BA','BN','GB','PA','PI','PQ','PX','BD','BO','BT','BX','BY','DI','DU','PB','PJ','PG')
    JOIN SatelliteCore.dbo.TBDConfiguracion CM WITH (NOLOCK)
      ON CM.Id = EP.IdMaquina AND CM.IdConfiguracion = 80 AND CM.Grupo = 'CONFIGURACION_MAQUINA_ESTERILIZACION' AND CM.Estado = 'A'
    WHERE EP.HoraFin >= CONVERT(datetime, '20260915', 112)
      AND NOT EXISTS (SELECT 1 FROM SatelliteCore.dbo.ProgramacionSecado PC WITH (NOLOCK)
                      JOIN SatelliteCore.dbo.ProgramacionSecadoDet PCD WITH (NOLOCK) ON PC.IdSecado = PCD.IdSecado
                      WHERE ISNULL(RTRIM(PC.EstadoSecado), '') IN ('CONF', 'PRO', 'INI', 'SEC')
                        AND PCD.CodBandejaEst = e.IdContenedor AND PCD.IdEsterilizacion = e.IdEsterilizacion)
      AND NOT EXISTS (SELECT 1 FROM SatelliteCore.dbo.SecadoRecepcionDet RD WITH (NOLOCK)
                      WHERE RTRIM(RD.Estado) IN ('REC', 'PRO')
                        AND RD.CodBandejaEst = e.IdContenedor AND RD.IdEsterilizacion = e.IdEsterilizacion)
)
SELECT estado_ester                                                              AS estado,
       COUNT(*)                                                                  AS bolsas,        -- = «BOLSAS» de la pantalla (una fila por registro)
       COUNT(DISTINCT CAST(IdEsterilizacion AS varchar(20)) + '|' + IdContenedor) AS contenedores,
       SUM(Cantidad)                                                             AS cantidad
FROM pend
GROUP BY estado_ester
ORDER BY estado_ester;
