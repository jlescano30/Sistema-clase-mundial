/* Informe Power BI : Capacidad PCP
   Tabla del modelo  : SeguimietoProduccion
   Origen            : Sql.Database("ERPBD\SQLSERVER", "SatelliteCore")  (ERPBD\SQLSERVER = 172.168.60.20)
   .pbix modificado  : 2026-11-03 11:50
   Extraído          : 2026-11-08 con scripts/extraer_queries_pbix.py (pbixray). SQL nativo tal cual, sin cambios.
   SOLO LECTURA: no ejecutar nada que escriba en producción. */

IF(OBJECT_ID('tempdb..#temp_MP_Fal') IS NOT NULL) DROP TABLE #temp_MP_Fal
create table #temp_MP_Fal (
	codCliente int,
	Cliente varchar(255),
	FechaPedido datetime,
	PedidoNumero varchar(10),
	Item varchar(15),
	secuencia int,
	Descripcion varchar(255),
	CantidadPedida int,
	ContraMuestra int,
	ItemComponente varchar(15),
	ItemMP varchar(255),
	Unidad varchar(5),
	CantidadRequerida decimal(16,2),
	StockDisponible decimal(16,2),
	conMateriaPrima varchar(1)
	)
insert into #temp_MP_Fal
exec prod_unilene2..usp_Satelite_ReporteMateriaPrimaFaltante2;

