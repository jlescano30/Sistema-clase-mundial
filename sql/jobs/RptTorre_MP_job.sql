/* =====================================================================================================================
   JOB SQL AGENT · RptTorre_MP  (para el DBA)                                     Torre de control · Unilene
   ---------------------------------------------------------------------------------------------------------------------
   Qué hace: la misma lógica de Query_infoMP_Mex_V2.sql (validación de materia prima de las líneas de pedido SIN LOTE de
   todos los proyectos: México, Nacional y Exportación) y guarda sus resultados en tablas, para que la Torre de control
   los lea en solo lectura (sql/ops/29_mp_torre.sql). La Torre NO ejecuta SP; este job sí (con el usuario del job).

   Cambios respecto a la V2 (el resto es idéntico):
     1. Universo = el mismo de la Torre (sql/ops/26): pedidos de suturas preparados desde @desde + todos los de la lista
        México (TBDConfiguracion 86), no anulados, solo las líneas sin lote (NUMEROLOTE vacío / '00').
     2. Al final, en vez de mostrar los resultados 2 a 5, los inserta en RptTorre_MP_* con la misma FechaCarga y deja
        una fila en RptTorre_MP_Carga (Estado OK) al terminar. La Torre solo lee cargas con Estado OK.

   Programación sugerida: cada hora de 06:00 a 22:00 (paso T-SQL, base PROD_UNILENE2). Duración esperada: unos minutos
   (depende del número de líneas sin lote; cada línea llama a usp_Proceso_GenerarMateriaPrima_Pedido).
   Historial: cada corrida agrega filas. Limpieza opcional al final (comentada): conservar 7 días.
   ===================================================================================================================== */
USE PROD_UNILENE2
GO

-- ---------------------------------------------------------------- tablas (solo la primera vez)
IF OBJECT_ID('dbo.RptTorre_MP_Carga') IS NULL
    CREATE TABLE dbo.RptTorre_MP_Carga(FechaCarga DATETIME NOT NULL PRIMARY KEY, Desde DATE, LineasSinLote INT,
        LineasConFalta INT, Segundos INT, Estado VARCHAR(10));
IF OBJECT_ID('dbo.RptTorre_MP_Lineas') IS NULL
    CREATE TABLE dbo.RptTorre_MP_Lineas(FechaCarga DATETIME NOT NULL, Referencia VARCHAR(20), Linea INT, Item VARCHAR(20),
        Falta INT);
IF OBJECT_ID('dbo.RptTorre_MP_Detalle') IS NULL
    CREATE TABLE dbo.RptTorre_MP_Detalle(FechaCarga DATETIME NOT NULL, Referencia VARCHAR(20), Linea INT, Item VARCHAR(20),
        SecuenciaReceta DECIMAL(18,4), ItemComponente VARCHAR(20), NombreItemComponente VARCHAR(250),
        FamiliaItemComponente VARCHAR(50), CantidadNecesario DECIMAL(16,6), StockDisponible DECIMAL(16,6),
        TieneMP VARCHAR(1), Regla VARCHAR(250));
IF OBJECT_ID('dbo.RptTorre_MP_Alternos') IS NULL
    CREATE TABLE dbo.RptTorre_MP_Alternos(FechaCarga DATETIME NOT NULL, ItemComponente VARCHAR(20),
        DescItemComponente VARCHAR(250), ItemAlterno VARCHAR(20), DescItemAlterno VARCHAR(250), ProveedorCodigo INT,
        Proveedor VARCHAR(250), StockDisponible DECIMAL(16,6), AlmacenCodigo VARCHAR(10));
IF OBJECT_ID('dbo.RptTorre_MP_OC') IS NULL
    CREATE TABLE dbo.RptTorre_MP_OC(FechaCarga DATETIME NOT NULL, ItemComponente VARCHAR(20), DescItemComponente VARCHAR(250),
        ItemAlterno VARCHAR(20), DescItemAlterno VARCHAR(250), NumeroOrden VARCHAR(20), ProveedorCodigo INT,
        Proveedor VARCHAR(250), CantidadPedida DECIMAL(16,6), CantidadRecibida DECIMAL(16,6), PendienteOC DECIMAL(16,6),
        FechaLlegada DATETIME);
