/* =====================================================================================
   ESQUEMA ops · VISTAS DE SEGUIMIENTO OPERATIVO EN VIVO (para que TI las cree en una BD de reportes)
   Servidor: 172.168.60.20 (ERPBD\SQLSERVER) · Base sugerida: DM_PRODUCCION (la misma de las vistas torre.*)
   Ejecuta: DBA / TI. Solo crea VISTAS de lectura sobre SatelliteCore, PROD_UNILENE2 y UNILENE_REPORTEADOR.
   NO lo ejecuta la Torre ni este repo: hoy scm/ops.py corre los .sql de esta carpeta directo (01..12).
   Cuando existan estas vistas, cada .sql equivale a un SELECT ... FROM ops.vw_* WHERE <rango> GROUP BY ...

   Relación con sql/vivo/01_vistas_torre_vivo.sql (torre.*):
     - torre.vw_produccion_registro usa FechaEngaste (día CALENDARIO, igual que Power BI), Estado <> 'E' y turno T1/T2.
     - ops.* usa el día de SATÉLITE (FechaInicio − 7 h), Estado = 'R' y las OF válidas del SP oficial
       -> cuadra exacto con dbo.usp_Satelite_ReporteEngasteDigitador. Para el seguimiento diario usar ops.*.
     - torre.vw_persona (nombres) no se replica: ops.* solo expone códigos.
   Rendimiento: filtrar engaste por fecha_inicio (sargable), p. ej.
       WHERE fecha_inicio >= DATEADD(HOUR, 7, CAST(@desde AS datetime)) AND fecha_inicio < DATEADD(HOUR, 31, CAST(@hasta AS datetime))
   ===================================================================================== */

-- 0) Una sola vez
-- CREATE DATABASE DM_PRODUCCION;
-- GO
USE DM_PRODUCCION;
GO
IF SCHEMA_ID('ops') IS NULL EXEC('CREATE SCHEMA ops');
GO

/* 1) Engaste: un registro digitado = una fila (día y filtros del SP de Satélite) ------------------------------ */
CREATE OR ALTER VIEW ops.vw_engaste_registro AS
SELECT CAST(DATEADD(HOUR, -7, ed.FechaInicio) AS date)                                       AS fecha,
       CAST(ed.FechaEngaste AS date)                                                          AS fecha_calendario,
       CAST(CASE WHEN DATEPART(HOUR, ed.FechaInicio) BETWEEN 7 AND 18 THEN 'DIA' ELSE 'NOCHE' END AS varchar(5)) AS turno,
       DATEPART(HOUR, ed.FechaInicio)                                                         AS hora,
       ed.FechaInicio                                                                         AS fecha_inicio,
       ed.FechaFin                                                                            AS fecha_fin,
       CAST(RTRIM(ed.OrdenFabricacion) AS varchar(30))                                        AS orden_fabricacion,
       CAST(RTRIM(im.Item) AS varchar(40))                                                    AS item,
       CAST(ed.CodEngastador AS varchar(20))                                                  AS cod_engastador,
       CAST(ed.CodProbador AS varchar(20))                                                    AS cod_probador,
       mq.maquina,
       UPPER(LTRIM(RTRIM(ISNULL(ed.CodMaquinaProbado, ''))))                                  AS maquina_probado,
       ed.Cantidad                                                                            AS cantidad,
       DATEDIFF(MINUTE, ed.FechaInicio, ed.FechaFin)                                          AS minutos,
       std.und_h,
       CAST(DATEDIFF(MINUTE, ed.FechaInicio, ed.FechaFin) * std.und_h / 60.0 AS decimal(18,2)) AS cantidad_esperada,
       CAST(CASE WHEN ed.TipoProceso = 'P' THEN 'PRODUCCION' ELSE 'REPROCESO' END AS varchar(12)) AS tipo_proceso,
       ed.FechaRegistro                                                                       AS registrado
