/* =====================================================================================
   ops · CICLO DE VIDA DE FABRICACIÓN POR OF (programación → dispensación → engaste → acondicionado → esterilizado →
         secado → control de calidad → PT). Una fila por orden de fabricación con lo acumulado en cada etapa.
   Servidor 172.168.60.20 · SatelliteCore + PROD_UNILENE2 · SOLO LECTURA · Parámetros @desde (inicio del periodo), @hasta
   Universo: OF con movimiento desde @desde en programación, dispensación, engaste, acondicionado o secado.
   Llave común = OrdenFabricacion (211xxxxx o PExxxx-26) = EP_ProgramacionLote.NumeroLote = lote del Kardex.
   Etapas (mismas tablas que las pantallas de Satélite; las cantidades son acumuladas de TODA la vida de la OF):
     plan          EP_ProgramacionLote.CantidadProgramada (01000000)
     programado    TBDDividirProgramacion Estado A (programación masiva; vive desde el 12/11/2026)
     dispensado    TBDDispensacionHistorica, hebra/aguja (lote HE/AG), Estado AP (hasta ene-2026) o PR (hoy)
                   fecha_disp_empaque = material de empaque / insumo (lote ME / IN) para acondicionado; las OF de México con
                   semiterminado engastado en China solo dispensan empaque (no hebra/aguja)
     engastado     TBMEngasteDigitador Estado R, TipoProceso P, día FechaInicio − 7 h (= SP usp_Satelite_ReporteEngasteDigitador 'P')
     acondicionado TBMAcondicionadoDigitador Estado R, TipoProceso P, Cantidad (= pantalla Satélite con filtro Producción)
     esterilizado  lo acondicionado cuyo ciclo (TBMEsterilizacionProgramacion) ya inició (PRO/EST/DET/FIN)
     secado        SecadoRecepcionDet (recepción del secado)
     en_cc         recibido en control de calidad aún no aceptado (TBMLOControlCalidad + WH_ControlCalidad, ≠ AN)
     pt            Kardex NI/CCI a almacenes de PT (= «Cantidad Entregada Almacén»)
   ===================================================================================== */
-- <parametros>
DECLARE @desde date = '2026-11-02', @hasta date = '2026-11-13';
-- </parametros>
WITH ofs AS (
    SELECT OrdenFabricacion AS of_ FROM SatelliteCore.dbo.TBDDividirProgramacion WITH (NOLOCK)
     WHERE Estado = 'A' AND FechaInicio >= @desde AND FechaInicio < DATEADD(DAY, 1, @hasta)
    UNION SELECT OrdenFabricacion FROM SatelliteCore.dbo.TBDDispensacionHistorica WITH (NOLOCK)
     WHERE Estado IN ('AP', 'PR') AND LEFT(Lote, 2) IN ('HE', 'AG')
       AND ISNULL(FechaAprobacion, FechaRegistro) >= @desde AND ISNULL(FechaAprobacion, FechaRegistro) < DATEADD(DAY, 1, @hasta)
    UNION SELECT OrdenFabricacion FROM SatelliteCore.dbo.TBMEngasteDigitador WITH (NOLOCK)
     WHERE Estado = 'R' AND TipoProceso = 'P'
       AND FechaInicio >= DATEADD(HOUR, 7, CAST(@desde AS datetime)) AND FechaInicio < DATEADD(HOUR, 31, CAST(@hasta AS datetime))
    UNION SELECT OrdenFabricacion FROM SatelliteCore.dbo.TBMAcondicionadoDigitador WITH (NOLOCK)
     WHERE Estado = 'R' AND FechaProduccion >= @desde AND FechaProduccion < DATEADD(DAY, 1, @hasta)
    UNION SELECT Lote FROM SatelliteCore.dbo.SecadoRecepcionDet WITH (NOLOCK)
     WHERE FechaRecepcionado >= @desde AND FechaRecepcionado < DATEADD(DAY, 1, @hasta)
), base AS (SELECT DISTINCT RTRIM(of_) AS of_ FROM ofs WHERE of_ IS NOT NULL AND RTRIM(of_) <> ''),
pr AS (SELECT d.OrdenFabricacion AS of_, SUM(d.Cantidad) AS programado, MIN(d.FechaInicio) AS fecha_programada
       FROM SatelliteCore.dbo.TBDDividirProgramacion d WITH (NOLOCK) JOIN base ON base.of_ = d.OrdenFabricacion
       WHERE d.Estado = 'A' GROUP BY d.OrdenFabricacion),
