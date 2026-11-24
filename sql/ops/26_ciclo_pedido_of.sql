/* =====================================================================================
   ops · CICLO DE VIDA E2E POR LÍNEA DE PEDIDO: pedido → loteo (OF) → programación PCP → dispensado → engaste →
         acondicionado / ensachetado → esterilizado → secado → control de calidad → almacén de PT
   Servidor 172.168.60.20 · PROD_UNILENE2 + SatelliteCore · SOLO LECTURA (NOLOCK, solo SELECT: sin tablas temporales)
   Parámetros: @desde = pedidos preparados desde ese día (la Torre pasa 01/10/2026) · @hasta = sin uso (corte = hoy).
   Universo   EP_PEDIDO / EP_PEDIDODETALLE de suturas (Línea P, familias MC..MD), ESTADO <> 'AN', preparados desde @desde,
              MÁS todas las líneas de los pedidos de la lista México (TBDConfiguracion 86 'PEDIDO') aunque sean más antiguos.
   proyecto   MISMA regla que los reportes de Satélite: MEX = pedido en la lista 86 · EXP = OF PE… (sin OF: TipoVenta EXP) · NAC = resto
   OF         EP_PEDIDODETALLE.NUMEROLOTE (vacío / '00' = la línea aún NO está loteada). La OF es el lote (datasource-map de E2E).
   Etapas por OF (una fila de hechos por OF; si una OF atiende varias líneas, `lineas_of` > 1 y la Torre no la suma dos veces):
     loteado       EP_PROGRAMACIONLOTE.CANTIDADPROGRAMADA (lo que se loteó) · fecha = FECHAREGISTRO · estado AP/CO
     programado    TBDDividirProgramacion Estado A (programación PCP por máquina/día) = 25_flujo_proyecto
     dispensado    TBDDispensacionHistorica Estado AP / PR por OrdenFabricacion (filas de MP entregadas a la OF)
                   OJO: EP_PROGRAMACIONLOTEDETALLE.CANTIDADDESPACHO NO es dispensado (el ERP la iguala a la necesidad al lotear)
     engaste       TBMEngasteDigitador Estado R, TipoProceso P (= Reporte Engaste Digitador)
     acondicionado TBMAcondicionadoDigitador Estado R, TipoProceso P (= Reporte Acondicionado Digitador)
     ensachetado   el mismo digitador, Mesa 101 / 102 / 103 (parte del acondicionado)
     esterilizado  acondicionado cargado en ciclos PRO/EST/DET/FIN (= 13_esterilizacion_dia)
     secado        ProgramacionSecadoDet (EstadoSecado <> ELI) (= 15_secado_dia)
     cc            Kardex PRI → CONTRCALID (ingreso a cuarentena / control de calidad de PT)
     pt            Kardex NI / CCI → almacenes de PT (= 11 y 14_entregado_almacen: PT México de la Torre)
   Rendimiento: universo l (≈2 000 líneas) → o (OF distintas, ≈1 600) y cada etapa con OUTER APPLY por OF
   (búsqueda por índice de OrdenFabricacion / Lote; ≈2–4 s). Sin tablas temporales: test_sql_es_solo_lectura.
   ===================================================================================== */
