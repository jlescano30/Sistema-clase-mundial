/* =====================================================================================
   ops · ACONDICIONADO / ENROLLADO POR DÍA Y ACTIVIDAD
   Servidor 172.168.60.20 · SatelliteCore + PROD_UNILENE2 · SOLO LECTURA · Parámetros @desde, @hasta (día calendario)
   Dos orígenes (los mismos de Power BI):
   1) RECORD DE PRODUCCIÓN (TBMRecordProdCabecera/TBDRecordProdDetalle) = LC_Acondicionado[Acondicionado]
      Actividades: ENR Enrollado · ENS Ensobrado · ALU Ensobrado AluPol · ETI Etiquetado AluPol
      seg_netos = (HoraFin − HoraInicio) − cruce con break − cruce con almuerzo (TBDConfiguracion 78) − interrupción
      cantidad_esperada = seg_netos / segundos estándar por unidad (tiemposAcond_Det)  -> Eficiencia = Σcant / Σesperada
      Merma % = Σ merma / (Σ merma + Σ cantidad)
   2) DIGITADOR DE ACONDICIONADO (TBMAcondicionadoDigitador) = Capacidad PCP[Enrollado (2)] (lo rotula «Enrollado»
      desde el 18/05/2026): cantidad_neta = Cantidad − MermaSobre (igual que Power BI), por CodigoSellador.
      cantidad = Cantidad producción + reproceso (Power BI); cantidad_produccion = solo TipoProceso P (pantalla Satélite con
      filtro Producción); cantidad_neta_corregida = neto con la merma de cada registro topada en su cantidad
      (registros_merma_anomala = cuántos registros tenían merma > cantidad).
   Digitador = SP usp_Satelite_ReporteAcondicionadoDigitador (Estado R, CAST(FechaProduccion AS date), mismos INNER JOIN de
   OF / ítem / familia; la Torre lo replica en SELECT, nunca ejecuta el SP). Hicimos = cantidad_produccion (tipo P).
   Estados = los de Satélite: record cabecera y detalle 'R' (usp_Satelite_ReporteRecordProductividad), digitador 'R'
   (usp_Satelite_ListaAcondicionadoDigitador; la tabla solo tiene R y E, así que coincide con el «<> E» de Power BI).
   Día: rc.Fecha / FechaProduccion (día de trabajo digitado, sin hora; no hay corte 07:00).
   Nota: ítem y estándar con OUTER APPLY TOP 1 (el .pbix usa LEFT JOIN y puede duplicar si hay lotes/estándares repetidos).
   ===================================================================================== */
-- <parametros>
DECLARE @desde date = '2026-11-02', @hasta date = '2026-11-07';
-- </parametros>
WITH rp AS (
    SELECT CAST(rc.Fecha AS date) AS fecha,
           CASE RTRIM(rd.Actividad) WHEN 'ALU' THEN 'Ensobrado AluPol' WHEN 'ENR' THEN 'Enrollado'
                                    WHEN 'ETI' THEN 'Etiquetado AluPol' WHEN 'ENS' THEN 'Ensobrado'
                                    ELSE RTRIM(rd.Actividad) END                         AS actividad,
           CAST(rc.Codigo AS varchar(20))                                                 AS cod_persona,
           rd.Cantidad, rd.Merma,
           CAST(rd.HoraInicio AS time) AS hi, CAST(rd.HoraFin AS time) AS hf,
           DATEDIFF(SECOND, rd.HoraInicio, rd.HoraFin)                                     AS seg_brutos,
           ISNULL(rd.Tiempo, 0) * 60.0                                                     AS seg_interrupcion,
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
    -- ValorTexto1 = 'hh:mm/hh:mm' (inicio break / inicio almuerzo); valorentero1/2 = minutos de cada uno
    OUTER APPLY (SELECT CASE WHEN CHARINDEX('/', cfg.ValorTexto1) > 0
                             THEN CONVERT(time, SUBSTRING(cfg.ValorTexto1, 1, CHARINDEX('/', cfg.ValorTexto1) - 1)) END AS bi,
                        CASE WHEN CHARINDEX('/', cfg.ValorTexto1) > 0
                             THEN CONVERT(time, SUBSTRING(cfg.ValorTexto1, CHARINDEX('/', cfg.ValorTexto1) + 1, 50)) END AS ai) b0
    OUTER APPLY (SELECT b0.bi, DATEADD(MINUTE, cfg.valorentero1, b0.bi) AS bf,
                        b0.ai, DATEADD(MINUTE, cfg.valorentero2, b0.ai) AS af) br
    WHERE rc.Estado = 'R' AND rd.Estado = 'R' AND ISNULL(rd.Cantidad, 0) > 0   -- = usp_Satelite_ReporteRecordProductividad
      AND rc.Fecha >= @desde AND rc.Fecha < DATEADD(DAY, 1, @hasta)
), rp_neto AS (
    SELECT *, seg_brutos
              - CASE WHEN bi IS NOT NULL AND bi < hf AND bf > hi
                     THEN DATEDIFF(SECOND, CASE WHEN bi > hi THEN bi ELSE hi END, CASE WHEN bf < hf THEN bf ELSE hf END) ELSE 0 END
              - CASE WHEN ai IS NOT NULL AND ai < hf AND af > hi
                     THEN DATEDIFF(SECOND, CASE WHEN ai > hi THEN ai ELSE hi END, CASE WHEN af < hf THEN af ELSE hf END) ELSE 0 END
              - seg_interrupcion AS seg_netos
    FROM rp
)
SELECT fecha, 'RECORD_PRODUCCION' AS fuente, actividad,
       SUM(Cantidad)                                                     AS cantidad,
       SUM(ISNULL(Merma, 0))                                             AS merma,
       SUM(Cantidad)                                                     AS cantidad_neta,
       SUM(CASE WHEN seg_std_und > 0 THEN Cantidad END)                  AS cantidad_con_estandar,
       CAST(SUM(CASE WHEN seg_std_und > 0 THEN seg_netos * 1.0 / seg_std_und END) AS decimal(18,2)) AS cantidad_esperada,
       CAST(SUM(seg_netos) AS decimal(18,0))                             AS seg_netos,
       COUNT(DISTINCT cod_persona)                                       AS personas,
       COUNT(*)                                                          AS registros,
       SUM(Cantidad)                                                     AS cantidad_neta_corregida,
       0                                                                 AS registros_merma_anomala,
       SUM(Cantidad)                                                     AS cantidad_produccion
