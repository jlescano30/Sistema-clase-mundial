/* =====================================================================================
   ops · ASISTENCIA POR CENTRO DE PROCESO Y ÁREA (asistió, faltó, vacaciones, permiso, injustificado)
   Servidor 172.168.60.20 · SatelliteCore + PROD_UNILENE2 · SOLO LECTURA · Parámetros @desde, @hasta (día calendario)
   De dónde la leen los Power BI:
     - LC_Engaste[Asistencia] (centro 4) y LC_Acondicionado[Asistencia] (centro 21): esta misma lógica con EXISTS por persona.
     - Capacidad PCP[Asistencia] (centros 4, 21, 6, 10, 7, 8): misma idea con LEFT JOIN a marcaciones del año (más lenta,
       >3 min en vivo; por eso aquí se usa la versión EXISTS, que da los mismos «Asistio»: 07/11 engaste = 28).
   Programados = asignaciones del día en Satélite (TBMAsignacionArea, Estado <> 'I'; se generan 00:05 cada día).
   Asistió     = tiene marcación en el reloj (AS_MarcaDMS) ese día calendario.
   Permiso     = AS_AsistenciaDiaria con concepto FALT/PERM (01,14,22,24,SUBS) o licencia (HR_Licencias).
   Vacaciones  = PR_VacacionUtilizacion vigente. Injustificado = no marcó y no tiene permiso, licencia ni vacaciones.
   Falto       = no marcó (como la columna «Falto» de Capacidad PCP). Inasistencia LC = Σfalto_injustificado / (Σtotal − Σpermisos − Σvacaciones).
   Centros: 4 engaste · 21 enrollado/acondicionado · 6 secado · 7 encajado · 10 soporte · 8 adm · 22 impresión · 23 central
   de esterilización (agregados el 20/11/2026 para el Directorio).
   Áreas de ENGASTE (centro 4): ENGASTE - TURNO 1 / ENGASTE - TURNO 2 / ESPECIALIDAD - TURNO 1 / PROBADO TURNO 1-3 / LÍDER / DIGITACIÓN.
   Sin nombres: solo conteos (el detalle por persona se pide aparte y con autorización).
   ===================================================================================== */