GO

SET NOCOUNT ON;
DECLARE @carga DATETIME = GETDATE(), @t0 DATETIME = GETDATE();
DECLARE @desde DATE = '2026-10-01';      -- = CICLO_DESDE de la Torre (src/scm/tablero.py); cambiar juntos

IF OBJECT_ID('tempdb..#pedido') IS NOT NULL DROP TABLE #pedido;
SELECT ValorTexto1 pedidonumero into #pedido
FROM SatelliteCore..TBDConfiguracion WHERE IdConfiguracion = 86 AND Grupo = 'PEDIDO'

IF OBJECT_ID('tempdb..#a') IS NOT NULL DROP TABLE #a;
select a.item,c.NumeroDeParte,a.pedidonumero,
       NUMEROLOTE = CASE WHEN a.NUMEROLOTE IS NULL OR RTRIM(a.NUMEROLOTE) IN ('', '00') THEN NULL ELSE a.NUMEROLOTE END,
       CANTIDADPEDIDA,
       proyecto=(case when b.pedidonumero is not null then 'MEX' when a2.TipoVenta='EXP' then 'EXP' else 'NAC' end)
into #a
from EP_PEDIDODETALLE a
inner join EP_PEDIDO a2 on a.COMPANIASOCIO=a2.COMPANIASOCIO and a.PEDIDONUMERO=a2.PEDIDONUMERO
left join #pedido b on a.PEDIDONUMERO=b.pedidonumero
inner join WH_ItemMast c on a.ITEM=c.Item
where a2.COMPANIASOCIO = '01000000' AND a2.ESTADO <> 'AN' AND a.CANTIDADPEDIDA > 0
  AND c.Linea = 'P' AND c.Familia IN ('MC', 'SC', 'SD', 'SO', 'SP', 'SR', 'ST', 'SV', 'MD')
  AND (a2.FECHAPREPARACION >= @desde OR b.pedidonumero IS NOT NULL)
  AND (a.NUMEROLOTE IS NULL OR RTRIM(a.NUMEROLOTE) IN ('', '00'))

-- ===================================== desde aquí: lógica de Query_infoMP_Mex_V2.sql sin cambios =====================
IF OBJECT_ID('tempdb..#b') IS NOT NULL DROP TABLE #b;
select ROW_NUMBER() OVER(ORDER BY  #a.PedidoNumero, #a.Item) Indice,* into #b from #a where NUMEROLOTE is null


IF OBJECT_ID('tempdb..#temp_ContraMuestras2') IS NOT NULL DROP TABLE #temp_ContraMuestras2;
CREATE TABLE #temp_ContraMuestras2(
	PedidoNumero VARCHAR(10),
	Item VARCHAR(20),
	ContraMuestra DECIMAL(16,6)
);

DECLARE @idxContra INT=1,@maxContra INT,
	@pedidoContra VARCHAR(10),@itemContra VARCHAR(20),
	@contra DECIMAL(16,6);

SELECT @maxContra=MAX(Indice) FROM #b;

WHILE @idxContra<=ISNULL(@maxContra,0)
BEGIN
	SELECT @pedidoContra=PedidoNumero,@itemContra=Item,@contra=NULL
	FROM #b
	WHERE Indice=@idxContra;

	EXEC usp_Proceso_obtenerContraMuestraxPedido
		@pedidoContra,@itemContra,@Contramuestra=@contra OUTPUT;

	--declare @contra money
	--EXEC dbo.usp_Proceso_obtenerContraMuestraxPedido
	--	'0000001494','PSTCR04595',@Contramuestra=@contra OUTPUT;

	INSERT INTO #temp_ContraMuestras2(PedidoNumero,Item,ContraMuestra)
	VALUES(@pedidoContra,@itemContra,@contra);

	SET @idxContra+=1;
END

declare
	@plan dbo.tvp_Proceso_MateriaPrimaPlan 
	,@lotes dbo.tvp_Proceso_MateriaPrimaLote 