FROM rp_neto
GROUP BY fecha, actividad
UNION ALL
SELECT CAST(a.FechaProduccion AS date), 'DIGITADOR_ACONDICIONADO', 'Acondicionado (sellado)',
       SUM(a.Cantidad), SUM(ISNULL(a.MermaSobre, 0)), SUM(a.Cantidad - ISNULL(a.MermaSobre, 0)),
       CAST(NULL AS int), CAST(NULL AS decimal(18,2)), CAST(NULL AS decimal(18,0)),
       COUNT(DISTINCT a.CodigoSellador), COUNT(*),
       -- merma de sobre mayor que la cantidad del registro = error de digitación (p. ej. 23 927 en 02/11 y 07/11): se topa
       -- neto con la merma de cada registro topada en su cantidad: solo para medir cuánto resta de más un error de digitación
       SUM(a.Cantidad - CASE WHEN ISNULL(a.MermaSobre, 0) > a.Cantidad THEN a.Cantidad ELSE ISNULL(a.MermaSobre, 0) END),
       SUM(CASE WHEN ISNULL(a.MermaSobre, 0) > a.Cantidad THEN 1 ELSE 0 END),
       -- = pantalla Satélite con filtro «Producción» = Excel 07.Enrollado (verificado 07/11 61 219, 08/11 23 763, 09/11 89 555)
       SUM(CASE WHEN a.TipoProceso = 'P' THEN a.Cantidad END)
FROM SatelliteCore.dbo.TBMAcondicionadoDigitador a WITH (NOLOCK)
JOIN PROD_UNILENE2.dbo.EP_ProgramacionLote plx WITH (NOLOCK) ON plx.NumeroLote = a.OrdenFabricacion     -- INNER JOIN del SP de Satélite
JOIN PROD_UNILENE2.dbo.WH_ItemMast imx WITH (NOLOCK) ON imx.Item = plx.Item
JOIN PROD_UNILENE2.dbo.WH_ClaseFamilia cfx WITH (NOLOCK) ON cfx.Linea = imx.Linea AND cfx.Familia = imx.Familia
JOIN PROD_UNILENE2.dbo.WH_ClaseSubFamilia csfx WITH (NOLOCK) ON csfx.Linea = imx.Linea AND csfx.Familia = imx.Familia AND csfx.SubFamilia = imx.SubFamilia
WHERE a.Estado = 'R' AND a.FechaProduccion >= @desde AND a.FechaProduccion < DATEADD(DAY, 1, @hasta)
GROUP BY CAST(a.FechaProduccion AS date)
ORDER BY 1, 2, 3;
