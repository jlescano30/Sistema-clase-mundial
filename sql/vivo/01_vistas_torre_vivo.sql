/* NOTA 08/11/2026: para el seguimiento diario usar sql/ops/00_vistas_ops.sql (esquema ops). torre.vw_produccion_registro
   agrupa el engaste por FechaEngaste (día calendario, como Power BI) y Estado <> 'E', y NO cuadra con el SP de Satélite
   (día 07:00–06:59). Ver docs/16_Queries_PowerBI_en_SQL.md. Se conserva porque scm/vivo.py la referencia. */
/* =====================================================================================
   TORRE DE CONTROL · VISTAS "EN VIVO" (producción digitada en SatelliteCore)
   Servidor: 172.168.60.20 (SatelliteCore + PROD_UNILENE2)
   Base de reportes: DM_PRODUCCION (sugerida, igual que DM_VENTAS / DM_COMPRAS), esquema torre
   Ejecuta: DBA / TI. Solo crea VISTAS de lectura: no modifica ni borra datos de producción.

   Por qué vistas y no la consulta de Grafana:
   - Grafana tiene fechas fijas (hoy / ayer / mes) dentro del SQL. Una vista a nivel REGISTRO
     acepta cualquier rango: la Torre envía WHERE fecha BETWEEN @desde AND @hasta
     (hoy, ayer, hace 7 días, semana pasada, mes anterior o fechas exactas).
   - Una sola vista de producción (UNION de los 3 orígenes) + una de merma de engaste + una de personas.
     Así el dashboard hace una sola consulta por clic y todas las etapas usan las mismas reglas.
   - Eficiencia = Σcantidad / Σcantidad_esperada (engaste, igual que Grafana) o
     Σseg_estandar / Σseg_reales (enrollado, igual que Grafana). Nunca promediar eficiencias.
   - CAST(x AS date) en el WHERE sigue usando índices (SQL Server lo trata como sargable).
   ===================================================================================== */

-- 0) Una sola vez
-- CREATE DATABASE DM_PRODUCCION;
-- GO
USE DM_PRODUCCION;
GO
IF SCHEMA_ID('torre') IS NULL EXEC('CREATE SCHEMA torre');
GO

/* -------------------------------------------------------------------------------------
   1) torre.vw_produccion_registro: un registro digitado = una fila
   Columnas: fecha, proceso, turno, hora, cod_persona, lote, item, cantidad, minutos,
             cantidad_esperada, seg_estandar, seg_reales, merma, registrado
   Turno: T2 si el registro empieza a las 19 h o más, o antes de las 6 h; si no, T1
   (T1 07-17 + HE 17-20, T2 21-05; misma regla que scm.run).
   ------------------------------------------------------------------------------------- */
CREATE OR ALTER VIEW torre.vw_produccion_registro AS
-- ENGASTE (TBMEngasteDigitador): cantidad, tiempo y estándar und/h por alambre y simple/doble aguja
SELECT
    CAST(ED.FechaEngaste AS date)                                   AS fecha,
    CAST('ENGASTE' AS varchar(20))                                  AS proceso,
    CAST(CASE WHEN DATEPART(hour, ED.FechaInicio) >= 19 OR DATEPART(hour, ED.FechaInicio) < 6
              THEN 'T2' ELSE 'T1' END AS char(2))                   AS turno,
    DATEPART(hour, ED.FechaInicio)                                  AS hora,
    CAST(ED.CodEngastador AS varchar(20))                           AS cod_persona,
    CAST(RTRIM(ED.OrdenFabricacion) AS varchar(30))                 AS lote,
    CAST(RTRIM(PL.Item) AS varchar(40))                             AS item,
    CAST(ED.Cantidad AS int)                                        AS cantidad,
    DATEDIFF(MINUTE, ED.FechaInicio, ED.FechaFin)                   AS minutos,
    CAST(DATEDIFF(MINUTE, ED.FechaInicio, ED.FechaFin) * STD.und_h / 60.0 AS decimal(18,2)) AS cantidad_esperada,
    CAST(NULL AS decimal(18,2))                                     AS seg_estandar,
    CAST(NULL AS decimal(18,2))                                     AS seg_reales,
    CAST(NULL AS decimal(18,2))                                     AS merma,
    ED.FechaInicio                                                  AS registrado
FROM SatelliteCore.dbo.TBMEngasteDigitador ED WITH (NOLOCK)
OUTER APPLY (SELECT TOP 1 P.Item FROM PROD_UNILENE2.dbo.EP_PROGRAMACIONLOTE P WITH (NOLOCK)
             WHERE P.NumeroLote = ED.OrdenFabricacion) PL