FROM SatelliteCore.dbo.TBMEngasteDigitador ed WITH (NOLOCK)
JOIN PROD_UNILENE2.dbo.EP_ProgramacionLote pl WITH (NOLOCK) ON pl.NumeroLote = ed.OrdenFabricacion
JOIN PROD_UNILENE2.dbo.WH_ItemMast im WITH (NOLOCK)         ON im.Item = pl.Item
JOIN PROD_UNILENE2.dbo.WH_ClaseFamilia cf WITH (NOLOCK)     ON cf.Linea = im.Linea AND cf.Familia = im.Familia
JOIN PROD_UNILENE2.dbo.WH_ClaseSubFamilia csf WITH (NOLOCK) ON csf.Linea = im.Linea AND csf.Familia = im.Familia
                                                           AND csf.SubFamilia = im.SubFamilia
CROSS APPLY (SELECT UPPER(LTRIM(RTRIM(ISNULL(ed.CodMaquinaEngaste, '')))) AS cruda) m0
CROSS APPLY (SELECT CASE WHEN PATINDEX('%[0-9]%', m0.cruda) > 0
                         THEN SUBSTRING(m0.cruda, PATINDEX('%[0-9]%', m0.cruda), 10) END AS s) m1
CROSS APPLY (SELECT TRY_CAST(LEFT(m1.s, PATINDEX('%[^0-9]%', m1.s + 'x') - 1) AS int) AS n) m2
CROSS APPLY (SELECT CAST(CASE WHEN m0.cruda IN ('', 'SN', 'PORT1', 'PORT02') OR m0.cruda LIKE 'PREP%' THEN NULL
                              WHEN m0.cruda = 'PGEN-15' THEN 'PGEN-15'
                              WHEN LEN(m0.cruda) > 3 AND m0.cruda NOT LIKE '%[^0-9]%' THEN NULL
                              WHEN m2.n IS NULL OR m2.n = 0 THEN NULL
                              ELSE 'PREE-' + CASE WHEN m2.n < 10 THEN '0' ELSE '' END + CAST(m2.n AS varchar(5))
                         END AS varchar(10)) AS maquina) mq
OUTER APPLY (SELECT TOP 1 ISNULL(b.[Und_h_Teórica], b2.[Und_h_Teórica]) AS und_h
             FROM PROD_UNILENE2.dbo.EP_ITEMCOMPONENTE r WITH (NOLOCK)
             JOIN PROD_UNILENE2.dbo.WH_ItemMast i2 WITH (NOLOCK) ON i2.Item = r.ITEMCOMPONENTE
             LEFT JOIN SatelliteCore.dbo.AlambresBonoCP b WITH (NOLOCK)
                    ON CAST(SUBSTRING(i2.NumeroDeParte, 10, 3) / 100.000 AS decimal(10,3)) = b.Alambre_mm
                   AND IIF(SUBSTRING(im.NumeroDeParte, 18, 1) = 'B', 'SI', 'NO') = b.Doble_Aguja
             LEFT JOIN SatelliteCore.dbo.AlambresBonoCP b2 WITH (NOLOCK)
                    ON CAST(SUBSTRING(i2.NumeroDeParte, 10, 3) / 100.000 AS decimal(10,3)) + 0.01 = b2.Alambre_mm
                   AND IIF(SUBSTRING(im.NumeroDeParte, 18, 1) = 'B', 'SI', 'NO') = b2.Doble_Aguja
             WHERE r.ITEM = im.Item AND r.ITEMCOMPONENTE LIKE 'ISTAG%' AND im.Item LIKE 'PS%'
             ORDER BY CASE WHEN ISNULL(b.[Und_h_Teórica], b2.[Und_h_Teórica]) IS NULL THEN 1 ELSE 0 END) std
WHERE ed.Estado = 'R';
GO

/* 2) Engaste por día y turno (= 01_engaste_dia_turno.sql) -------------------------------------------------- */
CREATE OR ALTER VIEW ops.vw_engaste_dia_turno AS
SELECT fecha, turno, SUM(cantidad) AS cantidad, COUNT(*) AS registros,
       COUNT(DISTINCT cod_engastador) AS engastadores, COUNT(DISTINCT cod_probador) AS probadores,
       COUNT(DISTINCT maquina) AS maquinas, SUM(minutos) AS minutos,
       SUM(CASE WHEN und_h IS NOT NULL THEN cantidad END) AS cantidad_con_estandar,
       SUM(cantidad_esperada) AS cantidad_esperada, MAX(registrado) AS ultimo_registro