-- <parametros>
DECLARE @desde date = '2026-11-02', @hasta date = '2026-11-07';
-- </parametros>
WITH asig AS (
    SELECT CAST(a.FechaAsignacion AS date)                                                   AS fecha,
           d.IdCentroProceso                                                                  AS id_centro_proceso,
           LTRIM(SUBSTRING(d.NombreCentroProceso, CHARINDEX('- ', d.NombreCentroProceso) + 2, 50)) AS centro_proceso,
           c.IdArea                                                                           AS id_area,
           LTRIM(RTRIM(REPLACE(REPLACE(c.NombreArea, CHAR(13), ''), CHAR(10), '')))           AS area,
           a.IdEmpleado
    FROM SatelliteCore.dbo.TBMAsignacionArea a WITH (NOLOCK)
    JOIN SatelliteCore.dbo.TBMArea c WITH (NOLOCK)          ON c.IdArea = a.IdArea
    JOIN SatelliteCore.dbo.TBMCentroProceso d WITH (NOLOCK) ON d.IdCentroProceso = c.IdCentroProceso
    WHERE a.Estado <> 'I'
      AND a.FechaAsignacion >= @desde AND a.FechaAsignacion < DATEADD(DAY, 1, @hasta)
      AND c.IdCentroProceso IN (4, 21, 6, 10, 7, 8, 22, 23)   -- 22 impresión (rotulado), 23 central de esterilización
      AND EXISTS (SELECT 1 FROM PROD_UNILENE2.dbo.PersonaMast b WITH (NOLOCK) WHERE b.Persona = a.IdEmpleado)
), per AS (
    SELECT s.*, f.asistio, f.permiso, f.licencia, f.vacacion
    FROM asig s
    CROSS APPLY (
        SELECT
          -- marcó en el reloj (AS_MarcaDMS) o en Vortice (personal de servicio), igual que usp_unilene_pr_listar_horario_personal;
          -- el SP no filtra la fecha en Vortice (cuenta a quien marcó alguna vez): aquí solo cuenta la marca de ese día
          asistio  = CASE WHEN EXISTS (SELECT 1 FROM PROD_UNILENE2.dbo.AS_MarcaDMS m WITH (NOLOCK)
                                       JOIN PROD_UNILENE2.dbo.PersonaMast pm WITH (NOLOCK) ON pm.Documento = m.Empleado
                                       WHERE pm.Persona = s.IdEmpleado AND m.Fecha >= s.fecha AND m.Fecha < DATEADD(DAY, 1, s.fecha))
                            OR EXISTS (SELECT 1 FROM DW_VORTICEDATA.marcacion.Historico h WITH (NOLOCK)
                                       JOIN DW_VORTICEDATA.marcacion.empleados e WITH (NOLOCK) ON e.DOCUMENTO = h.DOCUMENTO
                                       WHERE e.CodPersona = s.IdEmpleado AND h.INGRESO >= s.fecha AND h.INGRESO < DATEADD(DAY, 1, s.fecha))
                          THEN 1 ELSE 0 END,
          permiso  = CASE WHEN EXISTS (SELECT 1 FROM PROD_UNILENE2.dbo.AS_AsistenciaDiaria ad WITH (NOLOCK)
                                       JOIN PROD_UNILENE2.dbo.EmpleadoMast em WITH (NOLOCK) ON em.Empleado = ad.Empleado
                                       JOIN PROD_UNILENE2.dbo.AS_ConceptoAcceso ca WITH (NOLOCK) ON ca.ConceptoAcceso = ad.ConceptoAcceso
                                       WHERE ad.Empleado = s.IdEmpleado AND em.CompaniaSocio = '01000000'
                                         AND em.TipoPlanilla IN ('EM', 'OB', 'PR')
                                         AND ad.Fecha >= s.fecha AND ad.Fecha < DATEADD(DAY, 1, s.fecha)
                                         AND ca.ConceptoAccesoSistema IN ('FALT', 'PERM')
                                         AND ad.ConceptoAcceso IN ('01', '14', '22', '24', 'SUBS'))
                          THEN 1 ELSE 0 END,
          licencia = CASE WHEN EXISTS (SELECT 1 FROM PROD_UNILENE2.dbo.HR_Licencias l WITH (NOLOCK)
                                       WHERE l.Empleado = s.IdEmpleado AND l.CompanyOwner = '01000000'
                                         AND l.FechaInicio < DATEADD(DAY, 1, s.fecha) AND l.FechaFinal >= s.fecha)
                          THEN 1 ELSE 0 END,
          vacacion = CASE WHEN EXISTS (SELECT 1 FROM PROD_UNILENE2.dbo.PR_VacacionUtilizacion v WITH (NOLOCK)
                                       WHERE v.Empleado = s.IdEmpleado AND v.CompaniaSocio = '01000000'
                                         AND v.FechaInicio < DATEADD(DAY, 1, s.fecha) AND v.FechaFin >= s.fecha)
                          THEN 1 ELSE 0 END
    ) f
)
SELECT fecha, id_centro_proceso, centro_proceso, id_area, area,
       CASE WHEN id_centro_proceso = 4 AND area LIKE 'PROBADO%' THEN 'PROBADO'
            WHEN id_centro_proceso = 4  THEN 'ENGASTE'
            WHEN id_centro_proceso = 21 THEN 'ACONDICIONADO'
            WHEN id_centro_proceso = 7  THEN 'ENCAJADO'
            WHEN id_centro_proceso = 6  THEN 'SECADO_SELLADO'
            WHEN id_centro_proceso = 10 THEN 'SOPORTE'
            WHEN id_centro_proceso = 8  THEN 'ADMINISTRACION'
            WHEN id_centro_proceso = 22 THEN 'IMPRESION'
            WHEN id_centro_proceso = 23 THEN 'ESTERILIZACION' END                          AS proceso_scm,
       COUNT(*)                                                                             AS programados,
       SUM(asistio)                                                                         AS asistio,
       SUM(1 - asistio)                                                                     AS falto,
       SUM(CASE WHEN asistio = 0 AND vacacion = 1 THEN 1 ELSE 0 END)                        AS vacaciones,
       SUM(CASE WHEN asistio = 0 AND vacacion = 0 AND (permiso = 1 OR licencia = 1) THEN 1 ELSE 0 END) AS permisos,
       SUM(CASE WHEN asistio = 0 AND vacacion = 0 AND permiso = 0 AND licencia = 0 THEN 1 ELSE 0 END) AS injustificados
FROM per
GROUP BY fecha, id_centro_proceso, centro_proceso, id_area, area
ORDER BY fecha, id_centro_proceso, id_area;
