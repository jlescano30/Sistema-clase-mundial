/* Informe Power BI : Capacidad PCP
   Tabla del modelo  : actualizacion
   Origen            : Sql.Database("ERPBD\SQLSERVER", "SatelliteCore")  (ERPBD\SQLSERVER = 172.168.60.20)
   .pbix modificado  : 2026-11-03 11:50
   Extraído          : 2026-11-08 con scripts/extraer_queries_pbix.py (pbixray). SQL nativo tal cual, sin cambios.
   SOLO LECTURA: no ejecutar nada que escriba en producción. */

select getdate() actualizacion
