/* Permisos mínimos para que la Torre lea Satélite directo (SOLO LECTURA). Lo ejecuta el DBA en SatelliteCore.
   La Torre ejecuta:
     1) EXEC dbo.usp_Satelite_ReporteEngasteDigitador @FechaInicio, @FechaFin, 'T'   -> cifra oficial por OF y día
     2) SELECT sobre dbo.TBMEngasteDigitador (mismo filtro: Estado='R', día = FechaInicio - 7 h) -> turno, máquina, probador
   El SP solo crea tablas temporales (#temp) y lee PROD_UNILENE2 (EP_ProgramacionLote, WH_ItemMast, WH_ClaseFamilia,
   WH_ClaseSubFamilia, EP_PROGRAMACIONLOTEDETALLE): con ownership chaining no hace falta dar SELECT sobre esas tablas
   si el SP y las tablas tienen el mismo dueño; si no, dar SELECT sobre ellas también. */
USE [SatelliteCore];
GO
-- Usuario recomendado: torre_lector (no usar cuentas personales ni de aplicación con escritura)
-- CREATE LOGIN torre_lector WITH PASSWORD = '<<definir en el servidor, nunca en el repo>>';
-- CREATE USER torre_lector FOR LOGIN torre_lector;
GRANT EXECUTE ON OBJECT::dbo.usp_Satelite_ReporteEngasteDigitador TO torre_lector;
GRANT SELECT  ON OBJECT::dbo.TBMEngasteDigitador TO torre_lector;
GO