-- <parametros>
DECLARE @desde date = '2026-10-01', @hasta date = '2026-11-24';
-- </parametros>
WITH l AS (
    SELECT RTRIM(d.PEDIDONUMERO) AS pedido, d.SECUENCIA AS linea, RTRIM(d.ITEM) AS item, RTRIM(im.NumeroDeParte) AS codsut,
           RTRIM(p.TipoVenta) AS tipo_venta, CAST(p.FECHAPREPARACION AS date) AS fecha_pedido,
           CASE WHEN d.FECHAREQUERIDA < '2031-01-01' THEN CAST(d.FECHAREQUERIDA AS date) END AS fecha_requerida,
           CASE WHEN d.NUMEROLOTE IS NULL OR RTRIM(d.NUMEROLOTE) IN ('', '00') THEN NULL ELSE RTRIM(d.NUMEROLOTE) END AS of_,
           d.CANTIDADPEDIDA AS pedida,
           CASE WHEN c86.ValorTexto1 IS NOT NULL THEN 'MEX'
                WHEN d.NUMEROLOTE LIKE 'PE%' THEN 'EXP'
                WHEN (d.NUMEROLOTE IS NULL OR RTRIM(d.NUMEROLOTE) IN ('', '00')) AND p.TipoVenta = 'EXP' THEN 'EXP'
                ELSE 'NAC' END AS proyecto
    FROM PROD_UNILENE2.dbo.EP_PEDIDODETALLE d WITH (NOLOCK)
    JOIN PROD_UNILENE2.dbo.EP_PEDIDO p WITH (NOLOCK) ON p.COMPANIASOCIO = d.COMPANIASOCIO AND p.PEDIDONUMERO = d.PEDIDONUMERO
    JOIN PROD_UNILENE2.dbo.WH_ItemMast im WITH (NOLOCK) ON im.Item = d.ITEM
    LEFT JOIN SatelliteCore.dbo.TBDConfiguracion c86 WITH (NOLOCK)
           ON c86.IdConfiguracion = 86 AND c86.Grupo = 'PEDIDO' AND c86.ValorTexto1 = d.PEDIDONUMERO
    WHERE p.COMPANIASOCIO = '01000000' AND p.ESTADO <> 'AN' AND d.CANTIDADPEDIDA > 0
      AND im.Linea = 'P' AND im.Familia IN ('MC', 'SC', 'SD', 'SO', 'SP', 'SR', 'ST', 'SV', 'MD')
      AND (p.FECHAPREPARACION >= @desde OR c86.ValorTexto1 IS NOT NULL)
), o AS (
    SELECT of_, MAX(item) AS item, COUNT(*) AS lineas_of FROM l WHERE of_ IS NOT NULL GROUP BY of_
), f AS (
    SELECT o.of_, o.lineas_of, pl.loteado, pl.fecha_loteo, pl.estado_of, pl.transferido,
           pr.programado, pr.fecha_programado, ds.disp_filas, ds.fecha_dispensado,
           e.engaste, e.fecha_engaste, a.acondicionado, a.ensachetado, a.fecha_acondicionado,
           es.esterilizado, es.fecha_esterilizado, s.secado, s.fecha_secado, c.cc, c.fecha_cc, t.pt, t.fecha_pt, t.ultima_pt
    FROM o
    OUTER APPLY (SELECT MAX(x.CANTIDADPROGRAMADA) AS loteado, MIN(CAST(x.FECHAREGISTRO AS date)) AS fecha_loteo,
                        MAX(RTRIM(x.ESTADO)) AS estado_of, MAX(x.TRANSFERIDOFLAG) AS transferido
                 FROM PROD_UNILENE2.dbo.EP_PROGRAMACIONLOTE x WITH (NOLOCK)
                 WHERE x.COMPANIASOCIO = '01000000' AND x.NUMEROLOTE = o.of_ AND x.ESTADO <> 'AN') pl
    OUTER APPLY (SELECT SUM(dv.Cantidad) AS programado, MIN(CAST(dv.FechaInicio AS date)) AS fecha_programado
                 FROM SatelliteCore.dbo.TBDDividirProgramacion dv WITH (NOLOCK)
                 WHERE dv.OrdenFabricacion = o.of_ AND dv.Estado = 'A' AND dv.Cantidad <> 0) pr
    OUTER APPLY (SELECT NULLIF(COUNT(*), 0) AS disp_filas, MIN(CAST(ISNULL(x.FechaAprobacion, x.FechaRegistro) AS date)) AS fecha_dispensado
                 FROM SatelliteCore.dbo.TBDDispensacionHistorica x WITH (NOLOCK)
                 WHERE x.OrdenFabricacion = o.of_ AND x.Estado IN ('AP', 'PR')) ds
    OUTER APPLY (SELECT SUM(x.Cantidad) AS engaste, MIN(CAST(DATEADD(HOUR, -7, x.FechaInicio) AS date)) AS fecha_engaste
                 FROM SatelliteCore.dbo.TBMEngasteDigitador x WITH (NOLOCK)
                 WHERE x.OrdenFabricacion = o.of_ AND x.Estado = 'R' AND x.TipoProceso = 'P') e
    OUTER APPLY (SELECT SUM(x.Cantidad) AS acondicionado,
                        SUM(CASE WHEN LTRIM(RTRIM(x.Mesa)) IN ('101', '102', '103') THEN x.Cantidad END) AS ensachetado,
                        MIN(x.FechaProduccion) AS fecha_acondicionado
                 FROM SatelliteCore.dbo.TBMAcondicionadoDigitador x WITH (NOLOCK)
                 WHERE x.OrdenFabricacion = o.of_ AND x.Estado = 'R' AND x.TipoProceso = 'P') a
    OUTER APPLY (SELECT SUM(A.Cantidad) AS esterilizado, MIN(CAST(M.HoraInicio AS date)) AS fecha_esterilizado
                 FROM SatelliteCore.dbo.TBMAcondicionadoDigitador A WITH (NOLOCK)
                 JOIN SatelliteCore.dbo.TBDEsterilizacionProgramacionDetalle D WITH (NOLOCK)
                   ON D.IdEsterilizacion = A.IdEsterializacion AND D.IdContenedor = A.Bandeja AND D.Estado IN ('PRO', 'EST', 'DET', 'FIN')
                 JOIN SatelliteCore.dbo.TBMEsterilizacionProgramacion M WITH (NOLOCK)
                   ON M.IdEsterilizacion = D.IdEsterilizacion AND M.Estado IN ('PRO', 'EST', 'DET', 'FIN')
                 WHERE A.OrdenFabricacion = o.of_ AND A.Estado = 'R' AND A.IdEsterializacion > 0) es
    OUTER APPLY (SELECT SUM(ISNULL(D.Cantidad, 0)) AS secado, MIN(CAST(ISNULL(P.FechaInicio, P.FechaFin) AS date)) AS fecha_secado
                 FROM SatelliteCore.dbo.ProgramacionSecadoDet D WITH (NOLOCK)
                 JOIN SatelliteCore.dbo.ProgramacionSecado P WITH (NOLOCK) ON P.IdSecado = D.IdSecado AND ISNULL(P.EstadoSecado, '') <> 'ELI'
                 WHERE D.Lote = o.of_) s
    -- Kardex de la OF solo por Item + Lote (índice) y el almacén / transacción dentro del CASE: filtrar CONTRCALID en el
    -- WHERE hace que SQL Server recorra todo el Kardex de cuarentena (27 s en vez de 0.3 s, mismo resultado; medido 24/11)
    OUTER APPLY (SELECT SUM(CASE WHEN k.AlmacenCodigo = 'CONTRCALID' AND k.TransaccionCodigo = 'PRI' AND k.Cantidad > 0 THEN k.Cantidad END) AS cc,
                        MIN(CASE WHEN k.AlmacenCodigo = 'CONTRCALID' AND k.TransaccionCodigo = 'PRI' AND k.Cantidad > 0 THEN CAST(k.Fecha AS date) END) AS fecha_cc
                 FROM PROD_UNILENE2.dbo.WH_Kardex k WITH (NOLOCK)
                 WHERE k.Item = o.item AND k.Lote = o.of_) c
    OUTER APPLY (SELECT SUM(K.Cantidad) AS pt, MIN(CAST(K.Fecha AS date)) AS fecha_pt, MAX(CAST(K.Fecha AS date)) AS ultima_pt
                 FROM PROD_UNILENE2.dbo.WH_Kardex K WITH (NOLOCK)
                 JOIN PROD_UNILENE2.dbo.WH_TransaccionHeader TH WITH (NOLOCK)
                   ON K.ReferenciaCompaniaSocio = TH.CompaniaSocio AND K.ReferenciaTipoDocumento = TH.TipoDocumento
                  AND K.ReferenciaNumeroDocumento = TH.NumeroDocumento
                 WHERE K.Item = o.item AND K.Lote = o.of_
                   AND TH.Estado = 'PR' AND TH.TipoDocumento = 'NI' AND TH.TransaccionCodigo = 'CCI'
                   AND K.AlmacenCodigo IN ('ALMPRT', 'ALMLICIT', 'ALMSD', 'ALMDRO', 'ALMMAT', 'ALMPRO')) t
)
SELECT l.proyecto, l.pedido, l.linea, l.item, l.codsut, l.tipo_venta, l.fecha_pedido, l.fecha_requerida, l.pedida, l.of_,
       f.lineas_of, f.loteado, f.fecha_loteo, f.estado_of, f.transferido, f.programado, f.fecha_programado,
       f.disp_filas, f.fecha_dispensado, f.engaste, f.fecha_engaste, f.acondicionado, f.ensachetado, f.fecha_acondicionado,
       f.esterilizado, f.fecha_esterilizado, f.secado, f.fecha_secado, f.cc, f.fecha_cc, f.pt, f.fecha_pt, f.ultima_pt
FROM l
LEFT JOIN f ON f.of_ = l.of_
ORDER BY l.proyecto, l.pedido, l.linea;