FROM ops.vw_engaste_registro
GROUP BY fecha, turno;
GO

/* 3) Merma de engaste (= 05_merma_engaste.sql) ------------------------------------------------------------- */
CREATE OR ALTER VIEW ops.vw_merma_engaste AS
SELECT CAST(DATEADD(HOUR, -7, ea.FechaInicio) AS date) AS fecha, CAST(ea.FechaInicio AS date) AS fecha_calendario,
       ea.FechaInicio AS fecha_inicio, CAST(e.CodPersona AS varchar(20)) AS cod_engastador,
       ea.Cantidad AS cantidad, ea.Merma AS merma
FROM SatelliteCore.dbo.TBDEngasteAvances ea WITH (NOLOCK)
JOIN SatelliteCore.dbo.TBMEngaste e WITH (NOLOCK) ON e.Id = ea.IdEngaste
WHERE ea.Estado = 'I';
GO

/* 4) Acondicionado: record de producción con segundos netos y cantidad esperada (= 07, fuente 1) -------------- */
CREATE OR ALTER VIEW ops.vw_acondicionado_registro AS
WITH rp AS (
    SELECT CAST(rc.Fecha AS date) AS fecha,
           CAST(CASE RTRIM(rd.Actividad) WHEN 'ALU' THEN 'Ensobrado AluPol' WHEN 'ENR' THEN 'Enrollado'
                                         WHEN 'ETI' THEN 'Etiquetado AluPol' WHEN 'ENS' THEN 'Ensobrado'
                                         ELSE RTRIM(rd.Actividad) END AS varchar(30)) AS actividad,
           CAST(RTRIM(rd.OrdenFabricacion) AS varchar(30)) AS orden_fabricacion,
           CAST(rc.Codigo AS varchar(20)) AS cod_persona, rd.Cantidad AS cantidad, ISNULL(rd.Merma, 0) AS merma,
           CAST(rd.HoraInicio AS time) AS hi, CAST(rd.HoraFin AS time) AS hf,
           DATEDIFF(SECOND, rd.HoraInicio, rd.HoraFin) AS seg_brutos, ISNULL(rd.Tiempo, 0) * 60.0 AS seg_interrupcion,
           CASE RTRIM(rd.Actividad) WHEN 'ALU' THEN tad.Ensobrado_Alupol WHEN 'ENR' THEN tad.Enrrollado
                                    WHEN 'ETI' THEN tad.Etiquetado_Alupol WHEN 'ENS' THEN tad.Ensobrado END AS seg_std_und,
           br.bi, br.bf, br.ai, br.af
    FROM SatelliteCore.dbo.TBDRecordProdDetalle rd WITH (NOLOCK)
    JOIN SatelliteCore.dbo.TBMRecordProdCabecera rc WITH (NOLOCK) ON rc.IdRecordProdCabecera = rd.IdRecordProdCabecera
    OUTER APPLY (SELECT TOP 1 im.NumeroDeParte
                 FROM PROD_UNILENE2.dbo.EP_PROGRAMACIONLOTE pl WITH (NOLOCK)
                 JOIN PROD_UNILENE2.dbo.WH_ItemMast im WITH (NOLOCK) ON RTRIM(im.Item) = RTRIM(pl.Item)
                 WHERE CAST(pl.NUMEROLOTE AS varchar(30)) = CAST(rd.OrdenFabricacion AS varchar(30))) it
    OUTER APPLY (SELECT TOP 1 t.Enrrollado, t.Ensobrado, t.Ensobrado_Alupol, t.Etiquetado_Alupol
                 FROM SatelliteCore.dbo.tiemposAcond_Det t WITH (NOLOCK)
                 WHERE SUBSTRING(t.codsutcorto, 1, 5) = SUBSTRING(it.NumeroDeParte, 3, 5)
                   AND SUBSTRING(t.codsutcorto, 6, 5) = SUBSTRING(it.NumeroDeParte, 8, 5)) tad
    LEFT JOIN SatelliteCore.dbo.TBDConfiguracion cfg WITH (NOLOCK)
           ON cfg.IdConfiguracion = 78 AND cfg.Grupo = 'CONFIGURACION_BREAK_ALMUERZO' AND cfg.id = rc.Break_Almuerzo
    OUTER APPLY (SELECT CASE WHEN CHARINDEX('/', cfg.ValorTexto1) > 0
                             THEN CONVERT(time, SUBSTRING(cfg.ValorTexto1, 1, CHARINDEX('/', cfg.ValorTexto1) - 1)) END AS bi,
                        CASE WHEN CHARINDEX('/', cfg.ValorTexto1) > 0
                             THEN CONVERT(time, SUBSTRING(cfg.ValorTexto1, CHARINDEX('/', cfg.ValorTexto1) + 1, 50)) END AS ai) b0
    OUTER APPLY (SELECT b0.bi, DATEADD(MINUTE, cfg.valorentero1, b0.bi) AS bf,
                        b0.ai, DATEADD(MINUTE, cfg.valorentero2, b0.ai) AS af) br
    WHERE rd.Estado <> 'E' AND ISNULL(rd.Cantidad, 0) > 0
)
SELECT fecha, actividad, orden_fabricacion, cod_persona, cantidad, merma, seg_std_und,
       n.seg_netos,
       CAST(CASE WHEN seg_std_und > 0 THEN n.seg_netos * 1.0 / seg_std_und END AS decimal(18,2)) AS cantidad_esperada
