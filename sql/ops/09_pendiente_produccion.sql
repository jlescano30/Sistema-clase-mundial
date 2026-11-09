/* =====================================================================================
   ops · PENDIENTE DE PRODUCCIÓN AL CIERRE DE CADA DÍA (suturas)
   Servidor 172.168.60.20 · PROD_UNILENE2 · SOLO LECTURA · Parámetros @desde, @hasta (días a devolver)
   Origen Power BI: Capacidad PCP[PendientesProduccion] -> medida [Pendiente Producción] (tarjeta «Pendiente de producción»).
   Regla (igual que el .pbix):
     pendiente(día) = Σ pedido acumulado desde 01/01/2026 − Σ entregado a almacén acumulado (de esos pedidos)
     pedido   = EP_PEDIDODETALLE.CANTIDADPEDIDA de pedidos con FECHAPREPARACION >= 2026-01-01 y estado <> 'AN',
                ítems de suturas (Familia MC,SC,SD,SO,SP,SR,ST,SV,MD · Linea P), deduplicado por pedido+OF+ítem
     entregado = Kardex NI / CCI (control de calidad -> almacenes ALMPRT, ALMLICIT, ALMSD, ALMDRO, ALMMAT, ALMPRO)
                 de la OF del pedido (EP_PROGRAMACIONLOTE.NUMEROLOTE = TD.Lote)
   El acumulado SIEMPRE parte del 01/10/2025 como el .pbix (pedidos desde 01/01/2026); @desde/@hasta solo recortan las filas devueltas.
   Cambios respecto al .pbix (mismo resultado, para que responda en vivo): Kardex recortado a K.Fecha >= 2025-10-01
   (los pedidos son de 2026, no pueden tener entregas anteriores) y la serie de fechas se arma con una tabla de números (sin CTE recursivo) para poder
   usarse también dentro de una vista (00_vistas_ops.sql).
   ===================================================================================== */
