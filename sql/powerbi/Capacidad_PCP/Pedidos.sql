/* Informe Power BI : Capacidad PCP
   Tabla del modelo  : Pedidos
   Origen            : Sql.Database("ERPBD\SQLSERVER", "PROD_UNILENE2")  (ERPBD\SQLSERVER = 172.168.60.20)
   .pbix modificado  : 2026-11-03 11:50
   Extraído          : 2026-11-08 con scripts/extraer_queries_pbix.py (pbixray). SQL nativo tal cual, sin cambios.
   SOLO LECTURA: no ejecutar nada que escriba en producción. */

select 
	cast(format(ep.fechapreparacion,'yyyyMMdd') as int) Fecha
	,ep.tipoventa TipoVenta
	,sum(CantidadPedida) Cantidad 
from prod_unilene2..ep_pedidodetalle epd with (nolock) 
inner join prod_unilene2..ep_pedido ep with (nolock) 
	on format(ep.fechapreparacion ,'yyyyMMdd')>='20260101'
	and epd.companiasocio=ep.companiasocio
	and epd.pedidonumero=ep.pedidonumero
	and ep.ESTADO='AP'
INNER JOIN PROD_UNILENE2.DBO.WH_ItemMast IM WITH (NOLOCK)
	ON RTRIM(EPD.ITEM)=RTRIM(IM.ITEM)
	AND IM.Familia in ('MC','SC','SD','SO','SP','SR','ST','SV','MD')  
	AND IM.linea='P'
group by cast(format(ep.fechapreparacion,'yyyyMMdd') as int)
	,ep.tipoventa
