/* =====================================================================================
   ops · PROYECTO MÉXICO · POR QUÉ NO SE LOTEA: materia prima que falta, alterno en stock y orden de compra
   Servidor 172.168.60.20 · PROD_UNILENE2 · SOLO LECTURA (solo SELECT). Parámetros sin uso.
   origen PEDIDO      línea de un pedido de la lista 86 SIN lote (RptMex_DetalleFaltantes, TieneMP = N)
                      = resultado 4 de Query_infoMP_Mex.sql (usp_Proceso_ValidarStockMateriaPrima, modo AUTO)
   origen SIMULACION  lo que AÚN NO tiene pedido (requerido de la clave − pedido) y no alcanza con el stock
                      (RptMex_SimulacionFaltantes, FaltanteMP > 0) = usp_RptMex_Simulacion (stock compartido entre claves)
   alterno            RptMex_StockAlternos: stock del alterno autorizado (CONTRCALID / TRANSITO) = resultado 5
   OC                 RptMex_OCAlternos: OC abiertas del componente o su alterno, pendiente y fecha de llegada = resultado 6
   Sin nombres de personas (proveedor solo por código; no se lee el nombre).
   ===================================================================================== */
-- <parametros>
DECLARE @desde date = '2026-11-01', @hasta date = '2026-11-24';
-- </parametros>
WITH f AS (
    SELECT 'PEDIDO' AS origen, RTRIM(d.ReferenciaOrigen) AS referencia, RTRIM(d.LineaOrigen) AS linea, RTRIM(d.ItemOrigen) AS item,
           RTRIM(d.ItemComponente) AS componente, RTRIM(d.NombreItemComponente) AS componente_desc,
           RTRIM(d.FamiliaItemComponente) AS familia, d.CantidadNecesario AS necesario, d.StockDisponible AS stock,
           CASE WHEN d.CantidadNecesario > d.StockDisponible THEN d.CantidadNecesario - d.StockDisponible ELSE 0 END AS deficit,
           RTRIM(d.Regla) AS diagnostico, CAST(NULL AS float) AS cantidad_pendiente, d.FechaCarga AS carga
    FROM PROD_UNILENE2.dbo.RptMex_DetalleFaltantes d WITH (NOLOCK)
    WHERE d.TieneMP = 'N'
    UNION ALL
    SELECT 'SIMULACION', RTRIM(s.ReferenciaOrigen), RTRIM(s.LineaOrigen), RTRIM(s.ItemOrigen),
           RTRIM(s.ItemMP), RTRIM(s.NombreItemMP), NULL, s.NecesidadMP, s.StockAprovechado, s.FaltanteMP,
           RTRIM(s.DiagnosticoComponente), s.CantidadPendiente, s.FechaCarga
    FROM PROD_UNILENE2.dbo.RptMex_SimulacionFaltantes s WITH (NOLOCK)
    WHERE s.FaltanteMP > 0
)
SELECT f.origen, f.referencia, f.linea, f.item, RTRIM(k.Clave_Hospital) AS clave, f.componente, f.componente_desc, f.familia,
       f.necesario, f.stock, f.deficit, f.diagnostico, f.cantidad_pendiente,
       ISNULL(alt.stock_alterno, 0) AS stock_alterno, alt.alterno,
       ISNULL(oc.oc_pendiente, 0) AS oc_pendiente, nx.oc_llegada, nx.oc_numero, oc.oc_vencida, f.carga
FROM f
OUTER APPLY (SELECT TOP 1 c.Clave_Hospital FROM PROD_UNILENE2.dbo.RptMex_ClaveFinal c WITH (NOLOCK)
             WHERE RTRIM(c.Cod_Item_Spring) = f.item ORDER BY CASE WHEN RTRIM(c.Clave_Hospital) = f.referencia THEN 0 ELSE 1 END) k
OUTER APPLY (SELECT SUM(a.StockDisponible) AS stock_alterno, MAX(RTRIM(a.ItemAlterno)) AS alterno
             FROM PROD_UNILENE2.dbo.RptMex_StockAlternos a WITH (NOLOCK)
             WHERE RTRIM(a.ItemComponente) = f.componente AND a.StockDisponible > 0) alt
OUTER APPLY (SELECT SUM(o.PendienteOC) AS oc_pendiente,
                    SUM(CASE WHEN o.FechaLlegada < CAST(GETDATE() AS date) THEN 1 ELSE 0 END) AS oc_vencida
             FROM PROD_UNILENE2.dbo.RptMex_OCAlternos o WITH (NOLOCK)
             WHERE RTRIM(o.ItemComponente) = f.componente AND o.PendienteOC > 0) oc
-- la próxima OC que llega (número y fecha de la MISMA orden)
OUTER APPLY (SELECT TOP 1 CAST(o.FechaLlegada AS date) AS oc_llegada, RTRIM(o.NumeroOrden) AS oc_numero
             FROM PROD_UNILENE2.dbo.RptMex_OCAlternos o WITH (NOLOCK)
             WHERE RTRIM(o.ItemComponente) = f.componente AND o.PendienteOC > 0 AND o.FechaLlegada >= CAST(GETDATE() AS date)
             ORDER BY o.FechaLlegada) nx
ORDER BY f.origen, f.deficit DESC;