FROM rp
CROSS APPLY (SELECT seg_brutos
       - CASE WHEN bi IS NOT NULL AND bi < hf AND bf > hi
              THEN DATEDIFF(SECOND, CASE WHEN bi > hi THEN bi ELSE hi END, CASE WHEN bf < hf THEN bf ELSE hf END) ELSE 0 END
       - CASE WHEN ai IS NOT NULL AND ai < hf AND af > hi
              THEN DATEDIFF(SECOND, CASE WHEN ai > hi THEN ai ELSE hi END, CASE WHEN af < hf THEN af ELSE hf END) ELSE 0 END
       - seg_interrupcion AS seg_netos) n;
GO

/* 5) Digitador de acondicionado / sellado (= 07, fuente 2; Capacidad PCP lo llama «Enrollado») --------------- */
CREATE OR ALTER VIEW ops.vw_acondicionado_digitador AS
SELECT CAST(a.FechaProduccion AS date) AS fecha, CAST(RTRIM(a.OrdenFabricacion) AS varchar(30)) AS orden_fabricacion,
       CAST(a.CodigoSellador AS varchar(20)) AS cod_persona, a.Cantidad AS cantidad, ISNULL(a.MermaSobre, 0) AS merma,
       a.Cantidad - ISNULL(a.MermaSobre, 0) AS cantidad_neta, a.FechaRegistro AS registrado
FROM SatelliteCore.dbo.TBMAcondicionadoDigitador a WITH (NOLOCK)
WHERE a.Estado <> 'E';
GO

