/* =====================================================================================
   PERMISOS MÍNIMOS · usuario de SOLO LECTURA torre_lector para las consultas ops (sql/ops) y las vistas ops.*
   Servidor 172.168.60.20 (ERPBD\SQLSERVER). Lo ejecuta el DBA. La contraseña se define en el servidor y se guarda
   solo en el .env de la Torre (SCM_OPS_USER / SCM_OPS_PASSWORD); NUNCA en el repo.
   Principio: SELECT objeto por objeto (no db_datareader), ningún INSERT/UPDATE/DELETE/DDL, ApplicationIntent=ReadOnly.
   Hoy la Torre usa usrData (lectura amplia); este script deja listo el reemplazo con mínimo privilegio.
   ===================================================================================== */

-- 0) Login (una vez, en master)
-- USE master;
-- CREATE LOGIN torre_lector WITH PASSWORD = '<<definir en el servidor, nunca en el repo>>', CHECK_POLICY = ON, DEFAULT_DATABASE = SatelliteCore;
-- GO

/* 1) SatelliteCore -------------------------------------------------------------------------------------- */
USE SatelliteCore;
GO
IF USER_ID('torre_lector') IS NULL CREATE USER torre_lector FOR LOGIN torre_lector;
GO
GRANT EXECUTE ON OBJECT::dbo.usp_Satelite_ReporteEngasteDigitador TO torre_lector;  -- cifra oficial (scm/satelite.py)
GRANT SELECT  ON OBJECT::dbo.TBMEngasteDigitador        TO torre_lector;  -- 01-06 engaste
GRANT SELECT  ON OBJECT::dbo.AlambresBonoCP             TO torre_lector;  -- und/h teórica (eficiencia)
GRANT SELECT  ON OBJECT::dbo.TBDEngasteAvances          TO torre_lector;  -- 05 merma
GRANT SELECT  ON OBJECT::dbo.TBMEngaste                 TO torre_lector;  -- 05 merma
GRANT SELECT  ON OBJECT::dbo.TBDRecordProdDetalle       TO torre_lector;  -- 07 acondicionado
GRANT SELECT  ON OBJECT::dbo.TBMRecordProdCabecera      TO torre_lector;  -- 07 acondicionado
GRANT SELECT  ON OBJECT::dbo.TBDConfiguracion           TO torre_lector;  -- 07 break / almuerzo
GRANT SELECT  ON OBJECT::dbo.tiemposAcond_Det           TO torre_lector;  -- 07 estándar seg/und
GRANT SELECT  ON OBJECT::dbo.TBMAcondicionadoDigitador  TO torre_lector;  -- 07 digitador de acondicionado
GRANT SELECT  ON OBJECT::dbo.TBMAsignacionArea          TO torre_lector;  -- 08 asistencia (programados)
GRANT SELECT  ON OBJECT::dbo.TBMArea                    TO torre_lector;  -- 08
GRANT SELECT  ON OBJECT::dbo.TBMCentroProceso           TO torre_lector;  -- 08
GRANT SELECT  ON OBJECT::dbo.TBMLOControlCalidad        TO torre_lector;  -- 12 entrega a almacén
GRANT SELECT  ON OBJECT::dbo.TBDLOControlCalidadDetalle TO torre_lector;  -- 12
GO

/* 2) PROD_UNILENE2 (ERP) -------------------------------------------------------------------------------- */
USE PROD_UNILENE2;
GO
IF USER_ID('torre_lector') IS NULL CREATE USER torre_lector FOR LOGIN torre_lector;
GO
GRANT SELECT ON OBJECT::dbo.EP_PROGRAMACIONLOTE   TO torre_lector;  -- OF válidas (filtro del SP), loteo
GRANT SELECT ON OBJECT::dbo.WH_ItemMast           TO torre_lector;
GRANT SELECT ON OBJECT::dbo.WH_ClaseFamilia       TO torre_lector;
GRANT SELECT ON OBJECT::dbo.WH_ClaseSubFamilia    TO torre_lector;
GRANT SELECT ON OBJECT::dbo.EP_ITEMCOMPONENTE     TO torre_lector;  -- alambre ISTAG -> und/h
GRANT SELECT ON OBJECT::dbo.EP_PEDIDO             TO torre_lector;  -- 09, 10, 12
GRANT SELECT ON OBJECT::dbo.EP_PEDIDODETALLE      TO torre_lector;
GRANT SELECT ON OBJECT::dbo.CO_TipoVenta          TO torre_lector;
GRANT SELECT ON OBJECT::dbo.WH_Kardex             TO torre_lector;  -- 09, 11
GRANT SELECT ON OBJECT::dbo.WH_TransaccionHeader  TO torre_lector;
GRANT SELECT ON OBJECT::dbo.WH_TransaccionDetalle TO torre_lector;
GRANT SELECT ON OBJECT::dbo.WH_AlmacenMast        TO torre_lector;
GRANT SELECT ON OBJECT::dbo.AS_MarcaDMS           TO torre_lector;  -- 08 marcaciones de reloj
GRANT SELECT ON OBJECT::dbo.AS_AsistenciaDiaria   TO torre_lector;  -- 08 permisos
GRANT SELECT ON OBJECT::dbo.AS_ConceptoAcceso     TO torre_lector;
GRANT SELECT ON OBJECT::dbo.EmpleadoMast          TO torre_lector;
GRANT SELECT ON OBJECT::dbo.PR_VacacionUtilizacion TO torre_lector; -- 08 vacaciones
GRANT SELECT ON OBJECT::dbo.HR_Licencias          TO torre_lector;  -- 08 licencias
-- PersonaMast: solo las columnas de enlace (código y documento). SIN nombres.
GRANT SELECT ON OBJECT::dbo.PersonaMast (Persona, Documento) TO torre_lector;
-- Solo si Gerencia autoriza mostrar nombres en la Torre interna (ops.py con_nombres=True):
-- GRANT SELECT ON OBJECT::dbo.PersonaMast (NombreCompleto) TO torre_lector;
GO

/* 3) UNILENE_REPORTEADOR -------------------------------------------------------------------------------- */
USE UNILENE_REPORTEADOR;
GO
IF USER_ID('torre_lector') IS NULL CREATE USER torre_lector FOR LOGIN torre_lector;
GO
GRANT SELECT ON OBJECT::dbo.TBMHistoricoMPFaltaante TO torre_lector;  -- 12 fecha de activación
GO

/* 4) Base de reportes con las vistas ops.* (si TI ejecuta 00_vistas_ops.sql) ------------------------------- */
-- Las vistas leen otras bases: sin firma de módulos, el usuario necesita los SELECT de arriba (cross-database
-- ownership chaining está desactivado por defecto y no se recomienda activarlo).
-- USE DM_PRODUCCION;
-- IF USER_ID('torre_lector') IS NULL CREATE USER torre_lector FOR LOGIN torre_lector;
-- GRANT SELECT ON SCHEMA::ops TO torre_lector;
-- GO

/* 5) Verificación (como torre_lector): todo debe dar 1 en SELECT y 0 en INSERT/UPDATE/DELETE ---------------- */
-- EXECUTE AS LOGIN = 'torre_lector';
-- SELECT HAS_PERMS_BY_NAME('SatelliteCore.dbo.TBMEngasteDigitador', 'OBJECT', 'SELECT') sel,
--        HAS_PERMS_BY_NAME('SatelliteCore.dbo.TBMEngasteDigitador', 'OBJECT', 'INSERT') ins,
--        HAS_PERMS_BY_NAME('PROD_UNILENE2.dbo.WH_Kardex', 'OBJECT', 'UPDATE') upd;
-- REVERT;