declare
	@indice INT=1,
	@maxIndice INT,
	@itemOrigen VARCHAR(20),
	@tipoReferenciaOrigen VARCHAR(2),
	@referenciaOrigen VARCHAR(20);

SELECT @maxIndice=MAX(Indice) FROM #b ;
SET @tipoReferenciaOrigen='PE'

if exists(select 1 from #b)
begin
	WHILE @indice<=ISNULL(@maxIndice,0)
	BEGIN
		SELECT @itemOrigen=Item,@referenciaOrigen=PEDIDONUMERO FROM #b WHERE Indice=@indice; 
		--select @itemOrigen,@referenciaOrigen,@tipoReferenciaOrigen
			INSERT INTO @plan(
				SecuenciaReceta,ItemComponenteBase,ItemCandidato,CantidadNecesario,ComponenteCantidadNeta,MermaPura,Orden,
				TipoComponente,RestarUnidad,NumeroDeParte,SubFamilia,TipoOrigen,PrioridadOrigen,PrioridadFinal,IgnorarValidacion,
				TipoReferenciaOrigen,ReferenciaOrigen,LineaOrigen,ItemOrigen,PrioridadValidacion,Cliente
			)
			EXEC dbo.usp_Proceso_GenerarMateriaPrima_Pedido
				@pedido=@referenciaOrigen,
				@item=@itemOrigen,
				@tipoReferenciaOrigen=@tipoReferenciaOrigen,
				@prioridadValidacion=1;
		SET @indice+=1;
	END
end

IF OBJECT_ID('tempdb..#tmp_DetMP') IS NOT NULL DROP TABLE #tmp_DetMP;
CREATE TABLE #tmp_DetMP(
		   TipoReferenciaOrigen VARCHAR(20), ReferenciaOrigen VARCHAR(50), LineaOrigen VARCHAR(50), ItemOrigen VARCHAR(20),
		PrioridadValidacion INT, SecuenciaReceta DECIMAL(18,4), ItemComponente VARCHAR(20), CantidadNecesario DECIMAL(16,6),
		StockDisponible DECIMAL(16,6), ComponenteCantidadNeta DECIMAL(16,6), MermaPura DECIMAL(16,6), Orden INT,
        TipoComponente INT, TieneMP VARCHAR(1), ProveedorC INT, Lote VARCHAR(20), IgnorarValidacion BIT,
        NombreItemComponente VARCHAR(250), FamiliaItemComponente VARCHAR(50), Regla VARCHAR(250),CantidadAsignada DECIMAL(16,6)
	)


if exists(select 1 from @plan)
	begin
		INSERT INTO #tmp_DetMP(
			TipoReferenciaOrigen,ReferenciaOrigen,LineaOrigen,ItemOrigen,PrioridadValidacion,SecuenciaReceta,ItemComponente,
			CantidadNecesario,StockDisponible,ComponenteCantidadNeta,MermaPura,Orden,TipoComponente,TieneMP,ProveedorC,Lote,
			IgnorarValidacion,NombreItemComponente,FamiliaItemComponente,Regla,CantidadAsignada
		)
		EXEC dbo.usp_Proceso_ValidarStockMateriaPrima
			@plan=@plan,
			@modoValidacion='AUTO',
			@lotes=@lotes,
			@cliente=NULL;
	end


IF OBJECT_ID('tempdb..#resGen') IS NOT NULL DROP TABLE #resGen;
select TipoReferenciaOrigen,ReferenciaOrigen,LineaOrigen,ItemOrigen, sum(iif(TieneMP='N',1,0)) Falta into #ResGen from #tmp_DetMP
group by TipoReferenciaOrigen,ReferenciaOrigen,LineaOrigen,ItemOrigen


IF OBJECT_ID('tempdb..#resDet') IS NOT NULL DROP TABLE #resDet;
select a.*,b.SecuenciaReceta,b.ItemComponente,b.NombreItemComponente,b.FamiliaItemComponente,ProveedorC,b.CantidadNecesario,b.StockDisponible,TieneMP,Regla 
into #ResDet
from #ResGen a 
inner join #tmp_DetMP b on a.TipoReferenciaOrigen=b.TipoReferenciaOrigen and a.ReferenciaOrigen=b.ReferenciaOrigen and a.LineaOrigen=b.LineaOrigen and a.ItemOrigen=b.ItemOrigen
where falta>0 and TieneMP='N'