/* 6) Asistencia: una persona asignada en un día = una fila (= 08_asistencia_area.sql, sin agrupar) ----------- */
CREATE OR ALTER VIEW ops.vw_asistencia_persona_dia AS
WITH asig AS (
    SELECT CAST(a.FechaAsignacion AS date) AS fecha, d.IdCentroProceso AS id_centro_proceso,
           LTRIM(SUBSTRING(d.NombreCentroProceso, CHARINDEX('- ', d.NombreCentroProceso) + 2, 50)) AS centro_proceso,
           c.IdArea AS id_area, LTRIM(RTRIM(REPLACE(REPLACE(c.NombreArea, CHAR(13), ''), CHAR(10), ''))) AS area,
           a.IdEmpleado
    FROM SatelliteCore.dbo.TBMAsignacionArea a WITH (NOLOCK)
    JOIN SatelliteCore.dbo.TBMArea c WITH (NOLOCK)          ON c.IdArea = a.IdArea
    JOIN SatelliteCore.dbo.TBMCentroProceso d WITH (NOLOCK) ON d.IdCentroProceso = c.IdCentroProceso
    WHERE a.Estado <> 'I' AND c.IdCentroProceso IN (4, 21, 6, 10, 7, 8)
      AND EXISTS (SELECT 1 FROM PROD_UNILENE2.dbo.PersonaMast b WITH (NOLOCK) WHERE b.Persona = a.IdEmpleado)
)
SELECT s.fecha, s.id_centro_proceso, s.centro_proceso, s.id_area, s.area,
       CASE WHEN s.id_centro_proceso = 4 AND s.area LIKE 'PROBADO%' THEN 'PROBADO' WHEN s.id_centro_proceso = 4 THEN 'ENGASTE'
            WHEN s.id_centro_proceso = 21 THEN 'ACONDICIONADO' WHEN s.id_centro_proceso = 7 THEN 'ENCAJADO'
            WHEN s.id_centro_proceso = 6 THEN 'SECADO_SELLADO' WHEN s.id_centro_proceso = 10 THEN 'SOPORTE'
            WHEN s.id_centro_proceso = 8 THEN 'ADMINISTRACION' END AS proceso_scm,
       CAST(s.IdEmpleado AS varchar(20)) AS cod_persona,
       f.asistio, f.permiso, f.licencia, f.vacacion,
       CASE WHEN f.asistio = 0 AND f.vacacion = 0 AND f.permiso = 0 AND f.licencia = 0 THEN 1 ELSE 0 END AS injustificado
FROM asig s
CROSS APPLY (
    SELECT
      asistio  = CASE WHEN EXISTS (SELECT 1 FROM PROD_UNILENE2.dbo.AS_MarcaDMS m WITH (NOLOCK)
                                   JOIN PROD_UNILENE2.dbo.PersonaMast pm WITH (NOLOCK) ON pm.Documento = m.Empleado
                                   WHERE pm.Persona = s.IdEmpleado AND m.Fecha >= s.fecha AND m.Fecha < DATEADD(DAY, 1, s.fecha))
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
) f;
GO

/* 7) Pedidos ingresados por día y tipo de venta (= 10_pedidos_ingresados.sql) ------------------------------- */
CREATE OR ALTER VIEW ops.vw_pedidos_ingresados_dia AS
SELECT CAST(ep.FECHAPREPARACION AS date) AS fecha, ep.TIPOVENTA AS id_tipo_venta,
       CASE WHEN RTRIM(tv.DescripcionLocal) IN ('Servicios', 'Refacturación', 'Venta Muestra', 'Venta Online',
                                               'Venta Consignacion', 'Venta Online Referido') THEN 'Compra Directa'
            WHEN RTRIM(tv.DescripcionLocal) = 'Vent. Horizontal produc.' THEN 'Venta Horizontal'
            ELSE RTRIM(tv.DescripcionLocal) END AS tipo_venta,
       SUM(epd.CANTIDADPEDIDA) AS cantidad_pedida, COUNT(DISTINCT ep.PEDIDONUMERO) AS pedidos
FROM PROD_UNILENE2.dbo.EP_PEDIDODETALLE epd WITH (NOLOCK)
JOIN PROD_UNILENE2.dbo.EP_PEDIDO ep WITH (NOLOCK)
  ON epd.COMPANIASOCIO = ep.COMPANIASOCIO AND epd.PEDIDONUMERO = ep.PEDIDONUMERO AND ep.ESTADO = 'AP'
JOIN PROD_UNILENE2.dbo.WH_ItemMast im WITH (NOLOCK)
  ON RTRIM(epd.ITEM) = RTRIM(im.Item) AND im.Familia IN ('MC', 'SC', 'SD', 'SO', 'SP', 'SR', 'ST', 'SV', 'MD') AND im.Linea = 'P'
LEFT JOIN PROD_UNILENE2.dbo.CO_TipoVenta tv WITH (NOLOCK) ON tv.TipoVenta = ep.TIPOVENTA
GROUP BY CAST(ep.FECHAPREPARACION AS date), ep.TIPOVENTA, tv.DescripcionLocal;
GO

