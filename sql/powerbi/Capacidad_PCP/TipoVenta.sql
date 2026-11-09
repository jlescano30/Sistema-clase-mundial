/* Informe Power BI : Capacidad PCP
   Tabla del modelo  : TipoVenta
   Origen            : Sql.Database("ERPBD\SQLSERVER", "PROD_UNILENE2")  (ERPBD\SQLSERVER = 172.168.60.20)
   .pbix modificado  : 2026-11-03 11:50
   Extraído          : 2026-11-08 con scripts/extraer_queries_pbix.py (pbixray). SQL nativo tal cual, sin cambios.
   SOLO LECTURA: no ejecutar nada que escriba en producción. */

select TipoVenta IdTipoVenta, RTRIM(DescripcionLocal) DescripcionLocal, 
CASE WHEN RTRIM(TV.DescripcionLocal) = 'Servicios' THEN 'Compra Directa'
	 WHEN RTRIM(TV.DescripcionLocal) = 'Refacturación' THEN 'Compra Directa'
	 WHEN RTRIM(TV.DescripcionLocal) = 'Venta Muestra' THEN 'Compra Directa'
	 WHEN RTRIM(TV.DescripcionLocal) = 'Venta Online' THEN 'Compra Directa'
	 WHEN RTRIM(TV.DescripcionLocal) = 'Venta Consignacion' THEN 'Compra Directa'
	 WHEN RTRIM(TV.DescripcionLocal) = 'Venta Online Referido' THEN 'Compra Directa'
	 WHEN RTRIM(TV.DescripcionLocal) = 'Venta Online Referido' THEN 'Compra Directa'
	 WHEN RTRIM(TV.DescripcionLocal) = 'Vent. Horizontal produc.' THEN 'Venta Horizontal'
	 ELSE RTRIM(TV.DescripcionLocal)
     END AS TipoVenta
from PROD_UNILENE2.dbo.CO_TipoVenta TV with (nolock)