IF OBJECT_ID('tempdb..#receta') IS NOT NULL DROP TABLE #receta;
IF OBJECT_ID('tempdb..#tran_imp') IS NOT NULL DROP TABLE #tran_imp;
IF OBJECT_ID('tempdb..#tran_nac') IS NOT NULL DROP TABLE #tran_nac;

;with a as (
	select c.*,b.SECUENCIAALTERNO,b.ITEMALTERNO,PRIORIDAD+1 prioridad,a.COMPONENTECANTIDADNETA,b.CANTIDADNETA
	from EP_ITEMCOMPONENTE a 
	inner join #ResDet c on c.ItemOrigen=a.item and c.SecuenciaReceta=a.SECUENCIA
	inner join EP_ITEMCOMPONENTE_ALTERNOS b on a.ITEM=b.ITEM and a.SECUENCIA=b.SECUENCIA
	union all
	select c.*,null,a.ITEMCOMPONENTE,0 PRIORIDAD,a.COMPONENTECANTIDADNETA,a.COMPONENTECANTIDADNETA
	from EP_ITEMCOMPONENTE a 
	inner join #ResDet c on c.ItemOrigen=a.item and c.SecuenciaReceta=a.SECUENCIA
) 
select distinct a.* ,case when c.id=3 then 'N' when c.id=2 then 'I' when c.id in (1,6) then 'A'  else 'N' end material 
into #receta
from a
left join SatelliteCore..TBDConfigItemsArima b on b.Item=a.ITEMcomponente and b.Estado='A'
left join SatelliteCore..TBMConfigItemsArima c on c.id=b.id

IF OBJECT_ID('tempdb..#stock') IS NOT NULL DROP TABLE #stock;
CREATE TABLE #stock(
        Item VARCHAR(20),Lote VARCHAR(20),ProveedorCodigo INT NULL,ProveedorNombre varchar(250),FechaVencimiento DATETIME NULL,
        StockDisponible DECIMAL(16,6),almacencodigo varchar(10),FECHAINGRESO DATETIME NULL
    );