-- <parametros>
DECLARE @desde date = '2026-11-02', @hasta date = '2026-11-07';
-- </parametros>
WITH BD AS (
    SELECT CAST(p.FECHAPREPARACION AS date) AS FechaPedido, p.PEDIDONUMERO, epl.NUMEROLOTE AS OrdenFabricacion,
           pd.ITEM AS CodItem, CAST(pd.CANTIDADPEDIDA AS int) AS CantidadPedida,
           k.FechaEntregada, CAST(k.CantidadEntregada AS int) AS CantidadEntregada
    FROM PROD_UNILENE2.dbo.EP_PEDIDODETALLE pd WITH (NOLOCK)
    JOIN PROD_UNILENE2.dbo.EP_PEDIDO p WITH (NOLOCK)
      ON pd.COMPANIASOCIO = p.COMPANIASOCIO AND pd.PEDIDONUMERO = p.PEDIDONUMERO
     AND p.FECHAPREPARACION >= '2026-01-01' AND p.ESTADO <> 'AN'
    LEFT JOIN PROD_UNILENE2.dbo.EP_PROGRAMACIONLOTE epl WITH (NOLOCK) ON epl.NUMEROLOTE = pd.NUMEROLOTE
    LEFT JOIN (
        SELECT K.Item AS CodItem, TD.Lote AS OrdenFabricacion, K.Fecha AS FechaEntregada, K.Cantidad AS CantidadEntregada
        FROM PROD_UNILENE2.dbo.WH_Kardex K WITH (NOLOCK)
        JOIN PROD_UNILENE2.dbo.WH_AlmacenMast AM WITH (NOLOCK)
          ON K.AlmacenCodigo = AM.AlmacenCodigo AND AM.CompaniaSocio = '01000000'
         AND K.AlmacenCodigo IN ('ALMPRT', 'ALMLICIT', 'ALMSD', 'ALMDRO', 'ALMMAT', 'ALMPRO')
        JOIN PROD_UNILENE2.dbo.WH_TransaccionHeader TH WITH (NOLOCK)
          ON K.ReferenciaCompaniaSocio = TH.CompaniaSocio AND K.ReferenciaTipoDocumento = TH.TipoDocumento
         AND K.ReferenciaNumeroDocumento = TH.NumeroDocumento
         AND TH.Estado = 'PR' AND TH.TipoDocumento = 'NI' AND TH.TransaccionCodigo = 'CCI'
        JOIN PROD_UNILENE2.dbo.WH_TransaccionDetalle TD WITH (NOLOCK)
          ON TD.CompaniaSocio = K.ReferenciaCompaniaSocio AND TD.TipoDocumento = K.ReferenciaTipoDocumento
         AND TD.NumeroDocumento = K.ReferenciaNumeroDocumento AND TD.Secuencia = K.ReferenciaSecuencia AND TD.Lote IS NOT NULL
        JOIN PROD_UNILENE2.dbo.WH_ItemMast IM WITH (NOLOCK)
          ON K.Item = IM.Item AND IM.Linea = 'P' AND IM.Familia IN ('MC', 'SC', 'SD', 'SO', 'SP', 'SR', 'ST', 'SV', 'MD')
        WHERE K.Fecha >= '2025-10-01'   -- recorte de rendimiento (el .pbix lee todo el Kardex: >5 min en vivo)
    ) k ON epl.ITEM = k.CodItem AND epl.NUMEROLOTE = k.OrdenFabricacion
    JOIN PROD_UNILENE2.dbo.WH_ItemMast IM WITH (NOLOCK)
      ON pd.ITEM = IM.Item AND IM.Linea = 'P' AND IM.Familia IN ('MC', 'SC', 'SD', 'SO', 'SP', 'SR', 'ST', 'SV', 'MD')
),
pedidos AS (   -- deduplica la cantidad pedida antes de acumular (una OF puede tener varias entregas)
    SELECT FechaPedido AS Fecha, SUM(CantidadPedida) AS CantidadPedida
    FROM (SELECT FechaPedido, PEDIDONUMERO, OrdenFabricacion, CodItem, MAX(CantidadPedida) AS CantidadPedida
          FROM BD GROUP BY FechaPedido, PEDIDONUMERO, OrdenFabricacion, CodItem) x
    GROUP BY FechaPedido
),
entregas AS (
    SELECT CAST(FechaEntregada AS date) AS Fecha, SUM(CantidadEntregada) AS CantidadEntregada
    FROM BD WHERE FechaEntregada IS NOT NULL GROUP BY CAST(FechaEntregada AS date)
),
fechas AS (
    SELECT TOP (DATEDIFF(DAY, '2025-10-01', CASE WHEN @hasta > CAST(GETDATE() AS date) THEN @hasta ELSE CAST(GETDATE() AS date) END) + 1)
           DATEADD(DAY, ROW_NUMBER() OVER (ORDER BY (SELECT NULL)) - 1, CAST('2025-10-01' AS date)) AS Fecha
    FROM sys.all_objects a CROSS JOIN sys.all_objects b
),
acum AS (
    SELECT f.Fecha,
           ISNULL(p.CantidadPedida, 0)    AS pedida_en_el_dia,
           ISNULL(e.CantidadEntregada, 0) AS entregada_en_el_dia,
           SUM(ISNULL(p.CantidadPedida, 0))    OVER (ORDER BY f.Fecha ROWS UNBOUNDED PRECEDING) AS pedido_acumulado,
           SUM(ISNULL(e.CantidadEntregada, 0)) OVER (ORDER BY f.Fecha ROWS UNBOUNDED PRECEDING) AS entregado_acumulado
    FROM fechas f
    LEFT JOIN pedidos p  ON p.Fecha = f.Fecha
    LEFT JOIN entregas e ON e.Fecha = f.Fecha
)
SELECT Fecha AS fecha, pedida_en_el_dia, entregada_en_el_dia, pedido_acumulado, entregado_acumulado,
       pedido_acumulado - entregado_acumulado AS pendiente_al_cierre
FROM acum
WHERE Fecha BETWEEN @desde AND @hasta
ORDER BY Fecha;