di AS (SELECT h.OrdenFabricacion AS of_,
              MIN(CASE WHEN LEFT(h.Lote, 2) IN ('HE', 'AG') THEN ISNULL(h.FechaAprobacion, h.FechaRegistro) END) AS fecha_dispensado,
              MIN(CASE WHEN LEFT(h.Lote, 2) IN ('ME', 'IN') THEN ISNULL(h.FechaAprobacion, h.FechaRegistro) END) AS fecha_disp_empaque
       FROM SatelliteCore.dbo.TBDDispensacionHistorica h WITH (NOLOCK) JOIN base ON base.of_ = h.OrdenFabricacion
       WHERE h.Estado IN ('AP', 'PR') AND LEFT(h.Lote, 2) IN ('HE', 'AG', 'ME', 'IN') GROUP BY h.OrdenFabricacion),
en AS (SELECT e.OrdenFabricacion AS of_, SUM(e.Cantidad) AS engastado,
              MIN(CAST(DATEADD(HOUR, -7, e.FechaInicio) AS date)) AS fecha_ini_engaste,
              MAX(CAST(DATEADD(HOUR, -7, e.FechaInicio) AS date)) AS fecha_ult_engaste
       FROM SatelliteCore.dbo.TBMEngasteDigitador e WITH (NOLOCK) JOIN base ON base.of_ = e.OrdenFabricacion
       WHERE e.Estado = 'R' AND e.TipoProceso = 'P' GROUP BY e.OrdenFabricacion),
ac AS (SELECT a.OrdenFabricacion AS of_,
              SUM(CASE WHEN a.TipoProceso = 'P' THEN a.Cantidad ELSE 0 END) AS acondicionado,   -- = pantalla Satélite, filtro Producción
              SUM(CASE WHEN a.TipoProceso = 'P' AND m.IdEsterilizacion IS NOT NULL THEN a.Cantidad ELSE 0 END) AS esterilizado,
              MIN(a.FechaProduccion) AS fecha_ini_acond, MAX(a.FechaProduccion) AS fecha_ult_acond,
              MAX(m.HoraInicio) AS fecha_esterilizado
       FROM SatelliteCore.dbo.TBMAcondicionadoDigitador a WITH (NOLOCK) JOIN base ON base.of_ = a.OrdenFabricacion
       LEFT JOIN SatelliteCore.dbo.TBMEsterilizacionProgramacion m WITH (NOLOCK)      -- un ciclo por IdEsterilizacion
              ON m.IdEsterilizacion = a.IdEsterializacion AND m.Estado IN ('PRO', 'EST', 'DET', 'FIN') AND m.HoraInicio IS NOT NULL
       WHERE a.Estado = 'R' GROUP BY a.OrdenFabricacion),
se AS (SELECT s.Lote AS of_, SUM(s.Cantidad) AS secado, MAX(s.FechaRecepcionado) AS fecha_secado
       FROM SatelliteCore.dbo.SecadoRecepcionDet s WITH (NOLOCK) JOIN base ON base.of_ = s.Lote GROUP BY s.Lote),
ccd AS (SELECT RTRIM(cd.Lote) AS of_, cd.ControlNumero, SUM(cd.CantidadRecibida) AS recibida, MAX(ca.FechaPreparacion) AS fecha_cc
        FROM PROD_UNILENE2.dbo.WH_ControlCalidad ca WITH (NOLOCK)
        JOIN PROD_UNILENE2.dbo.WH_ControlCalidadDetalle cd WITH (NOLOCK) ON cd.ControlNumero = ca.ControlNumero
        WHERE ca.ReferenciaTipo = 'OF' AND ca.Estado <> 'AN' AND ca.FechaPreparacion >= DATEADD(MONTH, -3, @desde)
        GROUP BY RTRIM(cd.Lote), cd.ControlNumero),
