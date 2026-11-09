/* Informe Power BI : LC_Acondicionado
   Tabla del modelo  : Item
   Origen            : Sql.Database("172.168.60.20", "PROD_UNILENE2")  (ERPBD\SQLSERVER = 172.168.60.20)
   .pbix modificado  : 2026-11-05 10:28
   Extraído          : 2026-11-08 con scripts/extraer_queries_pbix.py (pbixray). SQL nativo tal cual, sin cambios.
   SOLO LECTURA: no ejecutar nada que escriba en producción. */

select dpro_codigo CodItem,
	DPRO_DESC_ITEM Item, concat(substring(im2.numerodeparte,3,13),substring(im2.numerodeparte,18,1)) codsut,
	RTRIM(DPRO_DESC_SUB_FAMILIA) Hebra
from dm_ventas.dbo.DIM_PRODUCTO IM  WITH (NOLOCK)
left join dbo.wh_itemmast im2 with (nolock) on rtrim(im2.item)=dpro_codigo
WHERE IM.DPRO_CODI_FAMILIA in ('MC','SC','SD','SO','SP','SR','ST','SV','MD')  
AND IM.DPRO_CODI_LINEA='P'