OUTER APPLY (   -- TOP 1: evita duplicar la cantidad si el ítem tiene más de un componente ISTAG
    SELECT TOP 1 ISNULL(B.[Und_h_Teórica], B2.[Und_h_Teórica]) AS und_h
    FROM PROD_UNILENE2.dbo.wh_itemmast I WITH (NOLOCK)
    JOIN PROD_UNILENE2.dbo.EP_ITEMCOMPONENTE R WITH (NOLOCK) ON R.ITEM = I.Item AND R.ITEMCOMPONENTE LIKE 'ISTAG%'
    JOIN PROD_UNILENE2.dbo.wh_itemmast I2 WITH (NOLOCK) ON I2.Item = R.ITEMCOMPONENTE
    LEFT JOIN SatelliteCore.dbo.AlambresBonoCP B WITH (NOLOCK)
           ON CAST(SUBSTRING(I2.NumeroDeParte, 10, 3) / 100.000 AS decimal(10,3)) = B.Alambre_mm
          AND IIF(SUBSTRING(I.NumeroDeParte, 18, 1) = 'B', 'SI', 'NO') = B.Doble_Aguja
    LEFT JOIN SatelliteCore.dbo.AlambresBonoCP B2 WITH (NOLOCK)
           ON CAST(SUBSTRING(I2.NumeroDeParte, 10, 3) / 100.000 AS decimal(10,3)) + 0.01 = B2.Alambre_mm
          AND IIF(SUBSTRING(I.NumeroDeParte, 18, 1) = 'B', 'SI', 'NO') = B2.Doble_Aguja
    WHERE I.Item = PL.Item AND I.Item LIKE 'PS%'
) STD
WHERE ED.Estado <> 'E' AND ED.CodEngastador <> 24205

UNION ALL
-- ACONDICIONADO (TBMAcondicionadoDigitador): cantidad y merma de sobre
SELECT
    CAST(A.FechaProduccion AS date), 'ACONDICIONADO', CAST(NULL AS char(2)), CAST(NULL AS int),
    CAST(A.CodigoSellador AS varchar(20)), CAST(NULL AS varchar(30)), CAST(NULL AS varchar(40)),
    CAST(A.Cantidad AS int), CAST(NULL AS int), CAST(NULL AS decimal(18,2)),
    CAST(NULL AS decimal(18,2)), CAST(NULL AS decimal(18,2)),
    CAST(A.MermaSobre AS decimal(18,2)), CAST(NULL AS datetime)
FROM SatelliteCore.dbo.TBMAcondicionadoDigitador A WITH (NOLOCK)
WHERE A.Estado <> 'E' AND A.CodigoSellador <> 24205

UNION ALL
-- RECORD DE PRODUCCIÓN (TBMRecordProdCabecera/Detalle): ENR enrollado, ENS ensobrado, ALU alupol, ETI etiquetado
-- y cualquier otra actividad que exista (sale con su código para descubrirla).
SELECT
    CAST(C.Fecha AS date),
    CAST(CASE RTRIM(D.Actividad) WHEN 'ENR' THEN 'ENROLLADO' WHEN 'ENS' THEN 'ENSOBRADO'
                                 WHEN 'ALU' THEN 'ALUPOL'    WHEN 'ETI' THEN 'ETIQUETADO'
                                 ELSE RTRIM(D.Actividad) END AS varchar(20)),
    CAST(CASE WHEN DATEPART(hour, D.HoraInicio) >= 19 OR DATEPART(hour, D.HoraInicio) < 6 THEN 'T2' ELSE 'T1' END AS char(2)),
    DATEPART(hour, D.HoraInicio),
    CAST(C.CODIGO AS varchar(20)),
    CAST(RTRIM(D.OrdenFabricacion) AS varchar(30)),
    CAST(RTRIM(PL.Item) AS varchar(40)),
    CAST(D.Cantidad AS int),
    DATEDIFF(MINUTE, D.HoraInicio, D.HoraFin),
    CAST(NULL AS decimal(18,2)),
    CAST(CASE WHEN RTRIM(D.Actividad) = 'ENR' THEN D.Cantidad * TA.Enrrollado END AS decimal(18,2)),   -- tiempo estándar ganado
    CAST(CASE WHEN RTRIM(D.Actividad) = 'ENR' AND TA.Enrrollado IS NOT NULL
              THEN DATEDIFF(SECOND, D.HoraInicio, D.HoraFin) END AS decimal(18,2)),                    -- tiempo real
    CAST(NULL AS decimal(18,2)),
    D.HoraInicio
FROM SatelliteCore.dbo.TBMRecordProdCabecera C WITH (NOLOCK)
JOIN SatelliteCore.dbo.TBDRecordProdDetalle D WITH (NOLOCK) ON D.IdRecordProdCabecera = C.IdRecordProdCabecera
OUTER APPLY (SELECT TOP 1 P.Item FROM PROD_UNILENE2.dbo.EP_PROGRAMACIONLOTE P WITH (NOLOCK)
             WHERE P.NumeroLote = D.OrdenFabricacion) PL