cc AS (SELECT ccd.of_, SUM(ccd.recibida) - SUM(ISNULL(x.aceptada, 0)) AS en_cc, MAX(ccd.fecha_cc) AS fecha_cc
       FROM ccd JOIN base ON base.of_ = ccd.of_
       JOIN SatelliteCore.dbo.TBMLOControlCalidad c WITH (NOLOCK) ON c.ControlNumero = ccd.ControlNumero
       LEFT JOIN (SELECT z.IdControl, z.ControlNumero, SUM(z.CantidadAceptada) AS aceptada
                  FROM SatelliteCore.dbo.TBDLOControlCalidadDetalle z WITH (NOLOCK) GROUP BY z.IdControl, z.ControlNumero) x
              ON x.IdControl = c.Id AND x.ControlNumero = c.ControlNumero
       GROUP BY ccd.of_),
pt AS (SELECT RTRIM(TD.Lote) AS of_, SUM(K.Cantidad) AS pt, MIN(K.Fecha) AS fecha_ini_pt, MAX(K.Fecha) AS fecha_ult_pt
       FROM PROD_UNILENE2.dbo.WH_Kardex K WITH (NOLOCK)
       JOIN PROD_UNILENE2.dbo.WH_TransaccionHeader TH WITH (NOLOCK)
         ON K.ReferenciaCompaniaSocio = TH.CompaniaSocio AND K.ReferenciaTipoDocumento = TH.TipoDocumento
        AND K.ReferenciaNumeroDocumento = TH.NumeroDocumento
       JOIN PROD_UNILENE2.dbo.WH_TransaccionDetalle TD WITH (NOLOCK)
         ON TD.CompaniaSocio = K.ReferenciaCompaniaSocio AND TD.TipoDocumento = K.ReferenciaTipoDocumento
        AND TD.NumeroDocumento = K.ReferenciaNumeroDocumento AND TD.Secuencia = K.ReferenciaSecuencia
       WHERE K.Fecha >= DATEADD(MONTH, -3, @desde)
         AND TH.Estado = 'PR' AND TH.TipoDocumento = 'NI' AND TH.TransaccionCodigo = 'CCI'
         AND RTRIM(K.AlmacenCodigo) IN ('ALMPRT', 'ALMLICIT', 'ALMSD', 'ALMDRO', 'ALMMAT', 'ALMPRO')
       GROUP BY RTRIM(TD.Lote))
SELECT b.of_ AS orden_fabricacion, RTRIM(pl.Item) AS item, pl.CantidadProgramada AS plan_of,
       pl.Cliente AS cliente_id,  -- código del cliente (sin nombre): el tablero reconoce los de México por las OF del PCP
       RTRIM(pl.ReferenciaTipo) AS tipo_ref,  -- EXP = exportación (incl. México) · LIC/NOR/STP = nacional
       pr.programado, pr.fecha_programada, di.fecha_dispensado, di.fecha_disp_empaque,
       en.engastado, en.fecha_ini_engaste, en.fecha_ult_engaste,
       ac.acondicionado, ac.fecha_ini_acond, ac.fecha_ult_acond, ac.esterilizado, ac.fecha_esterilizado,
       se.secado, se.fecha_secado, cc.en_cc, cc.fecha_cc, pt.pt, pt.fecha_ini_pt, pt.fecha_ult_pt
FROM base b
LEFT JOIN PROD_UNILENE2.dbo.EP_ProgramacionLote pl WITH (NOLOCK) ON pl.CompaniaSocio = '01000000' AND pl.NumeroLote = b.of_
LEFT JOIN pr ON pr.of_ = b.of_
LEFT JOIN di ON di.of_ = b.of_
LEFT JOIN en ON en.of_ = b.of_
LEFT JOIN ac ON ac.of_ = b.of_
LEFT JOIN se ON se.of_ = b.of_
LEFT JOIN cc ON cc.of_ = b.of_
LEFT JOIN pt ON pt.of_ = b.of_
ORDER BY b.of_;
