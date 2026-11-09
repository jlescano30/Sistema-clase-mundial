/* Informe Power BI : Capacidad PCP
   Tabla del modelo  : Asistencia
   Origen            : Sql.Database("ERPBD\SQLSERVER", "SatelliteCore")  (ERPBD\SQLSERVER = 172.168.60.20)
   .pbix modificado  : 2026-11-03 11:50
   Extraído          : 2026-11-08 con scripts/extraer_queries_pbix.py (pbixray). SQL nativo tal cual, sin cambios.
   SOLO LECTURA: no ejecutar nada que escriba en producción. */

SELECT CONVERT(INT, CONVERT(CHAR(8), a.FechaAsignacion, 112)) Fecha,
	d.IdCentroCosto,
	CASE WHEN c.IdCentroProceso=4 THEN 1
		WHEN c.IdCentroProceso=21 THEN 2
		WHEN c.IdCentroProceso=7 THEN 3
		WHEN c.IdCentroProceso=6 THEN 4
		WHEN c.IdCentroProceso=10 THEN 5
		WHEN c.IdCentroProceso=8 THEN 6
		ELSE c.IdCentroProceso
		END as IdClasificacionArea,
	SUBSTRING(d.NombreCentroProceso,CHARINDEX('- ',d.NombreCentroProceso)+2,50) NombreCentroProceso,
	c.IdArea,
	c.NombreArea as Descripcion, 
	count(1) Total,
	count(Marcaciones.fecha)Asistio,
	count(1)- count(Marcaciones.fecha) Falto,
	count(p.Empleado)+count(l.Empleado) Permisos, 
	count(v.Empleado) Vacaciones,
	count(1)- count(Marcaciones.fecha) - count(p.Empleado) - count(l.Empleado) - count(v.Empleado)  Injustificados 
FROM TBMAsignacionArea a 
INNER JOIN PROD_UNILENE2..PersonaMast b With (Nolock) ON b.Persona=a.IdEmpleado
INNER JOIN TBMArea c With (Nolock) ON a.IdArea=c.IdArea
INNER JOIN TBMCentroProceso d With (Nolock) ON c.IdCentroProceso=d.IdCentroProceso
LEFT JOIN (select distinct p.persona,CONVERT(INT, format(fecha,'yyyyMMdd'))fecha from prod_unilene2..AS_MarcaDMS m With (Nolock) Inner join prod_unilene2..personamast p With (Nolock) on m.empleado=p.Documento WHERE  year(fecha)>=2026) Marcaciones
	on a.IdEmpleado=Marcaciones.Persona 
	and CONVERT(INT, format(a.FechaAsignacion,'yyyyMMdd'))=Marcaciones.fecha
LEFT JOIN (
	SELECT 
		EmpleadoMast.Empleado,
		AS_AsistenciaDiaria.Fecha,
		sum(as_asistenciadiaria.CantidadReal) AS Justificaciones
	FROM prod_unilene2..PersonaMast With (Nolock)
	INNER JOIN prod_unilene2..EmpleadoMast With (Nolock) 
		ON EmpleadoMast.Empleado = PersonaMast.Persona 
	INNER JOIN prod_unilene2..as_asistenciadiaria With (Nolock) 
		ON EmpleadoMast.Empleado = as_asistenciadiaria.Empleado 
	INNER JOIN prod_unilene2..as_conceptoacceso With (Nolock) 
		ON as_asistenciadiaria.conceptoacceso = as_conceptoacceso.conceptoacceso
	WHERE 
		EmpleadoMast.CompaniaSocio = '01000000'  
		AND EmpleadoMast.TipoPlanilla IN ('EM','OB','PR') 
		AND EmpleadoMast.LocaciondePago = 'S' or 'S' = 'S'  AND EmpleadoMast.CentroCostos = 'S' or 'S' = 'S'
		AND AS_AsistenciaDiaria.Fecha >= '2026-01-01 00:00:00.000' 
		AND as_conceptoacceso.conceptoaccesosistema in ('FALT','PERM')
		AND as_asistenciadiaria.ConceptoAcceso IN ('01','14','22','24','SUBS')
	group by EmpleadoMast.Empleado, EmpleadoMast.CompaniaSocio, EmpleadoMast.TipoPlanilla,EmpleadoMast.LocaciondePago, EmpleadoMast.CentroCostos, EmpleadoMast.Sucursal,EmpleadoMast.TipoHorario,
	as_asistenciadiaria.conceptoacceso,
	AS_AsistenciaDiaria.Fecha) P ON b.Persona=P.Empleado and CONVERT(date, a.FechaAsignacion)=P.FECHA
		LEFT JOIN (SELECT PR_VacacionUtilizacion.Empleado, PR_VacacionUtilizacion.FechaInicio, PR_VacacionUtilizacion.FechaFin
	FROM prod_unilene2..PR_VacacionUtilizacion With (Nolock) WHERE --PR_VacacionUtilizacion.Empleado = 16233 and
	PR_VacacionUtilizacion.CompaniaSocio = '01000000'
	And FechaInicio>='2026-01-01 00:00:00.000') v  on b.Persona=v.Empleado and (CONVERT(date, a.FechaAsignacion)>=v.FechaInicio and CONVERT(date, a.FechaAsignacion)<=v.FechaFin)
		LEFT JOIN (select Empleado,tipolicencia,fechainicio,FechaFinal
	--INTO #Licencias
	from prod_unilene2..HR_Licencias
	where companyOwner = '01000000'
	And FechaInicio>='2026-01-01 00:00:00.000') l  on a.IdEmpleado=l.Empleado and (CONVERT(date, a.fechaasignacion)>=l.FechaInicio and CONVERT(date, a.fechaasignacion)<=l.FechaFinal)
	WHERE a.Estado <> 'I' AND a.FechaAsignacion >= '20260101' and c.IdCentroProceso in (4,21,6,10,7,8)
	GROUP BY CONVERT(INT, CONVERT(CHAR(8), a.FechaAsignacion, 112)),d.IdCentroCosto,CASE WHEN c.IdCentroProceso=4 THEN 1
		WHEN c.IdCentroProceso=21 THEN 2
		WHEN c.IdCentroProceso=7 THEN 3
		WHEN c.IdCentroProceso=6 THEN 4
		WHEN c.IdCentroProceso=10 THEN 5
		WHEN c.IdCentroProceso=8 THEN 6
		ELSE c.IdCentroProceso
		END, c.IdArea ,d.NombreCentroProceso,c.NombreArea
	--ORDER BY d.NombreCentroProceso,c.NombreArea ASC