/* 8) Producido (PRI -> CONTRCALID) y entregado a almacén (CCI -> almacenes PT) por día (= 11) ---------------- */
CREATE OR ALTER VIEW ops.vw_kardex_produccion_dia AS
SELECT CAST(K.Fecha AS date) AS fecha,
       CAST(CASE WHEN TH.TransaccionCodigo = 'PRI' THEN 'PRODUCIDA_CC' ELSE 'ENTREGADA_ALMACEN' END AS varchar(20)) AS movimiento,
       RTRIM(K.AlmacenCodigo) AS almacen, SUM(K.Cantidad) AS cantidad, COUNT(DISTINCT TD.Lote) AS lotes
FROM PROD_UNILENE2.dbo.WH_Kardex K WITH (NOLOCK)
JOIN PROD_UNILENE2.dbo.WH_TransaccionHeader TH WITH (NOLOCK)
  ON K.ReferenciaCompaniaSocio = TH.CompaniaSocio AND K.ReferenciaTipoDocumento = TH.TipoDocumento
 AND K.ReferenciaNumeroDocumento = TH.NumeroDocumento
JOIN PROD_UNILENE2.dbo.WH_TransaccionDetalle TD WITH (NOLOCK)
  ON TD.CompaniaSocio = K.ReferenciaCompaniaSocio AND TD.TipoDocumento = K.ReferenciaTipoDocumento
 AND TD.NumeroDocumento = K.ReferenciaNumeroDocumento AND TD.Secuencia = K.ReferenciaSecuencia
JOIN PROD_UNILENE2.dbo.WH_ItemMast IM WITH (NOLOCK)   ON K.Item = IM.Item
JOIN PROD_UNILENE2.dbo.WH_AlmacenMast AM WITH (NOLOCK) ON K.AlmacenCodigo = AM.AlmacenCodigo
WHERE AM.CompaniaSocio = '01000000' AND TH.Estado = 'PR' AND TH.TipoDocumento = 'NI' AND TD.Lote IS NOT NULL
  AND ((TH.TransaccionCodigo = 'PRI' AND RTRIM(K.AlmacenCodigo) = 'CONTRCALID')
    OR (TH.TransaccionCodigo = 'CCI' AND RTRIM(K.AlmacenCodigo) IN ('ALMPRT', 'ALMLICIT', 'ALMSD', 'ALMDRO', 'ALMMAT', 'ALMPRO')))
  AND IM.Familia IN ('MC', 'SC', 'SD', 'SO', 'SP', 'SR', 'ST', 'SV', 'MD') AND IM.Linea = 'P'
GROUP BY CAST(K.Fecha AS date), CASE WHEN TH.TransaccionCodigo = 'PRI' THEN 'PRODUCIDA_CC' ELSE 'ENTREGADA_ALMACEN' END,
         RTRIM(K.AlmacenCodigo);
GO

