/* Informe Power BI : Capacidad PCP
   Tabla del modelo  : Prog_lote
   Origen            : Sql.Database("ERPBD\SQLSERVER", "SatelliteCore")  (ERPBD\SQLSERVER = 172.168.60.20)
   .pbix modificado  : 2026-11-03 11:50
   Extraído          : 2026-11-08 con scripts/extraer_queries_pbix.py (pbixray). SQL nativo tal cual, sin cambios.
   Tipo              : consulta auxiliar (parámetro M)
   SOLO LECTURA: no ejecutar nada que escriba en producción. */

select NUMEROLOTE+'-'+ITEM+'-'+REFERENCIANUMERO ID_Prog_Lote,cast(FECHAREGISTRO as date) FechaLote from PROD_UNILENE2..EP_PROGRAMACIONLOTE WITH (NOLOCK)
