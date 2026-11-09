/* =====================================================================================================================
   PCP en Base de Datos · 03 · Roles y permisos
   pcp_registro : la API web (y PCP) — lee todo el esquema y solo INSERT/UPDATE en tablas de registro. Sin DELETE ni DDL.
   pcp_lector   : Power BI, Torre de Control, analistas — SELECT sobre el esquema pcp (tablas y vistas).
   Los catálogos (área, turno, máquina, canal…) los mantiene el DBA o el dueño de datos; la app no los modifica,
   salvo pcp.maquina.operativa vía pcp.maquina_estado_dia (registro diario).
   ===================================================================================================================== */
IF DATABASE_PRINCIPAL_ID('pcp_registro') IS NULL CREATE ROLE pcp_registro;
IF DATABASE_PRINCIPAL_ID('pcp_lector')   IS NULL CREATE ROLE pcp_lector;
GO

GRANT SELECT ON SCHEMA::pcp TO pcp_lector;
GRANT SELECT ON SCHEMA::pcp TO pcp_registro;

-- Registro diario de las áreas
GRANT INSERT, UPDATE ON pcp.registro_area_dia    TO pcp_registro;
GRANT INSERT, UPDATE ON pcp.asistencia_area_dia  TO pcp_registro;
GRANT INSERT, UPDATE ON pcp.maquina_estado_dia   TO pcp_registro;
-- Lo que carga PCP (foto de backlog, programa, metas, plan de capacidad)
GRANT INSERT, UPDATE ON pcp.backlog_foto         TO pcp_registro;
GRANT INSERT, UPDATE ON pcp.backlog_foto_detalle TO pcp_registro;
GRANT INSERT, UPDATE ON pcp.backlog_estado       TO pcp_registro;
GRANT INSERT, UPDATE ON pcp.programa_dia         TO pcp_registro;
GRANT INSERT, UPDATE ON pcp.meta_dia             TO pcp_registro;
GRANT INSERT, UPDATE ON pcp.meta_mes             TO pcp_registro;
GRANT INSERT, UPDATE ON pcp.plan_capacidad_dia   TO pcp_registro;
GRANT INSERT, UPDATE ON pcp.capacidad_dado       TO pcp_registro;
-- Al registrar el estado del día, la API refleja en el catálogo si la máquina queda operativa (solo esas columnas)
GRANT UPDATE (operativa, modificado_en) ON pcp.maquina TO pcp_registro;
GO

/* ---------- Usuario de la app (el DBA lo crea; la contraseña NO va en este archivo ni en git, solo en .env) ----------
-- En master:
--   CREATE LOGIN scm_pcp_app WITH PASSWORD = '<definir el DBA>', CHECK_POLICY = ON;
-- En la base:
--   CREATE USER scm_pcp_app FOR LOGIN scm_pcp_app WITH DEFAULT_SCHEMA = pcp;
--   ALTER ROLE pcp_registro ADD MEMBER scm_pcp_app;
-- Lectores (Power BI / Torre):
--   ALTER ROLE pcp_lector ADD MEMBER <usuario_powerbi>;
-- .env del servidor de la app:
--   SCM_PCP_DB_URL=mssql+pyodbc://scm_pcp_app:<clave>@172.168.60.28/DWH_DATASET_UNILENE?driver=ODBC+Driver+18+for+SQL+Server&TrustServerCertificate=yes
*/
