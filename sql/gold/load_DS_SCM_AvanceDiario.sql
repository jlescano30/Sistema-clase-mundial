-- Gold: DS_SCM_AvanceDiario  (dia x turno x proceso)  -> lo que consume la Torre de Control
-- Fuentes: DS_SCM_ProduccionPersonaDia (real), DS_AsistenciaOperaciones (asistencia),
--          DS_SCM_PlanDiario (plan, desde el Excel de inputs via metadatos_origen_sharepoint)

WITH real AS (
    SELECT fecha, turno, proceso,
           SUM(unidades) AS unidades, SUM(merma) AS merma, SUM(esperada) AS esperada,
           SUM(horas) AS horas, COUNT(DISTINCT cod_persona) AS personas_produciendo,
           SUM(maquinas_usadas) AS maquinas_usadas
    FROM dbo.DS_SCM_ProduccionPersonaDia
    GROUP BY fecha, turno, proceso
),
asis AS (
    SELECT CAST(a.Fecha AS date) AS fecha,
           CASE WHEN a.HoraIngresoProgramada >= '17:00' THEN 'T2' ELSE 'T1' END AS turno,
           CASE a.CentroProceso
                WHEN 'SUTURAS - ENGASTE'   THEN 'ENGASTE'
                WHEN 'SUTURAS - ENROLLADO' THEN 'ENROLLADO_ENSOBRADO'
                WHEN 'SUTURAS - ENCAJADO'  THEN 'ENCAJADO'
                WHEN 'PLANTA - ROTULADO'   THEN 'ETIQUETADO'
                WHEN 'PLANTA ETO'          THEN 'ESTERILIZADO'
                ELSE a.CentroProceso END AS proceso,
           COUNT(*)                                             AS asignados,
           SUM(CASE WHEN a.Asistio = 1 THEN 1 ELSE 0 END)       AS presentes,
           SUM(CASE WHEN a.FaltaInjustificada = 1 THEN 1 ELSE 0 END) AS injustificados
    FROM dbo.DS_AsistenciaOperaciones a
    WHERE a.Fecha >= '2026-11-01' AND a.Area IN ('PLANTA SUTURAS', 'PLANTA - ROTULADO', 'PLANTA ETO')
    GROUP BY CAST(a.Fecha AS date),
             CASE WHEN a.HoraIngresoProgramada >= '17:00' THEN 'T2' ELSE 'T1' END,
             a.CentroProceso
)
SELECT
    COALESCE(p.fecha, r.fecha, s.fecha)       AS fecha,
    COALESCE(p.turno, r.turno, s.turno)       AS turno,
    COALESCE(p.proceso, r.proceso, s.proceso) AS proceso,
    p.unidades_plan, p.personas_plan,
    r.unidades, r.merma, r.horas, r.maquinas_usadas,
    s.asignados, s.presentes, s.injustificados,
    CASE WHEN p.unidades_plan > 0 THEN r.unidades / p.unidades_plan END AS pct_cumplimiento,
    CASE WHEN r.esperada > 0 THEN r.unidades / r.esperada END           AS eficiencia,
    CASE WHEN s.asignados > 0 THEN 1.0 * s.presentes / s.asignados END  AS pct_asistencia,
    p.personas_plan - s.presentes                                        AS brecha_personas
FROM dbo.DS_SCM_PlanDiario p
FULL JOIN real r ON r.fecha = p.fecha AND r.turno = p.turno AND r.proceso = p.proceso
FULL JOIN asis s ON s.fecha = COALESCE(p.fecha, r.fecha) AND s.turno = COALESCE(p.turno, r.turno)
                AND s.proceso = COALESCE(p.proceso, r.proceso);
