/* Informe Power BI : Capacidad PCP
   Tabla del modelo  : PendientesProduccion
   Origen            : Sql.Database("ERPBD\SQLSERVER", "Prod_Unilene2")  (ERPBD\SQLSERVER = 172.168.60.20)
   .pbix modificado  : 2026-11-03 11:50
   Extraído          : 2026-11-08 con scripts/extraer_queries_pbix.py (pbixray). SQL nativo tal cual, sin cambios.
   Nota              : después del SQL hay pasos M (ver <tabla>.m)
   SOLO LECTURA: no ejecutar nada que escriba en producción. */

WITH Fechas AS (
    SELECT CAST('2025-10-01' AS DATE) AS Fecha
    UNION ALL
    SELECT DATEADD(DAY, 1, Fecha)
    FROM Fechas
    WHERE Fecha < CAST(GETDATE() AS DATE)
),
BD AS (
    SELECT 
        CAST(p.FECHAPREPARACION AS DATE)    AS FechaPedido,
        p.PEDIDONUMERO,
        epl.fecharegistro                   AS FechaLote,
        epl.numerolote                      AS OrdenFabricacion,  -- sin RTRIM, índice directo
        pd.item                             AS CodItem,           -- sin RTRIM
        UPPER(im.descripcionlocal)          AS Item,
        im.numerodeparte                    AS CodSut,
        p.tipoventa                         AS TipoVenta,
        CAST(pd.CANTIDADPEDIDA AS INT)      AS CantidadPedida,
        k.FechaEntregada,
        CAST(k.CantidadEntregada AS INT)    AS CantidadEntregada
    FROM prod_unilene2.dbo.EP_PEDIDODETALLE pd WITH (NOLOCK)
    INNER JOIN prod_unilene2.dbo.ep_pedido p WITH (NOLOCK)
        ON  pd.COMPANIASOCIO = p.COMPANIASOCIO
        AND pd.PEDIDONUMERO  = p.PEDIDONUMERO
        -- ✅ Sin CAST → usa índice IX_Pedido_Fecha_Estado
        AND p.FECHAPREPARACION >= '2026-01-01'
        AND p.estado           != 'AN'
    LEFT JOIN prod_unilene2.dbo.ep_programacionlote epl WITH (NOLOCK)
        ON epl.NUMEROLOTE = pd.NUMEROLOTE   -- ✅ usa IX_ProgLote_NumeroLote
    LEFT JOIN (
        SELECT 
            K.Item                  AS CodItem, 
            TD.Lote                 AS OrdenFabricacion,
            K.Fecha                 AS FechaEntregada,
            K.Cantidad              AS CantidadEntregada
        FROM WH_Kardex K WITH (NOLOCK)
        INNER JOIN WH_AlmacenMast AM WITH (NOLOCK) 
            ON  K.AlmacenCodigo  = AM.AlmacenCodigo
            AND AM.CompaniaSocio = '01000000'
            -- ✅ Filtra almacenes aquí antes del JOIN grande
            AND K.AlmacenCodigo  IN ('ALMPRT','ALMLICIT','ALMSD','ALMDRO','ALMMAT','ALMPRO')
        INNER JOIN WH_TransaccionHeader TH WITH (NOLOCK)
            ON  K.ReferenciaCompaniaSocio    = TH.CompaniaSocio 
            AND K.ReferenciaTipoDocumento    = TH.TipoDocumento 
            AND K.ReferenciaNumeroDocumento  = TH.NumeroDocumento
            -- ✅ Filtros al JOIN → usa IX_TransHeader_Tipo_Estado_Transaccion
            AND TH.Estado            = 'PR'
            AND TH.TipoDocumento     = 'NI'
            AND TH.TransaccionCodigo = 'CCI'
        INNER JOIN WH_TransaccionDetalle TD WITH (NOLOCK)
            ON  TD.CompaniaSocio    = K.ReferenciaCompaniaSocio 
            AND TD.TipoDocumento    = K.ReferenciaTipoDocumento 
            AND TD.NumeroDocumento  = K.ReferenciaNumeroDocumento 
            AND TD.Secuencia        = K.ReferenciaSecuencia
            AND TD.Lote             IS NOT NULL  -- ✅ usa IX_TransDetalle_Join_Lote (WHERE Lote IS NOT NULL)
        INNER JOIN WH_ItemMast IM WITH (NOLOCK) 
            ON  K.Item      = IM.Item
            AND IM.linea    = 'P'              -- ✅ columna más selectiva primero
            AND IM.Familia  IN ('MC','SC','SD','SO','SP','SR','ST','SV','MD')
        LEFT JOIN WH_ItemAlmacenLote IAL WITH (NOLOCK)
            ON  IAL.Item         = K.Item 
            AND IAL.Condicion    = K.Condicion 
            AND IAL.AlmacenCodigo = K.AlmacenCodigo
            AND IAL.Lote         = K.Lote 
    ) k 
        ON  epl.ITEM      = k.CodItem            -- ✅ sin RTRIM
        AND epl.numerolote = k.OrdenFabricacion  -- ✅ sin RTRIM
    INNER JOIN WH_ItemMast IM WITH (NOLOCK) 
        ON  pd.Item     = IM.Item
        AND IM.linea    = 'P'
        AND IM.Familia  IN ('MC','SC','SD','SO','SP','SR','ST','SV','MD')
),
-- ✅ Deduplica CantidadPedida antes de acumular
PedidosDedupe AS (
    SELECT 
        FechaPedido,
        PedidoNumero,
        OrdenFabricacion,
        CodItem,
        MAX(CantidadPedida) AS CantidadPedida
    FROM BD
    GROUP BY FechaPedido, PedidoNumero, OrdenFabricacion, CodItem
),
PedidosPorDia AS (
    SELECT 
        FechaPedido         AS Fecha,
        SUM(CantidadPedida) AS CantidadPedida
    FROM PedidosDedupe
    GROUP BY FechaPedido
),
EntregasPorDia AS (
    SELECT 
        CAST(FechaEntregada AS DATE)    AS Fecha,
        SUM(CantidadEntregada)          AS CantidadEntregada
    FROM BD
    WHERE FechaEntregada IS NOT NULL
    GROUP BY CAST(FechaEntregada AS DATE)
),
TotalesAcumulados AS (
    SELECT 
        F.Fecha,
        ISNULL(P.CantidadPedida,    0) AS PedidaEnElDia,
        ISNULL(E.CantidadEntregada, 0) AS EntregadaEnElDia,
        SUM(ISNULL(P.CantidadPedida, 0))
            OVER (ORDER BY F.Fecha 
                  ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW) AS TotalPedidoAcumulado,
        SUM(ISNULL(E.CantidadEntregada, 0))
            OVER (ORDER BY F.Fecha 
                  ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW) AS TotalEntregadoAcumulado
    FROM Fechas F
    LEFT JOIN PedidosPorDia  P ON P.Fecha = F.Fecha
    LEFT JOIN EntregasPorDia E ON E.Fecha = F.Fecha
)
SELECT 
    Fecha,
    TotalPedidoAcumulado - TotalEntregadoAcumulado      AS PendienteAlCierreDelDia
FROM TotalesAcumulados
WHERE Fecha >= '2026-01-01'
ORDER BY Fecha desc
OPTION (MAXRECURSION 1000);