OUTER APPLY (SELECT TOP 1 T.Enrrollado
             FROM PROD_UNILENE2.dbo.wh_itemmast I WITH (NOLOCK)
             JOIN SatelliteCore.dbo.tiemposAcond_Det T WITH (NOLOCK) ON SUBSTRING(I.NumeroDeParte, 3, 10) = T.codsutcorto
             WHERE I.Item = PL.Item) TA
WHERE D.Estado = 'R';
GO

/* -------------------------------------------------------------------------------------
   2) torre.vw_merma_engaste: avances de engaste con merma (TBDEngasteAvances)
   % merma = Σmerma / (Σcantidad + Σmerma), igual que Grafana
   ------------------------------------------------------------------------------------- */
CREATE OR ALTER VIEW torre.vw_merma_engaste AS
SELECT CAST(EA.FechaInicio AS date)        AS fecha,
       CAST(E.CodPersona AS varchar(20))   AS cod_persona,
       CAST(EA.Cantidad AS int)            AS cantidad,
       CAST(EA.Merma AS int)               AS merma
FROM SatelliteCore.dbo.TBDEngasteAvances EA WITH (NOLOCK)
JOIN SatelliteCore.dbo.TBMEngaste E WITH (NOLOCK) ON E.Id = EA.IdEngaste;
GO

/* -------------------------------------------------------------------------------------
   3) torre.vw_persona: nombre para mostrar en la Torre (uso interno; NO se envía a la IA)
   ------------------------------------------------------------------------------------- */
CREATE OR ALTER VIEW torre.vw_persona AS
SELECT CAST(PM.Persona AS varchar(20)) AS cod_persona, PM.NombreCompleto AS nombre
FROM PROD_UNILENE2.dbo.PersonaMast PM WITH (NOLOCK)
WHERE PM.Persona <> 24205;
GO

/* -------------------------------------------------------------------------------------
   4) torre.vw_produccion_dia: resumen diario por proceso y turno (Power BI / Grafana / Excel)
   ------------------------------------------------------------------------------------- */
CREATE OR ALTER VIEW torre.vw_produccion_dia AS
SELECT fecha, proceso, turno,
       SUM(cantidad)                 AS cantidad,
       COUNT(DISTINCT cod_persona)   AS personas,
       SUM(minutos)                  AS minutos,
       SUM(cantidad_esperada)        AS cantidad_esperada,
       SUM(seg_estandar)             AS seg_estandar,
       SUM(seg_reales)               AS seg_reales,
       SUM(merma)                    AS merma,
       MAX(registrado)               AS ultimo_registro
FROM torre.vw_produccion_registro
GROUP BY fecha, proceso, turno;
GO

/* -------------------------------------------------------------------------------------
   5) Usuario de SOLO LECTURA para la Torre (nunca escribe ni borra)
   Cross-database: la vista lee SatelliteCore y PROD_UNILENE2, por eso el usuario
   necesita lectura también ahí (db_datareader = solo SELECT).
   ------------------------------------------------------------------------------------- */
-- USE master;    CREATE LOGIN torre_lector WITH PASSWORD = '<<generar en TI, guardar en .env>>', CHECK_POLICY = ON;
-- USE DM_PRODUCCION;  CREATE USER torre_lector FOR LOGIN torre_lector; GRANT SELECT ON SCHEMA::torre TO torre_lector;
-- USE SatelliteCore;  CREATE USER torre_lector FOR LOGIN torre_lector; ALTER ROLE db_datareader ADD MEMBER torre_lector;
-- USE PROD_UNILENE2;  CREATE USER torre_lector FOR LOGIN torre_lector; ALTER ROLE db_datareader ADD MEMBER torre_lector;

/* -------------------------------------------------------------------------------------
   6) Pruebas (deben cuadrar con Grafana)
   ------------------------------------------------------------------------------------- */
-- Engaste ayer: debe dar lo mismo que la suma "Engaste Ayer" del panel de Grafana
-- SELECT proceso, SUM(cantidad) cantidad, COUNT(DISTINCT cod_persona) personas,
--        SUM(cantidad)*1.0/NULLIF(SUM(cantidad_esperada),0) eficiencia
-- FROM torre.vw_produccion_registro WHERE fecha = CAST(DATEADD(day,-1,GETDATE()) AS date) GROUP BY proceso;
--
-- ¿Qué otras actividades existen en el record (sellado SQG, esterilizado, encajado...)?
-- SELECT RTRIM(Actividad) actividad, COUNT(*) registros, MIN(C.Fecha) desde, MAX(C.Fecha) hasta
-- FROM SatelliteCore.dbo.TBDRecordProdDetalle D JOIN SatelliteCore.dbo.TBMRecordProdCabecera C
--   ON C.IdRecordProdCabecera = D.IdRecordProdCabecera GROUP BY RTRIM(Actividad) ORDER BY 2 DESC;
