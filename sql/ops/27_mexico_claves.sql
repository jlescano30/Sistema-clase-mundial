/* =====================================================================================
   ops · PROYECTO MÉXICO POR CLAVE (1.ª entrega): requerido → pedido → loteado → por qué no se lotea
   Servidor 172.168.60.20 · PROD_UNILENE2 + SatelliteCore · SOLO LECTURA (solo SELECT). Parámetros sin uso.
   Fuentes (las mismas del Excel RPTMex_Reporte_Seguimiento_Pedido_Loteo_version3.xlsx):
     RptMex_ClaveFinal          clave del hospital → ítem Spring (1 clave = 1 ítem), Primera_Entrega_Unidades (54 claves, 5 764 608)
     EP_PEDIDODETALLE lista 86  pedido de producción de México por ítem; con NUMEROLOTE = loteado (= RptMex_PedidosConLote)
     RptMex_ItemsConFalta       líneas de pedido SIN lote a las que les falta materia prima (resultado 3 de Query_infoMP_Mex.sql)
     RptMex_ItemsCompletos      líneas SIN lote con toda la MP (listas para lotear: resultado 2)
     RptMex_DetalleFaltantes    componentes que faltan por línea (resultado 4)
     RptMex_SimulacionResumen   simulación (usp_RptMex_Simulacion) de lo que AÚN NO tiene pedido: cuánto se podría lotear con el stock
   Las RptMex_* las carga un job diario de PROD_UNILENE2 (FechaCarga); la Torre NO ejecuta los SP, solo lee sus tablas.
   ===================================================================================== */
-- <parametros>
DECLARE @desde date = '2026-11-01', @hasta date = '2026-11-24';
-- </parametros>
WITH clave AS (
    SELECT RTRIM(Clave_Hospital) AS clave, RTRIM(Cod_Item_Spring) AS item, MAX(RTRIM(CodSut)) AS codsut,
           MAX(RTRIM(Descripcion_Item)) AS descripcion, MAX(Bloque) AS bloque, MAX(RTRIM(Marca)) AS marca, MAX(RTRIM(Hebra)) AS hebra,
           SUM(Primera_Entrega_Unidades) AS requerido
    FROM PROD_UNILENE2.dbo.RptMex_ClaveFinal WITH (NOLOCK)
    GROUP BY RTRIM(Clave_Hospital), RTRIM(Cod_Item_Spring)
), ped AS (
    SELECT RTRIM(d.ITEM) AS item, SUM(d.CANTIDADPEDIDA) AS pedido, COUNT(*) AS lineas, COUNT(DISTINCT d.PEDIDONUMERO) AS pedidos,
           SUM(CASE WHEN d.NUMEROLOTE IS NOT NULL AND RTRIM(d.NUMEROLOTE) NOT IN ('', '00') THEN d.CANTIDADPEDIDA ELSE 0 END) AS loteado,
           COUNT(DISTINCT CASE WHEN d.NUMEROLOTE IS NOT NULL AND RTRIM(d.NUMEROLOTE) NOT IN ('', '00') THEN d.NUMEROLOTE END) AS lotes,
           SUM(CASE WHEN d.NUMEROLOTE IS NULL OR RTRIM(d.NUMEROLOTE) IN ('', '00') THEN 1 ELSE 0 END) AS lineas_sin_lote
    FROM PROD_UNILENE2.dbo.EP_PEDIDODETALLE d WITH (NOLOCK)
    JOIN SatelliteCore.dbo.TBDConfiguracion c WITH (NOLOCK) ON c.IdConfiguracion = 86 AND c.Grupo = 'PEDIDO' AND c.ValorTexto1 = d.PEDIDONUMERO
    GROUP BY RTRIM(d.ITEM)
), falta AS (
    SELECT RTRIM(ItemOrigen) AS item, COUNT(*) AS lineas_falta_mp, MAX(FechaCarga) AS carga
    FROM PROD_UNILENE2.dbo.RptMex_ItemsConFalta WITH (NOLOCK) GROUP BY RTRIM(ItemOrigen)
), completo AS (
    SELECT RTRIM(ItemOrigen) AS item, COUNT(*) AS lineas_mp_completa
    FROM PROD_UNILENE2.dbo.RptMex_ItemsCompletos WITH (NOLOCK) GROUP BY RTRIM(ItemOrigen)
), comp AS (
    SELECT RTRIM(ItemOrigen) AS item, COUNT(DISTINCT RTRIM(ItemComponente)) AS componentes_faltan
    FROM PROD_UNILENE2.dbo.RptMex_DetalleFaltantes WITH (NOLOCK) WHERE TieneMP = 'N' GROUP BY RTRIM(ItemOrigen)
), sim AS (
    SELECT RTRIM(ReferenciaOrigen) AS clave, RTRIM(ItemOrigen) AS item, SUM(CantidadSolicitada) AS sim_solicitada,
           SUM(CantidadSimulada) AS sim_loteable, SUM(Pendiente) AS sim_pendiente, MAX(RTRIM(Estado)) AS sim_estado,
           MAX(FechaCarga) AS sim_carga
    FROM PROD_UNILENE2.dbo.RptMex_SimulacionResumen WITH (NOLOCK)
    GROUP BY RTRIM(ReferenciaOrigen), RTRIM(ItemOrigen)
)
SELECT k.clave, k.item, k.codsut, k.descripcion, k.bloque, k.marca, k.hebra, k.requerido,
       ISNULL(p.pedido, 0) AS pedido, ISNULL(p.pedidos, 0) AS pedidos, ISNULL(p.lineas, 0) AS lineas,
       ISNULL(p.loteado, 0) AS loteado, ISNULL(p.lotes, 0) AS lotes, ISNULL(p.lineas_sin_lote, 0) AS lineas_sin_lote,
       ISNULL(f.lineas_falta_mp, 0) AS lineas_falta_mp, ISNULL(c.lineas_mp_completa, 0) AS lineas_mp_completa,
       ISNULL(m.componentes_faltan, 0) AS componentes_faltan,
       s.sim_solicitada, s.sim_loteable, s.sim_pendiente, s.sim_estado, s.sim_carga,
       (SELECT MAX(FechaCarga) FROM PROD_UNILENE2.dbo.RptMex_PedidosConLote WITH (NOLOCK)) AS carga_rptmex
FROM clave k
LEFT JOIN ped p ON p.item = k.item
LEFT JOIN falta f ON f.item = k.item
LEFT JOIN completo c ON c.item = k.item
LEFT JOIN comp m ON m.item = k.item
LEFT JOIN sim s ON s.clave = k.clave AND s.item = k.item
ORDER BY k.clave;