/* 9) Pendiente de producción al cierre de cada día (= 09_pendiente_produccion.sql) -------------------------- */
CREATE OR ALTER VIEW ops.vw_pendiente_produccion_dia AS
WITH BD AS (
    SELECT CAST(p.FECHAPREPARACION AS date) AS FechaPedido, p.PEDIDONUMERO, epl.NUMEROLOTE AS OrdenFabricacion,
           pd.ITEM AS CodItem, CAST(pd.CANTIDADPEDIDA AS int) AS CantidadPedida,
           k.FechaEntregada, CAST(k.CantidadEntregada AS int) AS CantidadEntregada
    FROM PROD_UNILENE2.dbo.EP_PEDIDODETALLE pd WITH (NOLOCK)
    JOIN PROD_UNILENE2.dbo.EP_PEDIDO p WITH (NOLOCK)
      ON pd.COMPANIASOCIO = p.COMPANIASOCIO AND pd.PEDIDONUMERO = p.PEDIDONUMERO
     AND p.FECHAPREPARACION >= '2026-01-01' AND p.ESTADO <> 'AN'
    LEFT JOIN PROD_UNILENE2.dbo.EP_PROGRAMACIONLOTE epl WITH (NOLOCK) ON epl.NUMEROLOTE = pd.NUMEROLOTE
    LEFT JOIN (
        SELECT K.Item AS CodItem, TD.Lote AS OrdenFabricacion, K.Fecha AS FechaEntregada, K.Cantidad AS CantidadEntregada
        FROM PROD_UNILENE2.dbo.WH_Kardex K WITH (NOLOCK)
        JOIN PROD_UNILENE2.dbo.WH_AlmacenMast AM WITH (NOLOCK)
          ON K.AlmacenCodigo = AM.AlmacenCodigo AND AM.CompaniaSocio = '01000000'
         AND K.AlmacenCodigo IN ('ALMPRT', 'ALMLICIT', 'ALMSD', 'ALMDRO', 'ALMMAT', 'ALMPRO')
        JOIN PROD_UNILENE2.dbo.WH_TransaccionHeader TH WITH (NOLOCK)
          ON K.ReferenciaCompaniaSocio = TH.CompaniaSocio AND K.ReferenciaTipoDocumento = TH.TipoDocumento
         AND K.ReferenciaNumeroDocumento = TH.NumeroDocumento
         AND TH.Estado = 'PR' AND TH.TipoDocumento = 'NI' AND TH.TransaccionCodigo = 'CCI'
        JOIN PROD_UNILENE2.dbo.WH_TransaccionDetalle TD WITH (NOLOCK)
          ON TD.CompaniaSocio = K.ReferenciaCompaniaSocio AND TD.TipoDocumento = K.ReferenciaTipoDocumento
         AND TD.NumeroDocumento = K.ReferenciaNumeroDocumento AND TD.Secuencia = K.ReferenciaSecuencia AND TD.Lote IS NOT NULL
        JOIN PROD_UNILENE2.dbo.WH_ItemMast IM WITH (NOLOCK)
          ON K.Item = IM.Item AND IM.Linea = 'P' AND IM.Familia IN ('MC', 'SC', 'SD', 'SO', 'SP', 'SR', 'ST', 'SV', 'MD')
        WHERE K.Fecha >= '2025-10-01'   -- recorte de rendimiento (mismo resultado)
    ) k ON epl.ITEM = k.CodItem AND epl.NUMEROLOTE = k.OrdenFabricacion
    JOIN PROD_UNILENE2.dbo.WH_ItemMast IM WITH (NOLOCK)
      ON pd.ITEM = IM.Item AND IM.Linea = 'P' AND IM.Familia IN ('MC', 'SC', 'SD', 'SO', 'SP', 'SR', 'ST', 'SV', 'MD')
),
pedidos AS (
    SELECT FechaPedido AS Fecha, SUM(CantidadPedida) AS CantidadPedida
    FROM (SELECT FechaPedido, PEDIDONUMERO, OrdenFabricacion, CodItem, MAX(CantidadPedida) AS CantidadPedida
          FROM BD GROUP BY FechaPedido, PEDIDONUMERO, OrdenFabricacion, CodItem) x
    GROUP BY FechaPedido
),
entregas AS (
    SELECT CAST(FechaEntregada AS date) AS Fecha, SUM(CantidadEntregada) AS CantidadEntregada
    FROM BD WHERE FechaEntregada IS NOT NULL GROUP BY CAST(FechaEntregada AS date)
),
fechas AS (
    SELECT TOP (DATEDIFF(DAY, '2025-10-01', GETDATE()) + 1)
           DATEADD(DAY, ROW_NUMBER() OVER (ORDER BY (SELECT NULL)) - 1, CAST('2025-10-01' AS date)) AS Fecha
    FROM sys.all_objects a CROSS JOIN sys.all_objects b
)
SELECT f.Fecha AS fecha,
       ISNULL(p.CantidadPedida, 0) AS pedida_en_el_dia, ISNULL(e.CantidadEntregada, 0) AS entregada_en_el_dia,
       SUM(ISNULL(p.CantidadPedida, 0)) OVER (ORDER BY f.Fecha ROWS UNBOUNDED PRECEDING)
     - SUM(ISNULL(e.CantidadEntregada, 0)) OVER (ORDER BY f.Fecha ROWS UNBOUNDED PRECEDING) AS pendiente_al_cierre
FROM fechas f
LEFT JOIN pedidos p  ON p.Fecha = f.Fecha
LEFT JOIN entregas e ON e.Fecha = f.Fecha;
GO

