/* =====================================================================================
   ops · BACKLOG DE PEDIDOS (pedido − entregado a almacén de PT) POR LÍNEA, SEGMENTO Y FECHA REQUERIDA
   Servidor 172.168.60.20 · PROD_UNILENE2 · SOLO LECTURA · Parámetros @desde (sin uso: los pedidos van desde el 01/01/2026,
   como 09_pendiente_produccion.sql y Power BI Capacidad PCP), @hasta = entregado hasta ese día.
   pedido     EP_PEDIDO + EP_PEDIDODETALLE: FECHAPREPARACION >= 2026-01-01, ESTADO <> 'AN', ítems de sutura (Familia MC..MD, Línea P)
   fecha      EP_PEDIDODETALLE.FECHAREQUERIDA = fecha comprometida con el cliente (año > 2030 = mal digitado -> NULL)
   OF         EP_PEDIDODETALLE.NUMEROLOTE (vacío = el pedido aún no está loteado / programado)
   entregado  Kardex NI / CCI a los almacenes de PT (ALMPRT, ALMLICIT, ALMSD, ALMDRO, ALMMAT, ALMPRO) de esa OF e ítem,
              desde el 01/10/2025. Si una OF atiende varias líneas, la Torre reparte lo entregado (primero el pedido más antiguo).
   segmento   EXPORTACION = TipoVenta EXP · LICITACIONES = TipoVenta LIC · NACIONAL = el resto (NOR, STP, VTH, …).
              MEXICO lo decide la Torre por el código de cliente (scm.tablero.CLIENTES_MX: 24326 = Impoexpo, más los
              clientes de las OF que el UNIFICADO PCP marca como Birmex / Insomed / Impoexpo y SCM_CLIENTES_MX del .env).
   Sin nombres: el cliente sale solo como código (CLIENTENUMERO); el nombre no se lee.
   ===================================================================================== */
-- <parametros>
DECLARE @desde date = '2026-11-02', @hasta date = '2026-11-20';
-- </parametros>
WITH ped AS (
    SELECT RTRIM(p.PEDIDONUMERO) AS pedido, RTRIM(p.ESTADO) AS estado, RTRIM(p.TipoVenta) AS tipo_venta,
           p.CLIENTENUMERO AS cliente_id, CAST(p.FECHAPREPARACION AS date) AS fecha_pedido,
           CASE WHEN RTRIM(p.TipoVenta) = 'EXP' THEN 'EXPORTACION'
                WHEN RTRIM(p.TipoVenta) = 'LIC' THEN 'LICITACIONES'
                ELSE 'NACIONAL' END AS segmento,
           RTRIM(pd.ITEM) AS item, NULLIF(RTRIM(pd.NUMEROLOTE), '') AS orden_fabricacion,
           MAX(CASE WHEN pd.FECHAREQUERIDA < '2031-01-01' THEN CAST(pd.FECHAREQUERIDA AS date) END) AS fecha_requerida,
           SUM(pd.CANTIDADPEDIDA) AS pedida
    FROM PROD_UNILENE2.dbo.EP_PEDIDODETALLE pd WITH (NOLOCK)
    JOIN PROD_UNILENE2.dbo.EP_PEDIDO p WITH (NOLOCK)
      ON p.COMPANIASOCIO = pd.COMPANIASOCIO AND p.PEDIDONUMERO = pd.PEDIDONUMERO
    JOIN PROD_UNILENE2.dbo.WH_ItemMast im WITH (NOLOCK) ON RTRIM(im.Item) = RTRIM(pd.ITEM)
    WHERE p.COMPANIASOCIO = '01000000' AND p.FECHAPREPARACION >= '2026-01-01' AND p.ESTADO <> 'AN'
      AND im.Familia IN ('MC', 'SC', 'SD', 'SO', 'SP', 'SR', 'ST', 'SV', 'MD') AND im.Linea = 'P'
    GROUP BY p.PEDIDONUMERO, p.ESTADO, p.TipoVenta, p.CLIENTENUMERO, p.FECHAPREPARACION, pd.ITEM, pd.NUMEROLOTE
), ent AS (
    SELECT RTRIM(TD.Lote) AS orden_fabricacion, RTRIM(K.Item) AS item, SUM(K.Cantidad) AS entregado_of,
           MAX(CAST(K.Fecha AS date)) AS ultima_entrega
    FROM PROD_UNILENE2.dbo.WH_Kardex K WITH (NOLOCK)
    JOIN PROD_UNILENE2.dbo.WH_TransaccionHeader TH WITH (NOLOCK)
      ON K.ReferenciaCompaniaSocio = TH.CompaniaSocio AND K.ReferenciaTipoDocumento = TH.TipoDocumento
     AND K.ReferenciaNumeroDocumento = TH.NumeroDocumento
    JOIN PROD_UNILENE2.dbo.WH_TransaccionDetalle TD WITH (NOLOCK)
      ON TD.CompaniaSocio = K.ReferenciaCompaniaSocio AND TD.TipoDocumento = K.ReferenciaTipoDocumento
     AND TD.NumeroDocumento = K.ReferenciaNumeroDocumento AND TD.Secuencia = K.ReferenciaSecuencia
    WHERE K.Fecha >= '2025-10-01' AND K.Fecha < DATEADD(DAY, 1, @hasta)
      AND TH.Estado = 'PR' AND TH.TipoDocumento = 'NI' AND TH.TransaccionCodigo = 'CCI'
      AND RTRIM(K.AlmacenCodigo) IN ('ALMPRT', 'ALMLICIT', 'ALMSD', 'ALMDRO', 'ALMMAT', 'ALMPRO')
      AND TD.Lote IS NOT NULL
    GROUP BY RTRIM(TD.Lote), RTRIM(K.Item)
)
SELECT p.pedido, p.estado, p.tipo_venta, p.segmento, p.cliente_id, p.fecha_pedido, p.fecha_requerida, p.item,
       p.orden_fabricacion, p.pedida, ISNULL(e.entregado_of, 0) AS entregado_of, e.ultima_entrega
FROM ped p
LEFT JOIN ent e ON e.orden_fabricacion = p.orden_fabricacion AND e.item = p.item
ORDER BY p.segmento, p.fecha_pedido, p.pedido;
