/* Informe Power BI : Capacidad PCP
   Tabla del modelo  : OrdFabricacion
   Origen            : Sql.Database("ERPBD\SQLSERVER", "SatelliteCore")  (ERPBD\SQLSERVER = 172.168.60.20)
   .pbix modificado  : 2026-11-03 11:50
   Extraído          : 2026-11-08 con scripts/extraer_queries_pbix.py (pbixray). SQL nativo tal cual, sin cambios.
   SOLO LECTURA: no ejecutar nada que escriba en producción. */

select a.numerolote,b.pedidonumero,b.TipoVenta
	from prod_unilene2..EP_PEDIDODETALLE a with (nolock)
inner join prod_unilene2..EP_PEDIDO b with (nolock)
	on b.PEDIDONUMERO=a.PEDIDONUMERO 
	and b.COMPANIASOCIO=a.COMPANIASOCIO
	and b.FECHAPREPARACION>='20260101'
where  a.numerolote is not null