WITH DATOS AS(
SELECT 
	EP.PEDIDONUMERO,
	EPD.SECUENCIA,
	EP.FECHAPREPARACION,
	NULL FechaLoteo,
	EP.CLIENTENUMERO,
	EP.CLIENTENOMBRE, 
	EPD.ITEMGENERICO, 
	EPD.CANTIDADPEDIDA AS CANTIDAD, 
	EPD.CANTIDADPROGRAMADA AS CANTIDADPROG, 
	IM.DescripcionLocal, 
	IM.UnidadCodigo, 
	EP.TipoVenta,
	EPD.NUMEROLOTE,
	NULL OrdenFabricacion,
	RotuladoFlag,
	FactibleFlag = ISNULL(MP.F,(
		select count(*)  
		from(
			SELECT 
				IC.ITEMCOMPONENTE,
				IC.COMPONENTECANTIDADNETA * EPD.CANTIDADPEDIDA AS CANTIDADNETA,
				STOCKACTUAL = (	
					SELECT IsNull(sum(IAL.StockActual),0) 
					FROM PROD_UNILENE2..WH_ItemAlmacenLote IAL WITH (NOLOCK)
					INNER JOIN PROD_UNILENE2..WH_AlmacenMast AM WITH (NOLOCK)
						ON IAL.AlmacenCodigo = AM.AlmacenCodigo 
						AND IAL.Item = IC.ItemComponente
						AND AM.TipoAlmacen = 'P' 
						AND AM.AlmacenCodigo = 'ALMMAT'),
				STOCKDISPONIBLE = (
					SELECT IsNull(sum(IAL.StockActual),0) - IsNull(sum(IAL.StockComprometido),0) 
					FROM PROD_UNILENE2..WH_ItemAlmacenLote IAL WITH (NOLOCK)
					INNER JOIN PROD_UNILENE2..WH_AlmacenMast AM WITH (NOLOCK)
						ON IAL.AlmacenCodigo = AM.AlmacenCodigo 
						AND IAL.Item = IC.ItemComponente
						AND AM.TipoAlmacen = 'P' 
						AND AM.AlmacenCodigo = 'ALMMAT')
			FROM PROD_UNILENE2..EP_ItemComponente IC  WITH (NOLOCK)
			INNER JOIN PROD_UNILENE2..WH_ItemMast 
				ON IC.ItemComponente = IM.Item
			INNER JOIN PROD_UNILENE2..WH_ItemMast Producto
				ON IC.Item = Producto.Item	
			WHERE IC.Item = EPD.ITEMGENERICO
		) as x where (stockdisponible-cantidadneta)<0
	)), 
	ConReceta=(
		SELECT 
			COUNT(*) 
		FROM PROD_UNILENE2..EP_itemcomponente IC WITH (NOLOCK)
		WHERE IC.item=IM.Item),
	NULL InicioProduccion, 
	NULL FechaEntrega,
	EP.OBSERVACIONES,
	EP.AuditableFlag,
	ESP=(
		select 
			count(*) 
		from PROD_UNILENE2..EP_ITEMCOMPONENTE IC 
		LEFT JOIN PROD_UNILENE2..WH_ITEMMAST IM 
			ON IM.ITEM=IC.ITEMCOMPONENTE
		where IC.item=EPD.itemgenerico 
			and  LEFT(ITEMCOMPONENTE,5)='ISTAG' 
			AND SUBSTRING(IM.NumeroDeParte,10,3)<='033')
FROM PROD_UNILENE2..EP_PedidoDetalle EPD WITH (NOLOCK)
INNER JOIN PROD_UNILENE2..EP_PEDIDO EP WITH (NOLOCK) 
	ON EPD.COMPANIASOCIO = EP.COMPANIASOCIO AND EPD.PEDIDONUMERO = EP.PEDIDONUMERO 
INNER JOIN PROD_UNILENE2..SY_CAMPOCALCULADO CC WITH (NOLOCK)
	ON CC.REGISTRONUMERO = 1
LEFT JOIN PROD_UNILENE2..WH_ITEMMAST IM WITH (NOLOCK) 
	ON EPD.ITEMGENERICO = IM.Item 
LEFT JOIN PROD_UNILENE2..EP_ItemComponenteHeader ICH WITH (NOLOCK)
	ON ICH.Item = EPD.ITEMGENERICO
LEFT JOIN (select pedidonumero,secuencia,item,count(conmateriaprima) f from #temp_MP_Fal group by pedidonumero,secuencia,item) MP 
	on MP.pedidonumero=EP.PEDIDONUMERO and MP.secuencia=EPD.SECUENCIA
WHERE EP.COMPANIASOCIO = '01000000'
	AND EPD.CANTIDADPEDIDA - EPD.CANTIDADPROGRAMADA > 0 
	AND EP.Estado = 'AP'
	AND EP.FECHAPREPARACION>='20240101'

UNION ALL

SELECT 
	PL.PEDIDONUMERO,
	PD.Secuencia,
	PE.FECHAPREPARACION FechaPedido,
	PL.FECHAPRODUCCION,
	PM.Persona,
	PM.BUSQUEDA, 
	PL.ITEM,
	CANTIDADPEDIDA = PL.CANTIDADPROGRAMADA,
	CANTIDADPROGRAMADA = PL.CANTIDADPROGRAMADA + ISNULL(PL.CANTIDADMUESTRA,0), 
	IM.DESCRIPCIONLOCAL,
	IM.UNIDADCODIGO,
	PL.REFERENCIATIPO,
	PL.REFERENCIANUMERO Lote,
	PL.NUMEROLOTE OrdenFabricacion,
	PL.RotuladoFlag,
	'0'FactibleFlag,
	'1'ConReceta,
	InicioProduccion=(
		select 
			max(fechainicio) 
		from satellitecore..TBDDividirProgramacion WITH (NOLOCK)
		where ordenfabricacion=PL.numerolote 
			and estado='A' 
			group by ordenfabricacion),
	FechaEntrega=(
		select 
			max(FechaEntrega) 
		from satellitecore..TBDDividirProgramacion WITH (NOLOCK)
		where ordenfabricacion=PL.numerolote 
			and estado='A' 
			group by ordenfabricacion),
	PE.OBSERVACIONES,
	PL.AuditableFlag,
	ESP=(
		select 
			count(*) 
		from PROD_UNILENE2..EP_ITEMCOMPONENTE IC 
		LEFT JOIN PROD_UNILENE2..WH_ITEMMAST IM ON IM.ITEM=IC.ITEMCOMPONENTE
		where IC.item=PL.item 
			AND LEFT(IC.ITEMCOMPONENTE,5)='ISTAG' 
			AND SUBSTRING(IM.NumeroDeParte,10,3)<='033')
FROM PROD_UNILENE2..EP_PROGRAMACIONLOTE PL WITH (NOLOCK)
LEFT JOIN PROD_UNILENE2..WH_ITEMMAST IM WITH (NOLOCK) 
	ON PL.ITEM = IM.ITEM
LEFT JOIN PROD_UNILENE2..PERSONAMAST PM WITH (NOLOCK)
	ON PM.PERSONA = PL.CLIENTE
left join PROD_UNILENE2..EP_PEDIDO PE  WITH (NOLOCK)
	ON PL.PedidoNumero=PE.pedidonumero
LEFT JOIN PROD_UNILENE2..EP_PEDIDODETALLE PD WITH (NOLOCK) 
	ON PE.PEDIDONUMERO=PD.PEDIDONUMERO 
	AND PD.ITEMGENERICO=PL.ITEM
LEFT JOIN (select pedidonumero,secuencia,item,count(conmateriaprima) f from #temp_MP_Fal group by pedidonumero,secuencia,item) MP 
	on MP.pedidonumero=PL.PEDIDONUMERO 
	AND MP.secuencia=PD.SECUENCIA
WHERE PL.COMPANIASOCIO = '01000000' 
	AND pl.ESTADO!='AN'
	AND pe.FECHAPREPARACION>='20240101'
),
CC AS (
SELECT
	cc.ControlNumero,
	cc.Lote,
	cc.FechaTraslado FechaEntregaAlmacen, 
	cc.FechaRecepcion FechaProductoAlmacen 
FROM (
	SELECT 
		cc.ControlNumero,
		lote,
		max(FechaTraslado) FechaTraslado, 
		max(FechaRecepcion) FechaRecepcion 
	FROM TBMLOControlCalidad cc WITH (NOLOCK)
	INNER JOIN TBDLOControlCalidadDetalle cd WITH (NOLOCK)
		on cc.ControlNumero=cd.ControlNumero 
	group by cc.ControlNumero,Lote) cc
INNER JOIN TBDLOControlCalidadDetalle cd WITH (NOLOCK)
	on cc.FechaTraslado=cd.FechaTraslado 
	and cc.ControlNumero=cd.ControlNumero 
	),
FE AS (
SELECT
    Pedido_Pro,
    OrdenFabricacion,
    Item,
    MAX(CASE WHEN rn = 1 THEN FechaAct END) AS FechaEntrega1,
    MAX(CASE WHEN rn = 2 THEN FechaAct END) AS FechaEntrega2
FROM (SELECT
        Pedido_Pro,
        OrdenFabricacion,
        Item,
        FechaAct,
        ROW_NUMBER() OVER (
            PARTITION BY Pedido_Pro, OrdenFabricacion, Item
            ORDER BY Fecha_Update DESC
        ) AS rn
    FROM TBLog_FechasProgramacion WITH (NOLOCK)
    WHERE TipoFecha = 'E') A
WHERE rn <= 2
GROUP BY
    Pedido_Pro,
    OrdenFabricacion,
    Item
),
AGRUPADOR AS (
SELECT 
	clave,
	ag.CodigoAgrupador,
	ag.DescripcionCompleta,
	sa.SUBAGRUPADOR_CODIGO,
	SUBAGRUPADOR_NOMBRE,
	CASE WHEN LEFT(CLAVE,1)='P'
		THEN CASE WHEN ag.CodigoAgrupador=1
				THEN 'SUTURAS'
				WHEN ag.CodigoAgrupador in (18,19)
				THEN 'PLASTICOS'
				WHEN SA.SUBAGRUPADOR_CODIGO IN (26,27,33) or substring(clave,2,2)='MG'
				THEN 'PLASTICOS'
				ELSE 'OTROS DISPOSITIVOS MEDICOS'
				END
		ELSE ''
		END AS clasificacionPCP,
	CASE WHEN LEFT(CLAVE,1)='P'
		THEN CASE WHEN ag.codigoagrupador=1 
				THEN CASE WHEN substring(clave,4,2) in ('CR','CS','FC','FS') 
						THEN 'CAT'
						ELSE CASE WHEN substring(clave,4,2) in ('AP', 'AA', 'AX', 'AI', 'AG', 'PA', 'PX', 'PI', 'PG', 'PT', 'PH', 'PN', 'PD', 'PB', 'DI')
								THEN 'ABS'
								ELSE 'NABS'
								END
						END
				WHEN ag.codigoagrupador=18 
				THEN 'MAS'
				WHEN ag.codigoagrupador=19  
				THEN 'AER'
				WHEN sa.subagrupador_codigo=26  
				THEN 'CAN'
				WHEN sa.subagrupador_codigo=27  
				THEN 'CLA'
				WHEN sa.subagrupador_codigo=33  
				THEN 'TAS'
				WHEN ag.codigoagrupador=2  
				THEN 'MAL'
				WHEN sa.subagrupador_codigo=74  
				THEN 'CER'
				WHEN sa.subagrupador_codigo=44  
				THEN 'ESP'
				WHEN sa.subagrupador_codigo=34  
				THEN 'ETO'
				WHEN substring(clave,2,4)='MGMC'  
				THEN 'MLA'
		ELSE 'DEM'
		END
	ELSE ''
	END AS subcla
FROM DM_VENTAS..T_SUBAGRUPADOR_SUBFAMILIA sf WITH (NOLOCK)
inner join  dm_ventas..T_SUBAGRUPADOR sa WITH (NOLOCK) 
	on sa.SUBAGRUPADOR_CODIGO=sf.SUBAGRUPADOR_CODIGO 
inner join DM_VENTAS..T_AGRUPADOR ag WITH (NOLOCK) 
	on ag.CodigoAgrupador=sa.AGRUPADOR_CODIGO
	),
DATA_ST AS (
	select 
		do.tipodocumento,
		do.numerodocumento,
		do.fechadocumento,
		do.clientenumero,
		do.clienteRUC,
		do.clientenombre,
		do.tipoVenta,
		dd.linea,
		dd.itemCodigo,
		dd.lote,
		dd.descripcion,
		dd.unidadcodigo,
		dd.cantidadPedida,
		dd.preciounitario,
		dd.monto,
		do.comercialpedidonumero,
		do.monedadocumento 
	from  PROD_UNILENE2..co_documento do WITH (NOLOCK) 
	left join prod_unilene2..co_documentodetalle dd WITH (NOLOCK) 
		on do.numerodocumento=dd.numerodocumento 
		and DO.TIPODOCUMENTO=dd.tipodocumento
	left join prod_unilene2..clientemast p1 WITH (NOLOCK) 
		ON DO.clientenumero=P1.cliente
	where ((do.estado='AP' and dd.estado='PR'  and dd.cantidadpedida>dd.cantidadentregada and (do.comercialpedidonumero is null or dd.cantidadentregada<dd.cantidadpedida) and 
		do.tipodocumento='PE' 
		and dd.almacencodigo!='ALMSD' 
		and  dd.ProduccionFlag='N') 
		and dd.itemcodigo like 'p%'
	-------------filtros Adicionales 
		and FechaDocumento >='20240101'
		and p1.tipoVenta='EXP' 
		and do.numerodocumento not in ('0000121334','0000121763')) or do.numerodocumento='0000125548'
),
DATA_ST2 AS (
	select * 
	from DATA_st d 
	where 
	  (select count(*) 
		from PROD_UNILENE2..wh_guiaremision g WITH (NOLOCK) 
		inner join PROD_UNILENE2..WH_GuiaRemisionDetalle gd WITH (NOLOCK) 
			on g.GuiaNumero=gd.GuiaNumero 
			and g.SerieNumero=gd.SerieNumero
		where ReferenciaNumeropedido=d.numerodocumento 
			and substring(FacturaNumero,4,30)=substring(d.comercialpedidonumero,3,30) 
			and gd.itemcodigo=d.itemcodigo 
			and gd.lote=d.lote
	  )=0 and
	  (select isnull(sum(isnull(dd2.CantidadPedida,0)),0) 
		from prod_unilene2..co_documento do2 WITH (NOLOCK)   
		inner join PROD_UNILENE2..CO_DocumentoDetalle dd2 WITH (NOLOCK)
			on dd2.TipoDocumento=do2.tipodocumento 
			and do2.numerodocumento=dd2.numerodocumento
		where do2.TipoDocumento='FC' 
			and dd2.DocumentoRelacNumeroDocumento=d.numerodocumento 
			and dd2.documentorelactipodocumento=d.tipodocumento 
			and dd2.DocumentoRelacLinea=d.linea
		) <d.cantidadPedida
),
DATOSFINAL1 AS (
SELECT 
	DA.FechaPreparacion FechaPedido,
	DA.FechaLoteo,
	datediff(day,DA.FECHAPREPARACION,isnull(DA.FechaLoteo,getdate())) C1,
	ISNULL(DA.NUMEROLOTE,'') NUMEROLOTE,
	ISNULL(cast(substring(DA.PEDIDONUMERO,3,len(DA.PEDIDONUMERO)) as int ),'') PEDIDONUMERO,
	ISNULL(dd.linea,DA.SECUENCIA) Secuencia,
	DA.CLIENTENUMERO,
	CASE WHEN DA.CLIENTENUMERO=1292
		THEN 'ARIMA'
		ELSE ISNULL(rtrim(DA.CLIENTENOMBRE),'')
		END CLIENTENOMBRE,
	isnull(rtrim(DA.ITEMGENERICO),'') ITEMGENERICO,
	ISNULL(DA.DescripcionLocal,'') DescripcionItem,
	substring(im.NumeroDeParte,1,15) CodSut,
	DA.CANTIDAD,
	CASE WHEN DA.numerolote is null or DA.numerolote=''
		THEN -1000
		ELSE datediff(day,DA.FechaLoteo, CASE WHEN cc.FechaProductoAlmacen is null
											THEN getdate()
											ELSE cc.FechaProductoAlmacen
											END)
		END C2,
	fe.FechaEntrega1,
	fe.FechaEntrega2,
	cc.FechaEntregaAlmacen,
	ccd.FechaAprobacion FechaProductoCC,
	cc.FechaProductoAlmacen,
	isnull(datediff(day,fe.FechaEntrega1,cc.FechaProductoAlmacen),-1000) C3,
	datediff(day,DA.FechaPreparacion,isnull(cc.FechaProductoAlmacen,getdate())) C4, 
	isnull(DA.TipoVenta,'') TipoVenta,
	isnull(SUBSTRING(ltrim(p.Nombres),1,1)+SUBSTRING(ltrim(p.ApellidoPaterno),1,1)+SUBSTRING(ltrim(p.ApellidoMaterno),1,1),'') Vendedor,
	isnull(DA.OrdenFabricacion,'') OrdenFabricacion,
	do.clientedireccion Destino,
	DA.Observaciones,
	agr.CodigoAgrupador CodAgrupador,
	agr.DescripcionCompleta DescripcionAgrupador,
	agr.SUBAGRUPADOR_CODIGO CodSubAgrupador,
	agr.SUBAGRUPADOR_NOMBRE DescripcionSubAgrupador,DA.AuditableFlag, 
	CASE WHEN AuditableFlag='A'
	THEN CASE WHEN ccd.FechaAprobacion is null
			THEN-1000
			ELSE datediff(day,ccd.FechaAprobacion,isnull(cc.FechaProductoAlmacen,getdate()))
			END
	ELSE CASE WHEN cc.FechaEntregaAlmacen is null
			THEN -1000
			ELSE datediff(day,cc.FechaEntregaAlmacen,isnull(cc.FechaProductoAlmacen,getdate()))
			END
	END C5,
	CASE WHEN DA.factibleflag>0
		THEN (select 
				max(FechaLlegada) 
			from (SELECT 
					IC.itemcomponente,
					StockActual = (SELECT 
									IsNull(sum(IAL.StockActual),0) 
									FROM PROD_UNILENE2..WH_ItemAlmacenLote IAL WITH (NOLOCK)
									INNER JOIN PROD_UNILENE2..WH_AlmacenMast AM WITH (NOLOCK)
										ON IAL.AlmacenCodigo = AM.AlmacenCodigo 
										AND IAL.Item = IC.ItemComponente 
										AND AM.TipoAlmacen = 'P' 
										AND AM.AlmacenCodigo = 'ALMMAT'),
					StockDisponible = (SELECT 
									IsNull(sum(IAL.StockActual),0) - IsNull(sum(IAL.StockComprometido),0) 
									FROM PROD_UNILENE2..WH_ItemAlmacenLote IAL WITH (NOLOCK)
									INNER JOIN PROD_UNILENE2..WH_AlmacenMast AM WITH (NOLOCK)
										ON IAL.AlmacenCodigo = AM.AlmacenCodigo 
										AND IAL.Item = IC.ItemComponente 
										AND AM.TipoAlmacen = 'P' 
										AND AM.AlmacenCodigo = 'ALMMAT'),
					FechaLlegada = (select 
										max(fechaprometida) 
									from PROD_UNILENE2..WH_OrdenCompraDetalle OCD  WITH (NOLOCK)
									where OCD.item=IC.itemcomponente
									group by OCD.item)
					FROM PROD_UNILENE2..EP_ItemComponente IC WITH (NOLOCK)
					INNER JOIN PROD_UNILENE2..WH_ItemMast IM WITH (NOLOCK)
						ON IC.ItemComponente = IM.Item 
					INNER JOIN PROD_UNILENE2..WH_ItemMast PRO WITH (NOLOCK)
						ON IC.Item = Pro.Item 
					WHERE IC.Item = DA.ITEMGENERICO) MP
				where MP.StockDisponible<MP.StockActual)
		ELSE NULL
		END LlegadaMP,
	DA.FactibleFlag Mp ,
	CASE WHEN DA.FechaLoteo is null
		THEN 0
		ELSE 1
		END Loteado,
	CASE WHEN cc.FechaProductoAlmacen is null and DA.ordenFabricacion is not null
		THEN 1
		ELSE 0
		END Pendiente,
	FechaIngreso=(select 
					min(FechaAprobacion) 
				from TBDDispensacionHistorica WITH (NOLOCK)
				where left(lote,2) in ('AG','HE') 
					AND ESTADO='AP' 
					and OrdenFabricacion=DA.OrdenFabricacion),
	CASE WHEN DA.ITEMGENERICO in ('PMGMC00004','PMGMC00007')
		THEN 'OTROS DISPOSITIVOS MEDICOS'
		ELSE agr.clasificacionPCP
		END ClasificacionPCP,
	CASE WHEN agr.clasificacionPCP='SUTURAS'
		THEN CASE WHEN DA.ESP>0
				THEN 'SES'
				ELSE AGR.SUBCLA
				END
		ELSE agr.subcla
		END SubClasificacionPCP, 
	CASE WHEN fe.FechaEntrega1 is null or (select 
											min(FechaAprobacion) 
											from TBDDispensacionHistorica WITH (NOLOCK)
											where left(lote,2) in ('AG','HE') 
												AND ESTADO='AP' 
												and OrdenFabricacion=DA.OrdenFabricacion) is null
		THEN -1000
		ELSE datediff(day,(select 
							min(FechaAprobacion) 
							from TBDDispensacionHistorica WITH (NOLOCK)
							where left(lote,2) in ('AG','HE') 
							AND ESTADO='AP' 
							and OrdenFabricacion=DA.OrdenFabricacion),fe.fechaEntrega1)
		END C6,
	CASE WHEN (select min(FechaAprobacion) 
				from TBDDispensacionHistorica  WITH (NOLOCK)
				where left(lote,2) in ('AG','HE') 
					AND ESTADO='AP' 
					and OrdenFabricacion=DA.OrdenFabricacion) is null
		THEN -1000
		ELSE datediff(day,(select 
							min(FechaAprobacion) 
							from TBDDispensacionHistorica  WITH (NOLOCK)
							where left(lote,2) in ('AG','HE') 
							AND ESTADO='AP' 
							and OrdenFabricacion=DA.OrdenFabricacion),isnull(cc.FechaEntregaAlmacen,getdate())) 
		END C7,
	isnull(dd.preciounitario*DA.cantidad,0)MontoTotal,
	isnull(dd.preciounitario,0)preciounitario,
	CASE WHEN do.estado='AP' 
				AND dd.estado='PR' 
				AND (do.comercialpedidonumero is null or dd.cantidadentregada<dd.cantidadpedida) 
				AND  dd.cantidadentregada<dd.cantidadpedida 
				AND dd.almacencodigo!='ALMSD' 
				AND (select 
						count(*) 
					from PROD_UNILENE2..wh_guiaremision g WITH (NOLOCK)
					inner join PROD_UNILENE2..WH_GuiaRemisionDetalle gd WITH (NOLOCK) 
						on g.GuiaNumero=gd.GuiaNumero 
						and g.SerieNumero=gd.SerieNumero
					where ReferenciaNumeropedido=do.numerodocumento 
						and substring(FacturaNumero,4,30)=substring(do.comercialpedidonumero,3,30) 
						and gd.itemcodigo=dd.itemcodigo 
						and gd.lote=dd.lote)=0 
				AND (select 
						isnull(sum(isnull(dd2.CantidadPedida,0)),0) 
						from prod_unilene2..co_documento do2 WITH (NOLOCK)
						inner join PROD_UNILENE2..CO_DocumentoDetalle dd2 WITH (NOLOCK) 
							on dd2.TipoDocumento=do2.tipodocumento 
							and do2.numerodocumento=dd2.numerodocumento
						where do2.TipoDocumento='FC' 
							and dd2.DocumentoRelacNumeroDocumento=dd.numerodocumento 
							and dd2.documentorelactipodocumento=dd.tipodocumento 
							and dd2.DocumentoRelacLinea=dd.linea) < DA.cantidad
		THEN CASE WHEN DA.factibleflag>0 or DA.conreceta=0 
				THEN 'Pedidos sin MP' 
				WHEN DA.ordenFabricacion is null 
				THEN 'Pedidos sin Lotear'
				WHEN fe.fechaentrega1 is null 
				THEN 'Pedidos sin Programar' 
				WHEN year(fe.fechaentrega1)*100+month(fe.fechaentrega1)<=year(getdate())*100+month(getdate()) 
				THEN 'Pedidos Programados en el Mes'
				ELSE 'Pedidos Programados en Otros Meses' 
				end
		ELSE null
		END coment , 
	do.comercialpedidonumero estadodetalle,
	p1.tipoVenta tipoVenta2,
	do.monedadocumento,
	FechaActivacion=isnull((select 
						max(fecharegistro) 
						from unilene_reporteador..TBMHistoricoMPFaltaante mf  WITH (NOLOCK) 
						where mf.pedidonumero=DA.pedidonumero 
							and mf.item=DA.ITEMGENERICO),DA.fechapreparacion)
FROM DATOS DA
inner join PROD_UNILENE2..WH_ItemMast im  WITH (NOLOCK) on im.Item=DA.ITEMGENERICO
left join PROD_UNILENE2..co_documento do WITH (NOLOCK) on CONCAT('00',SUBSTRING(DA.pedidonumero,3,8))=do.numerodocumento and do.tipodocumento='PE' and DO.estado<>'AN' and SUBSTRING(DA.pedidonumero,1,2)='PE'
left join prod_unilene2..co_documentodetalle dd WITH (NOLOCK) on do.numerodocumento=dd.numerodocumento and DA.ITEMGENERICO=dd.ItemCodigo and ISNULL(DA.OrdenFabricacion,'00')=dd.Lote
LEFT JOIN PROD_UNILENE2..PERSONAmAST P  WITH (NOLOCK) ON DO.VENDEDOR=P.PERSONA
left join prod_unilene2..clientemast p1 WITH (NOLOCK) ON DO.clientenumero=P1.cliente
left join cc on cc.lote=DA.NUMEROLOTE
left join prod_unilene2..WH_ControlCalidadDetalle ccd WITH (NOLOCK) ON ccd.Lote=DA.OrdenFabricacion and ccd.ControlNumero=cc.ControlNumero
left join fe on fe.Pedido_Pro=DA.PEDIDONUMERO and fe.ordenFabricacion=ISNULL(DA.OrdenFabricacion,'00') and fe.Item=DA.ITEMGENERICO
left join AGRUPADOR AGR on agr.CLAVE=substring(DA.ITEMGENERICO,1,5)
where DA.FECHAPREPARACION is not null --and DA.FECHAPREPARACION>=@fechaInicio and DA.FECHAPREPARACION<dateadd(day,1,@fechaFin)
----seccion filtros:
--and (@tipoVenta='TOD' OR DA.TipoVenta=@tipoVenta) and (@chingreso=0 or ((DA.ordenFabricacion is not null) and (#cc.FechaProductoAlmacen is null)))
-- and (@chalmacen=0 or (#cc.FechaProductoAlmacen is NOT null) )
)
, DATOSFINAL2 AS (
	--insert into #data2 ( pedidonumero,fechapedido,fechaactivacion,secuencia,fechaloteo,clientenumero,clientenombre,itemgenerico,descripcionitem,codsut,
	--cantidad,tipoventa,ordenFabricacion,numerolote,codAgrupador,descripcionAgrupador,CodSubAgrupador,descripcionSubAgrupador,ClasificacionPCP,
	--SubClasificacionPCP,montototal,preciounitario,coment,tipoventa2,fechaentrega1,c1,c2,c3,c4,c5,c6,c7,vendedor,loteado,pendiente,do.monedadocumento)
SELECT 
	
	ISNULL(fechadocumento, '1900-01-01') AS FechaPedido,
	ISNULL(ep.fechaproduccion, '1900-01-01') AS fechaloteo,
    0 AS C1,
    ISNULL(ep.referencianumero, '') AS numerolote,
    ISNULL(CAST(d.numerodocumento AS INT), '') AS PEDIDONUMERO,
    ISNULL(d.linea, 0) AS secuencia,
    ISNULL(clientenumero, 0) AS clientenumero,
	ISNULL(clientenombre, '') AS clientenombre,
    ISNULL(itemcodigo, '') AS itemgenerico,
	ISNULL(descripcion, '') AS descripcionitem,
    ISNULL(SUBSTRING(im.NumeroDeParte, 1, 15), '') AS codsut,
	ISNULL(cantidadPedida, 0) AS cantidad,   
	0 AS C2,
	fe.fechaAct AS fechaentrega1,
	CAST(NULL AS DATE) AS fechaentrega2,
	CAST(NULL AS DATE) AS fechaentregaalmacen,
	CAST(NULL AS DATE) AS fechaproductoCC,
	CAST(NULL AS DATE) AS fechaproductoalmacen,
	 0 AS C3,    0 AS C4,
    ISNULL(tipoventa, '') AS tipoventa,
	'' AS vendedor,
	ISNULL(lote, '') AS ordenFabricacion,
	NULL AS DESTINO,
	NULL AS OBSERVACIONES,
	ISNULL(agr.codigoagrupador, '') AS codAgrupador,
    ISNULL(agr.descripcioncompleta, '') AS descripcionAgrupador,
	ISNULL(agr.subAgrupador_codigo, '') AS CodSubAgrupador,
    ISNULL(agr.subAgrupador_nombre, '') AS descripcionSubAgrupador, 
	'N' AS AuditableFlag,
	0 AS C5, 
	CAST(NULL AS DATE) AS LlegadaMP,
	0 as MP,
	0 Loteado,
	0 Pendiente,
	CAST(NULL AS DATE) AS FechaIngreso,  
	ISNULL(clasificacionpcp, '') AS ClasificacionPCP,
    ISNULL(subcla, '') AS SubClasificacionPCP,
	0 AS C6,
    0 AS C7,
	ISNULL(monto, 0) AS montototal,
    ISNULL(preciounitario, 0) AS preciounitario,
	'Pedidos Programados en el Mes' AS coment,
	NULL AS EstadoDetalle,
    tipoventa AS tipoventa2,    
	d.monedadocumento,
	CAST(NULL AS DATE) AS FechaActivacion  
	from DATA_ST2 d
	inner join PROD_UNILENE2..WH_ItemMast im WITH (NOLOCK) on im.Item=d.ITEMcodigo
	left join prod_unilene2..ep_programacionlote ep WITH (NOLOCK) on ep.numerolote=d.lote 
	left join (
	select '00'+substring(pedido_Pro,3,8) pedido,item,ordenFabricacion,max(FechaAct) fechaAct from TBLog_FechasProgramacion
	where TipoFecha='E' and Estado='a'
	group by pedido_Pro,item,ordenFabricacion
	) fe on d.numerodocumento=fe.pedido and d.ItemCodigo=FE.Item AND d.Lote=FE.ordenFabricacion
	left join AGRUPADOR agr on agr.CLAVE=substring(d.itemcodigo,1,5)
	)
	,
DATOSFINAL AS (
select * from DATOSFINAL1
union all
select * from DATOSFINAL2)

SELECT *, datediff(day,fechapedido,fechaactivacion) c1_2,datediff(day,fechaactivacion,isnull(fechaloteo,getdate())) c1_3 
FROM DATOSFINAL
--select * from DATOSFINAL1