;WITH CTE_BASE_CC AS(
	select A.AlmacenCodigo ,b.AlmacenCodigo as AlmacenOrigen ,b.AlmacenTraslado as AlmacenDestino ,A.ITEM ,A.LOTE ,A.Fecha ,C.ReferenciaTipoDocumento ,C.ReferenciaNumeroDocumento , 
            IIF(LEFT(RTRIM(c.ReferenciaNumeroDocumento),3) = 'FOR',LEFT(RTRIM(LTRIM(C.ReferenciaNumeroDocumento)),9),C.ReferenciaNumeroDocumento) as NumeroOrden
			,A.ReferenciaTipoDocumento AS TipMov ,a.cantidad
	FROM WH_KARDEX A WITH(NOLOCK)
	INNER JOIN WH_TRANSACCIONHEADER B WITH(NOLOCK)
			ON (A.REFERENCIACOMPANIASOCIO = B.COMPANIASOCIO AND
			A.REFERENCIATIPODOCUMENTO = B.TIPODOCUMENTO AND
			A.REFERENCIANUMERODOCUMENTO = B.NUMERODOCUMENTO)
	INNER JOIN WH_TRANSACCIONDETALLE C WITH(NOLOCK)
			ON C.COMPANIASOCIO = A.REFERENCIACOMPANIASOCIO AND
			C.TIPODOCUMENTO = A.REFERENCIATIPODOCUMENTO AND
			C.NUMERODOCUMENTO = A.REFERENCIANUMERODOCUMENTO AND
			C.SECUENCIA = A.REFERENCIASECUENCIA 
	where A.almacencodigo in ( 'CONTRCALID') and a.item in (select ITEMALTERNO from #receta where material in ('I','A'))
) 	,CTE_BASE_CC_2 AS	(
	SELECT ITEM,ReferenciaTipoDocumento,NumeroOrden,SUM(cantidad) AS Cantidad, MAX(FECHA) AS FechaCC
	FROM CTE_BASE_CC
	GROUP BY ITEM,ReferenciaTipoDocumento,NumeroOrden
)	, CTE_BASE_CC_3 AS 	(
	SELECT * 
	FROM CTE_BASE_CC_2
	    WHERE Cantidad <> 0 AND NOT (ReferenciaTipoDocumento IS NULL OR NumeroOrden IS NULL)
) INSERT INTO #stock
SELECT a.Item,'00',IIF(c.Proveedor=23490,12221,c.Proveedor),rtrim(d.NombreCompleto),null,cantidad,'CONTRCALID',null   
FROM CTE_BASE_CC_3 A
INNER JOIN (
			SELECT DISTINCT NumeroOrden FROM WH_ControlCalidad A
			INNER JOIN WH_ControlCalidadDetalle B ON (B.CompaniaSocio = A.CompaniaSocio 
										AND B.ControlNumero = A.ControlNumero)
			WHERE A.CompaniaSocio = '01000000' AND (B.Estado = 'PR' OR B.Estado = 'CO' )
		) B ON RTRIM(A.NumeroOrden) = RTRIM(B.NumeroOrden)
left join WH_OrdenCompra c on c.NumeroOrden=a.NumeroOrden
INNER JOIN PersonaMast d WITH(NOLOCK) ON c.Proveedor = d.Persona 

;WITH CTE_BASE_CC AS(
	select A.AlmacenCodigo ,b.AlmacenCodigo as AlmacenOrigen ,b.AlmacenTraslado as AlmacenDestino ,A.ITEM ,A.LOTE ,A.Fecha ,C.ReferenciaTipoDocumento ,C.ReferenciaNumeroDocumento , 
            IIF(LEFT(RTRIM(c.ReferenciaNumeroDocumento),3) = 'FOR',LEFT(RTRIM(LTRIM(C.ReferenciaNumeroDocumento)),9),C.ReferenciaNumeroDocumento) as NumeroOrden
			,A.ReferenciaTipoDocumento AS TipMov ,a.cantidad
	FROM WH_KARDEX A WITH(NOLOCK)
	INNER JOIN WH_TRANSACCIONHEADER B WITH(NOLOCK)
			ON (A.REFERENCIACOMPANIASOCIO = B.COMPANIASOCIO AND
			A.REFERENCIATIPODOCUMENTO = B.TIPODOCUMENTO AND
			A.REFERENCIANUMERODOCUMENTO = B.NUMERODOCUMENTO)
	INNER JOIN WH_TRANSACCIONDETALLE C WITH(NOLOCK)
			ON C.COMPANIASOCIO = A.REFERENCIACOMPANIASOCIO AND
			C.TIPODOCUMENTO = A.REFERENCIATIPODOCUMENTO AND
			C.NUMERODOCUMENTO = A.REFERENCIANUMERODOCUMENTO AND
			C.SECUENCIA = A.REFERENCIASECUENCIA 
	where A.almacencodigo in ( 'transito') and a.item in (select ITEMALTERNO from #receta where material in ('I','A'))
) 	,CTE_BASE_CC_2 AS	(
	SELECT ITEM,ReferenciaTipoDocumento,NumeroOrden,SUM(cantidad) AS Cantidad, MAX(FECHA) AS FechaCC
	FROM CTE_BASE_CC
	GROUP BY ITEM,ReferenciaTipoDocumento,NumeroOrden
)	, CTE_BASE_CC_3 AS 	(
	SELECT * 
	FROM CTE_BASE_CC_2
	    WHERE Cantidad <> 0 AND NOT (ReferenciaTipoDocumento IS NULL OR NumeroOrden IS NULL)
) INSERT INTO #stock
SELECT a.Item,'00',IIF(c.Proveedor=23490,12221,c.Proveedor),rtrim(d.NombreCompleto),null,cantidad,'TRANSITO',null   
FROM CTE_BASE_CC_3 A
left join WH_OrdenCompra c on c.NumeroOrden=a.NumeroOrden
INNER JOIN PersonaMast d WITH(NOLOCK) ON c.Proveedor = d.Persona 
WHERE CANTIDAD>0

INSERT INTO #stock
SELECT ial.Item,
    '00',null,null,null,
    SUM(iif(ial.AlmacenCodigo='contrcalid',ISNULL(ial.StockActual,0)-ISNULL(ial.StockComprometido,0),0)),
	AlmacenCodigo,null
FROM WH_ItemAlmacenLote ial WITH(NOLOCK)
WHERE ial.Condicion=0 AND ial.AlmacenCodigo in ('contrcalid') --AND ial.Lote NOT IN('','0','00')
    AND (ial.StockActual>ial.StockComprometido) and ial.Item in (select ITEMALTERNO from #receta where material in ('N'))
GROUP BY ial.Item,AlmacenCodigo
    
SELECT RTRIM(b.Item) Item, RTRIM(c.NumeroOrden) NumeroOrden, RTRIM(d.NombreCompleto) Proveedor, b.CantidadPedida Cantidad, b.CantidadRecibida, (b.CantidadPedida - b.CantidadRecibida) PendienteOC, c.FechaPreparacion, b.FechaPrometida Fecha, DATEDIFF(DAY, GETDATE(), c.FechaPrometida) DiferenciaFecha,  
			DATEADD(DAY, ISNULL(e.valorDecimal1,0) + ISNULL(e.valorDecimal2,0) + ISNULL(e.valorDecimal3,0) + ISNULL(e.valorDecimal4,0) + ISNULL(e.valorDecimal5,0) +  ISNULL(e.valorDecimal6,0),  c.FechaPreparacion) FechaLlegada,c.Proveedor ProveedorCodigo 
into #tran_imp
FROM WH_OrdenCompraDetalle b
	INNER JOIN WH_OrdenCompra c WITH(NOLOCK) ON b.CompaniaSocio = c.CompaniaSocio AND c.NumeroOrden = b.NumeroOrden  
	INNER JOIN PersonaMast d WITH(NOLOCK) ON c.Proveedor = d.Persona  
	LEFT  JOIN SatelliteCore..TBDConfigItemsArima e WITH(NOLOCK) ON b.Item = e.Item and e.Estado='A'
WHERE c.AlmacenCodigo IN('TRANSITO') AND  b.Estado IN ('PR','PE') AND c.Estado = 'AP' AND LEFT(c.NumeroOrden,3) = 'FOR' AND LEN(RTRIM(c.NumeroOrden)) = 9 
AND b.Item in (select ITEMALTERNO from #receta where material in ('I'))
ORDER BY c.NumeroOrden ASC;

;with a as (
SELECT RTRIM(b.Item) Item, RTRIM(c.NumeroOrden) NumeroOrden, RTRIM(d.NombreCompleto) Proveedor, b.CantidadPedida Cantidad, b.CantidadRecibida CantidadRecibida1, (b.CantidadPedida - b.CantidadRecibida) PendienteOC1, 
c.FechaPreparacion, b.FechaPrometida Fecha, DATEDIFF(DAY, GETDATE(), c.FechaPrometida) DiferenciaFecha,
	DATEADD(DAY, ISNULL(e.valorDecimal1,0) + ISNULL(e.valorDecimal2,0) + ISNULL(e.valorDecimal3,0) + ISNULL(e.valorDecimal4,0) + ISNULL(e.valorDecimal5,0) +  ISNULL(e.valorDecimal6,0),  c.FechaPreparacion) FechaLlegada 
	,cantidadRecibida2 = ( ----cambios walter 220726
	select sum(iif(cd.cantidadACeptada=0 and cd.cantidadRechazada=0,cd.CantidadRecibida,iif(cd.estado='AP',cantidadtransferida,abs(cd.cantidadAceptada-cd.cantidadRechazada)))) 
	from 
	WH_ControlCalidadDetalle cd  with(nolock)
	inner join WH_ControlCalidad cc with(nolock) on cc.ControlNumero=cd.controlnumero
	--where cc.NumeroOrden='0000014817' 
	where cc.NumeroOrden=b.NumeroOrden and cd.Secuencia=b.Secuencia and cd.Estado!='AN'
),c.Proveedor ProveedorCodigo 
FROM WH_OrdenCompraDetalle b 
	INNER JOIN WH_OrdenCompra c WITH(NOLOCK) ON b.CompaniaSocio = c.CompaniaSocio AND c.NumeroOrden = b.NumeroOrden  
	INNER JOIN PersonaMast d WITH(NOLOCK) ON c.Proveedor = d.Persona 
	LEFT  JOIN SatelliteCore..TBDConfigItemsArima e WITH(NOLOCK) ON b.Item = e.Item and e.Estado='A'
	WHERE  b.Estado IN ('PR','PE') AND c.Estado = 'AP' AND LEFT(c.NumeroOrden, 3) = '000' AND LEN(RTRIM(c.NumeroOrden)) = 10 
    AND b.Item in (select ITEMALTERNO from #receta where material='N')
) 
select *,cantidadRecibida2 cantidadRecibida,Cantidad-cantidadRecibida2 PendienteOC 
into #tran_nac
from a

IF OBJECT_ID('tempdb..#fechas') IS NOT NULL DROP TABLE #fechas;
select a.item,a.numeroorden,Proveedor ProveedorCodigo,rtrim(p.NombreCompleto) Proveedor,cantidadPedida,CantidadRecibida,saldocab, iif(Reprogramacion IS NULL, a.FechaPrometida,
          iif(a.FechaPrometida IS NULL, DATEADD(DAY, ISNULL(e.valorDecimal1,0) + ISNULL(e.valorDecimal2,0) + ISNULL(e.valorDecimal3,0) + ISNULL(e.valorDecimal4,0) + ISNULL(e.valorDecimal5,0) +  ISNULL(e.valorDecimal6,0),  c.FechaPreparacion)
		  ,Reprogramacion)) AS Reprogramacion
into #fechas
from (
	SELECT NumeroOrden
	,RTRIM(Item) Item, min(Estado) EstadoOrden, MIN(FechaPrometida) AS FechaPrometida
	,CONVERT(CHAR(6), FechaPrometida, 112) PeriodoCab,sum(CantidadPedida) CantidadPedida,sum(CantidadRecibida) CantidadRecibida,SUM(CantidadPedida) - SUM(CantidadRecibida) SaldoCab
	FROM WH_OrdenCompraDetalle WHERE Item in (select ITEMALTERNO from #receta where material='A') and
		(CantidadPedida - CantidadRecibida) > 0  
	GROUP BY NumeroOrden,Item,CONVERT(CHAR(6), FechaPrometida, 112)
) A
 
LEFT JOIN (
			SELECT NumeroDocumento,Item ,Estado, MAX(REPROGRAMACION) AS REPROGRAMACION
			FROM satelliteCore.dbo.tbdhistorialfechaOrdenCompra 
			WHERE ESTADO = 'A'
			GROUP BY NumeroDocumento,Item,Estado
			)
			B ON A.NumeroOrden = B.NumeroDocumento AND A.Item = B.Item and B.Estado = 'A'
INNER JOIN WH_OrdenCompra c WITH(NOLOCK) ON  c.NumeroOrden = a.NumeroOrden 
left join PersonaMast p WITH(NOLOCK)  on p.persona=c.Proveedor 
LEFT JOIN SatelliteCore..TBDConfigItemsArima e on b.Item = e.Item AND e.Id = 16
WHERE EstadoOrden not in('CO','AN') 


-- ===================================== hasta aquí la V2 · resultados 2 a 5 a tablas ==================================
BEGIN TRY
    BEGIN TRAN;
    -- resultado 2: todas las líneas sin lote con su número de componentes que faltan (Falta 0 = tiene toda la MP)
    INSERT INTO dbo.RptTorre_MP_Lineas(FechaCarga, Referencia, Linea, Item, Falta)
    SELECT @carga, ReferenciaOrigen, LineaOrigen, ItemOrigen, Falta FROM #ResGen;

    -- resultado 3: qué MP le falta a cada línea y cuánto
    INSERT INTO dbo.RptTorre_MP_Detalle(FechaCarga, Referencia, Linea, Item, SecuenciaReceta, ItemComponente,
        NombreItemComponente, FamiliaItemComponente, CantidadNecesario, StockDisponible, TieneMP, Regla)
    SELECT @carga, ReferenciaOrigen, LineaOrigen, ItemOrigen, SecuenciaReceta, ItemComponente, NombreItemComponente,
           FamiliaItemComponente, CantidadNecesario, StockDisponible, TieneMP, Regla
    FROM #ResDet;

    -- resultado 4: stock del componente o su alterno en control de calidad / tránsito
    ;with a as (select distinct ItemComponente, ITEMALTERNO from #receta)
    INSERT INTO dbo.RptTorre_MP_Alternos(FechaCarga, ItemComponente, DescItemComponente, ItemAlterno, DescItemAlterno,
        ProveedorCodigo, Proveedor, StockDisponible, AlmacenCodigo)
    select @carga, a.ItemComponente, rtrim(i2.DescripcionLocal), b.item, rtrim(i1.DescripcionLocal), b.ProveedorCodigo,
           b.ProveedorNombre, b.StockDisponible, b.almacencodigo
    from #stock b inner join a on a.ITEMALTERNO=b.Item
    left join WH_ItemMast i1 on b.ITEM=i1.Item
    left join WH_ItemMast i2 on a.ItemComponente=i2.item;

    -- resultado 5: OC abiertas (importación, nacional y con reprogramación) del componente o su alterno
    ;with a as (select distinct ItemComponente, ITEMALTERNO from #receta
    ), b as (
        select item,NumeroOrden,Proveedor,ProveedorCodigo,Cantidad CantidadPedida,CantidadRecibida,PendienteOC,FechaLlegada from #tran_imp
        union all
        select item,NumeroOrden,Proveedor,ProveedorCodigo,Cantidad,cantidadRecibida,PendienteOC,FechaLlegada from #tran_nac
        union all
        select item,NumeroOrden,Proveedor,ProveedorCodigo,CantidadPedida,cantidadRecibida,SaldoCab,Reprogramacion from #fechas
    )
    INSERT INTO dbo.RptTorre_MP_OC(FechaCarga, ItemComponente, DescItemComponente, ItemAlterno, DescItemAlterno, NumeroOrden,
        ProveedorCodigo, Proveedor, CantidadPedida, CantidadRecibida, PendienteOC, FechaLlegada)
    select @carga, a.ItemComponente, rtrim(i2.DescripcionLocal), b.item, rtrim(i1.DescripcionLocal), b.NumeroOrden,
           b.ProveedorCodigo, b.Proveedor, b.CantidadPedida, b.CantidadRecibida, b.PendienteOC, b.FechaLlegada
    from b inner join a on a.ITEMALTERNO=b.Item
    left join WH_ItemMast i1 on b.ITEM=i1.Item
    left join WH_ItemMast i2 on a.ItemComponente=i2.item;

    -- marca de carga completa: la Torre solo lee cargas con Estado OK
    INSERT INTO dbo.RptTorre_MP_Carga(FechaCarga, Desde, LineasSinLote, LineasConFalta, Segundos, Estado)
    SELECT @carga, @desde, (SELECT COUNT(*) FROM #ResGen), (SELECT COUNT(*) FROM #ResGen WHERE Falta > 0),
           DATEDIFF(SECOND, @t0, GETDATE()), 'OK';
    COMMIT;
END TRY
BEGIN CATCH
    IF @@TRANCOUNT > 0 ROLLBACK;
    THROW;
END CATCH

-- Limpieza opcional (decisión del DBA): conservar 7 días de historial
-- DELETE FROM dbo.RptTorre_MP_Lineas   WHERE FechaCarga < DATEADD(DAY, -7, @carga);
-- DELETE FROM dbo.RptTorre_MP_Detalle  WHERE FechaCarga < DATEADD(DAY, -7, @carga);
-- DELETE FROM dbo.RptTorre_MP_Alternos WHERE FechaCarga < DATEADD(DAY, -7, @carga);
-- DELETE FROM dbo.RptTorre_MP_OC       WHERE FechaCarga < DATEADD(DAY, -7, @carga);
-- DELETE FROM dbo.RptTorre_MP_Carga    WHERE FechaCarga < DATEADD(DAY, -7, @carga);