/* 10) Tiempos pedido -> activación -> loteo -> entrega (= 12_tiempos_activacion.sql, sin recorte de fechas) --- */
CREATE OR ALTER VIEW ops.vw_tiempos_pedido AS
WITH lineas AS (
    SELECT pl.PEDIDONUMERO AS pedido, pl.ITEM AS item, pl.NUMEROLOTE AS orden_fabricacion, pl.REFERENCIANUMERO AS lote,
           pe.FECHAPREPARACION AS fecha_pedido, pl.FECHAPRODUCCION AS fecha_loteo,
           CAST(pl.CANTIDADPROGRAMADA AS int) AS cantidad, pe.TIPOVENTA AS tipo_venta
    FROM PROD_UNILENE2.dbo.EP_PROGRAMACIONLOTE pl WITH (NOLOCK)
    JOIN PROD_UNILENE2.dbo.EP_PEDIDO pe WITH (NOLOCK) ON pe.PEDIDONUMERO = pl.PEDIDONUMERO
    WHERE pl.COMPANIASOCIO = '01000000' AND pl.ESTADO <> 'AN' AND pe.FECHAPREPARACION >= '2024-01-01'
    UNION ALL
    SELECT epd.PEDIDONUMERO, epd.ITEMGENERICO, NULL, NULL, ep.FECHAPREPARACION, NULL, CAST(epd.CANTIDADPEDIDA AS int), ep.TIPOVENTA
    FROM PROD_UNILENE2.dbo.EP_PEDIDODETALLE epd WITH (NOLOCK)
    JOIN PROD_UNILENE2.dbo.EP_PEDIDO ep WITH (NOLOCK)
      ON epd.COMPANIASOCIO = ep.COMPANIASOCIO AND epd.PEDIDONUMERO = ep.PEDIDONUMERO
    WHERE ep.COMPANIASOCIO = '01000000' AND ep.ESTADO = 'AP' AND epd.CANTIDADPEDIDA - epd.CANTIDADPROGRAMADA > 0
      AND ep.FECHAPREPARACION >= '2024-01-01'
)
SELECT l.pedido, l.item, l.orden_fabricacion, l.tipo_venta, l.cantidad,
       CAST(l.fecha_pedido AS date) AS fecha_pedido,
       CAST(ISNULL(act.fecha_activacion, l.fecha_pedido) AS date) AS fecha_activacion,
       CAST(l.fecha_loteo AS date) AS fecha_loteo,
       CAST(cc.fecha_entrega_almacen AS date) AS fecha_entrega_almacen
FROM lineas l
JOIN PROD_UNILENE2.dbo.WH_ItemMast im WITH (NOLOCK)
  ON im.Item = l.item AND im.Linea = 'P' AND im.Familia IN ('MC', 'SC', 'SD', 'SO', 'SP', 'SR', 'ST', 'SV', 'MD')
OUTER APPLY (SELECT MAX(mf.FechaRegistro) AS fecha_activacion
             FROM UNILENE_REPORTEADOR.dbo.TBMHistoricoMPFaltaante mf WITH (NOLOCK)
             WHERE mf.PEDIDONUMERO = l.pedido AND mf.Item = l.item) act
OUTER APPLY (SELECT MAX(cd.FechaTraslado) AS fecha_entrega_almacen
             FROM SatelliteCore.dbo.TBMLOControlCalidad c WITH (NOLOCK)
             JOIN SatelliteCore.dbo.TBDLOControlCalidadDetalle cd WITH (NOLOCK) ON cd.ControlNumero = c.ControlNumero
             WHERE l.lote IS NOT NULL AND c.Lote = l.lote) cc;
GO

/* Pruebas (deben cuadrar con el SP de Satélite) ---------------------------------------------------------- */
-- SELECT fecha, SUM(cantidad) FROM ops.vw_engaste_registro
--  WHERE fecha_inicio >= '2026-11-02T07:00' AND fecha_inicio < '2026-11-08T07:00' GROUP BY fecha ORDER BY fecha;
-- EXEC SatelliteCore.dbo.usp_Satelite_ReporteEngasteDigitador '2026-11-02', '2026-11-07', 'T';
--   (08/11/2026: 02/11 85 001 · 03/11 109 454 · 04/11 110 439 · 05/11 106 487 · 06/11 97 715)
