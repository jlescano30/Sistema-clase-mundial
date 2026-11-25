/* =====================================================================================================================
   PCP en Base de Datos · 04 · «Anular» el programa del día (borrado LÓGICO, nunca físico)
   Lo corre el DBA UNA vez en 172.168.60.28 cuando la Torre use SQL Server para el PCP (SCM_PCP_DB_URL).
   - Solo AGREGA dos columnas nulas; no borra ni cambia datos.
   - La fila anulada queda en la tabla con quién y cuándo la anuló; la Torre y el «debimos» sugerido la ignoran.
   - En SQLite (data/pcp.db) la app agrega estas columnas sola al arrancar.
   ===================================================================================================================== */
IF COL_LENGTH('pcp.programa_dia', 'anulado_por') IS NULL
    ALTER TABLE pcp.programa_dia ADD anulado_por VARCHAR(120) NULL;
IF COL_LENGTH('pcp.programa_dia', 'anulado_en') IS NULL
    ALTER TABLE pcp.programa_dia ADD anulado_en DATETIME2(0) NULL;
GO

-- Vista para Power BI / auditoría: programa vigente (sin anulados)
CREATE OR ALTER VIEW pcp.v_programa_vigente AS
SELECT id, fecha, etapa_codigo, canal_codigo, familia_codigo, cantidad, horas_programadas, horas_instaladas, maquinas,
       creado_por, creado_en, modificado_en
FROM pcp.programa_dia
WHERE anulado_en IS NULL;
GO
