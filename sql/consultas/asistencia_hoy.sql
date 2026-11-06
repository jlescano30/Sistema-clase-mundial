-- ¿Cuántos vinieron hoy a producción? (por proceso SCM y turno)
-- Servidor: 172.168.60.28 · Base: DWH_DATASET_UNILENE · Dataset: DS_AsistenciaOperaciones
-- Mismas columnas que el AsistenciaOperaciones.csv del Hub de Datos (Datos e IA > Produccion).
-- Ojo: la asistencia de hoy se completa a medida que la gente marca. Antes de ~07:30 (T1) y ~19:30 (T2) sale incompleta.
-- En el dataset, Area = centro de costo del ReporteAsignacion (ENGASTE - TURNO 1, etc.).

DECLARE @fecha date = CAST(GETDATE() AS date);

WITH a AS (
    SELECT s.*,
        CASE
            WHEN s.CentroProceso = 'SUTURAS - ENGASTE'   AND (s.Area LIKE 'ENGASTE%' OR s.Area LIKE 'ESPECIALIDAD%') THEN 'ENGASTE'
            WHEN s.CentroProceso = 'SUTURAS - ENGASTE'   AND s.Area LIKE 'PROBADO%'  THEN 'ENGASTE (probadores)'
            WHEN s.CentroProceso = 'SUTURAS - ENROLLADO' AND s.Area NOT LIKE 'L%DER%' THEN 'ENROLLADO_ENSOBRADO'
            WHEN s.CentroProceso = 'PLANTA - ROTULADO'   THEN 'ETIQUETADO'
            WHEN s.CentroProceso = 'SUTURAS - SECADO'    AND s.Area LIKE '%SQG%'      THEN 'SELLADO_SQG'
            WHEN s.CentroProceso = 'SUTURAS - SECADO'    AND s.Area LIKE '%PGA%'      THEN 'SELLADO_SINT_ABS'
            WHEN s.CentroProceso = 'PLANTA ETO'          AND s.Area NOT LIKE '%LIDER%' THEN 'ESTERILIZADO'
            WHEN s.CentroProceso = 'SUTURAS - ENCAJADO'  THEN 'ENCAJADO'
        END AS proceso_scm,
        CASE WHEN s.Area LIKE '%TURNO 2%' OR CAST(s.HoraIngresoProgramada AS time) >= '17:00' THEN 'T2' ELSE 'T1' END AS turno
    FROM dbo.DS_AsistenciaOperaciones s
    WHERE s.Fecha = @fecha
)
SELECT proceso_scm, turno,
       SUM(Total)                                   AS programados,
       SUM(Asistio)                                 AS asistieron,      -- incluye tardanzas
       SUM(Tardanza)                                AS tardanzas,
       SUM(FaltaInjustificada)                      AS faltas_injustificadas,
       SUM(Vacaciones)                              AS vacaciones,
       SUM(DescansoMedico)                          AS descanso_medico,
       SUM(Permisos)                                AS permisos,
       SUM(CASE WHEN Marcacion IS NULL AND Vacaciones = 0 AND DescansoMedico = 0 AND Permisos = 0 THEN 1 ELSE 0 END) AS sin_marcar_aun,
       CAST(100.0 * SUM(Asistio) / NULLIF(SUM(Total) - SUM(Vacaciones), 0) AS decimal(5,1)) AS pct_asistencia
FROM a
WHERE proceso_scm IS NOT NULL
GROUP BY ROLLUP (proceso_scm, turno)
ORDER BY GROUPING(proceso_scm), proceso_scm, GROUPING(turno), turno;

-- Detalle de quién faltó hoy en un proceso (para el supervisor):
-- SELECT CodEmpleado, Empleado, Area, HoraIngresoProgramada, Marcacion, FaltaInjustificada, Vacaciones, DescansoMedico, Permisos
-- FROM dbo.DS_AsistenciaOperaciones WHERE Fecha = CAST(GETDATE() AS date) AND CentroProceso = 'SUTURAS - ENGASTE' AND Asistio = 0;


