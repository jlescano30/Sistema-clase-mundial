/* Informe Power BI : Capacidad PCP
   Tabla del modelo  : Engaste
   Origen            : Sql.Database("ERPBD\SQLSERVER", "SatelliteCore")  (ERPBD\SQLSERVER = 172.168.60.20)
   .pbix modificado  : 2026-11-03 11:50
   Extraído          : 2026-11-08 con scripts/extraer_queries_pbix.py (pbixray). SQL nativo tal cual, sin cambios.
   SOLO LECTURA: no ejecutar nada que escriba en producción. */

select 
	ED.OrdenFabricacion,
	cast(format( ED.fechaengaste,'yyyyMMdd') as int) FechaEngaste,
	sum(ED.Cantidad) CantidadProbada
from SatelliteCore.dbo.TBMEngasteDigitador ED WITH (NOLOCK)
where ED.estado!='E' and ED.fechaengaste>='2026-05-01'
group by 
ED.OrdenFabricacion,
	cast(format( ED.fechaengaste,'yyyyMMdd') as int)
union
select 
	x.OrdFabricacion, 
	CAST(format(IIF (DATEPART(HOUR, d.FechaEngaste) BETWEEN 0 AND 5, DATEADD(DAY, -1, d.FechaEngaste), d.FechaEngaste),'yyyyMMdd') as int) FechaEngaste,
	x.CantidadProbada
from (SELECT 
	b.CodPersona, 
	b.OrdFabricacion, 
	--a.dado, 
	SUM(a.Cantidad) CantidadProbada, 
	SUM(a.Merma) CantidadMermaProbado, 
	SUM(a.MermaMesa) CantidadMermaMesa, 
	a.UsuarioRegistro Probador, 
	b.Id IdAsignacion
FROM TBDEngasteAvances a with (nolock)
INNER JOIN TBMEngaste b with (nolock) ON b.Id = a.IdEngaste 
WHERE a.Estado = 'I' and a.FechaHoraRegistro between '2026-01-01' and '2026-04-30'
GROUP BY 
	CAST(a.FechaHoraRegistro AS DATE), 
	b.CodPersona, 
	b.OrdFabricacion, 
	a.UsuarioRegistro, 
	b.Id ) x
INNER JOIN PROD_UNILENE2..EP_ProgramacionLote b with (nolock) 
	ON b.CompaniaSocio = '01000000' AND b.NumeroLote = x.OrdFabricacion 
INNER JOIN PROD_UNILENE2..WH_ItemMast c with (nolock) 
	ON c.Item = b.Item 
INNER JOIN (SELECT 
	IdEngaste, 
	min(FechaHora) FechaEngaste 
FROM dbo.TBDEngaste a with (nolock)
WHERE Evento = 'I'
group by IdEngaste) d
	ON d.IdEngaste=x.idasignacion
--order by 1 desc
