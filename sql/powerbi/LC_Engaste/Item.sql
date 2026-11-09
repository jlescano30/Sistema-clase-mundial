/* Informe Power BI : LC_Engaste
   Tabla del modelo  : Item
   Origen            : Sql.Database("172.168.60.20", "PROD_UNILENE2")  (ERPBD\SQLSERVER = 172.168.60.20)
   .pbix modificado  : 2026-11-05 10:28
   Extraído          : 2026-11-08 con scripts/extraer_queries_pbix.py (pbixray). SQL nativo tal cual, sin cambios.
   SOLO LECTURA: no ejecutar nada que escriba en producción. */

----
WITH ComponentesUnicos AS (
    -- Eliminamos duplicados de ISTAG por cada ITEM antes de hacer los JOINs
    SELECT DISTINCT 
        ITEM, 
        max(ITEMCOMPONENTE) as ITEMCOMPONENTE
    FROM EP_ITEMCOMPONENTE WITH (NOLOCK)
    WHERE ITEMCOMPONENTE LIKE 'ISTAG%'
    group by item
)
SELECT 
    IM.DPRO_CODIGO AS CodItem,
    IM.DPRO_DESC_ITEM AS Item,
    CONCAT(SUBSTRING(im2.numerodeparte, 3, 13), SUBSTRING(im2.numerodeparte, 18, 1)) AS codsut,
    RTRIM(IM.DPRO_DESC_SUB_FAMILIA) AS Hebra,
    SUBSTRING(im3.NumeroDeParte, 10, 3) AS alambre,
    IIF(LEFT(RIGHT(im2.numerodeparte, 4), 1) = 'B', 'Si', 'No') AS dobleaguja
FROM dm_ventas.dbo.DIM_PRODUCTO AS IM WITH (NOLOCK)
LEFT JOIN dbo.wh_itemmast AS im2 WITH (NOLOCK) 
    ON RTRIM(im2.item) = IM.DPRO_CODIGO
JOIN ComponentesUnicos AS R 
    ON IM.DPRO_CODIGO = R.ITEM
LEFT JOIN dbo.wh_itemmast AS IM3 WITH (NOLOCK) 
    ON R.ITEMCOMPONENTE = IM3.Item
WHERE IM.DPRO_CODI_FAMILIA IN ('MC', 'SC', 'SD', 'SO', 'SP', 'SR', 'ST', 'SV', 'MD')
  AND IM.DPRO_CODI_LINEA = 'P';
