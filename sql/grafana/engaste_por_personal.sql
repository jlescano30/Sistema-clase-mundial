/* =====================================================================================
   GRAFANA · tablero «Engaste por Personal» (Operaciones) · consultas corregidas y optimizadas (20/11/2026)
   Servidor 172.168.60.20 · SatelliteCore + PROD_UNILENE2 · SOLO LECTURA (SELECT + NOLOCK)

   Misma regla que la Torre de Control y que el SP oficial de Satélite usp_Satelite_ReporteEngasteDigitador 'P':
     · Día de Satélite = de 07:00 a 06:59 del día siguiente, según la hora de INICIO del engaste
       (FechaInicio). NO se usa FechaEngaste: es la fecha que teclea el digitador; el turno noche que pasa la
       medianoche se teclea con el día siguiente y el número se mezcla entre días.
     · Estado = 'R' (registrado) y TipoProceso = 'P' (producción). La consulta anterior usaba Estado <> 'E'.
     · La OF debe existir en EP_ProgramacionLote + WH_ItemMast + familia / subfamilia (INNER JOIN del SP).
     · «Hoy» = día de Satélite en curso: antes de las 07:00 sigue siendo el día anterior (turno noche).
   Eficiencia = Σ unidades CON estándar ÷ Σ (minutos × und/h teórica ÷ 60).
     La consulta anterior sumaba en el numerador también las unidades sin estándar (alambre que no está en
     AlambresBonoCP) y eso inflaba la eficiencia (noviembre: 60.4 % en vez de 51.8 %; personas con 158 %).
   Merma = Σ merma ÷ (Σ cantidad + Σ merma) de los avances probados (TBDEngasteAvances, Estado I), por el día de
     Satélite de la hora de registro (la anterior usaba FechaInicio tecleada y día calendario).
   Semáforo de eficiencia (configurar en Grafana, valores 0–1 con unidad «Percent (0.0-1.0)»):
     Base rojo · verde desde 0.9001 · azul desde 1.0501  →  ≤ 90 % rojo · > 90 % y ≤ 105 % verde · > 105 % azul.
   ===================================================================================== */


/* ---------- Panel 1 · Engastes Hoy (stat) -------------------------------------------------------- */
WITH d AS (SELECT CAST(DATEADD(HOUR, -7, GETDATE()) AS date) AS dia)
SELECT ISNULL(SUM(ed.Cantidad), 0) AS [Engastes Hoy]
FROM d
JOIN SatelliteCore.dbo.TBMEngasteDigitador ed WITH (NOLOCK)
  ON ed.FechaInicio >= DATEADD(HOUR, 7, CAST(d.dia AS datetime)) AND ed.FechaInicio < DATEADD(HOUR, 31, CAST(d.dia AS datetime))
WHERE ed.Estado = 'R' AND ed.TipoProceso = 'P'
  AND EXISTS (SELECT 1 FROM PROD_UNILENE2.dbo.EP_ProgramacionLote pl WITH (NOLOCK)
              JOIN PROD_UNILENE2.dbo.WH_ItemMast im WITH (NOLOCK) ON im.Item = pl.Item
              JOIN PROD_UNILENE2.dbo.WH_ClaseSubFamilia csf WITH (NOLOCK)
                ON csf.Linea = im.Linea AND csf.Familia = im.Familia AND csf.SubFamilia = im.SubFamilia
              WHERE pl.NumeroLote = ed.OrdenFabricacion);


/* ---------- Panel 2 · Engastes Ayer (stat): igual, con el día anterior ---------------------------- */
WITH d AS (SELECT DATEADD(DAY, -1, CAST(DATEADD(HOUR, -7, GETDATE()) AS date)) AS dia)
SELECT ISNULL(SUM(ed.Cantidad), 0) AS [Engastes Ayer]
FROM d
JOIN SatelliteCore.dbo.TBMEngasteDigitador ed WITH (NOLOCK)
  ON ed.FechaInicio >= DATEADD(HOUR, 7, CAST(d.dia AS datetime)) AND ed.FechaInicio < DATEADD(HOUR, 31, CAST(d.dia AS datetime))
WHERE ed.Estado = 'R' AND ed.TipoProceso = 'P'
  AND EXISTS (SELECT 1 FROM PROD_UNILENE2.dbo.EP_ProgramacionLote pl WITH (NOLOCK)
              JOIN PROD_UNILENE2.dbo.WH_ItemMast im WITH (NOLOCK) ON im.Item = pl.Item
              JOIN PROD_UNILENE2.dbo.WH_ClaseSubFamilia csf WITH (NOLOCK)
                ON csf.Linea = im.Linea AND csf.Familia = im.Familia AND csf.SubFamilia = im.SubFamilia
              WHERE pl.NumeroLote = ed.OrdenFabricacion);


/* ---------- Panel 3 · Engastes Mes (stat): del día 1 a las 07:00 hasta hoy ------------------------ */
WITH d AS (SELECT CAST(DATEADD(HOUR, -7, GETDATE()) AS date) AS dia)
SELECT ISNULL(SUM(ed.Cantidad), 0) AS [Engastes Mes]
FROM d
JOIN SatelliteCore.dbo.TBMEngasteDigitador ed WITH (NOLOCK)
  ON ed.FechaInicio >= DATEADD(HOUR, 7, CAST(DATEFROMPARTS(YEAR(d.dia), MONTH(d.dia), 1) AS datetime))
 AND ed.FechaInicio <  DATEADD(HOUR, 31, CAST(d.dia AS datetime))
WHERE ed.Estado = 'R' AND ed.TipoProceso = 'P'
  AND EXISTS (SELECT 1 FROM PROD_UNILENE2.dbo.EP_ProgramacionLote pl WITH (NOLOCK)
              JOIN PROD_UNILENE2.dbo.WH_ItemMast im WITH (NOLOCK) ON im.Item = pl.Item
              JOIN PROD_UNILENE2.dbo.WH_ClaseSubFamilia csf WITH (NOLOCK)
                ON csf.Linea = im.Linea AND csf.Familia = im.Familia AND csf.SubFamilia = im.SubFamilia
              WHERE pl.NumeroLote = ed.OrdenFabricacion);


/* ---------- Panel 4 (nuevo) · Probado hoy en vivo (stat) = «Real acum. día» de la Torre (hora por hora)
   El digitador se carga horas después; el probado (TBDEngasteAvances) se registra en el momento. ---------- */
WITH d AS (SELECT CAST(DATEADD(HOUR, -7, GETDATE()) AS date) AS dia)
SELECT ISNULL(SUM(a.Cantidad), 0) AS [Probado hoy]
FROM d
JOIN SatelliteCore.dbo.TBDEngasteAvances a WITH (NOLOCK)
  ON a.FechaHoraRegistro >= DATEADD(HOUR, 7, CAST(d.dia AS datetime)) AND a.FechaHoraRegistro < DATEADD(HOUR, 31, CAST(d.dia AS datetime))
WHERE a.Estado = 'I';


/* ---------- Panel 5 · Eficiencia Hoy / Ayer / Mes (3 stats: cambiar «col» por hoy, ayer o mes) ----- */
WITH d AS (SELECT CAST(DATEADD(HOUR, -7, GETDATE()) AS date) AS dia),
base AS (
    SELECT CAST(DATEADD(HOUR, -7, ed.FechaInicio) AS date) AS dia, ed.Cantidad,
           DATEDIFF(MINUTE, ed.FechaInicio, ed.FechaFin) AS minutos, std.und_h
    FROM d
    JOIN SatelliteCore.dbo.TBMEngasteDigitador ed WITH (NOLOCK)
      ON ed.FechaInicio >= DATEADD(HOUR, 7, CAST(DATEFROMPARTS(YEAR(DATEADD(DAY, -1, d.dia)), MONTH(DATEADD(DAY, -1, d.dia)), 1) AS datetime))
     AND ed.FechaInicio <  DATEADD(HOUR, 31, CAST(d.dia AS datetime))
    JOIN PROD_UNILENE2.dbo.EP_ProgramacionLote pl WITH (NOLOCK) ON pl.NumeroLote = ed.OrdenFabricacion
    JOIN PROD_UNILENE2.dbo.WH_ItemMast im WITH (NOLOCK) ON im.Item = pl.Item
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
    WHERE ed.Estado = 'R' AND ed.TipoProceso = 'P'
)
SELECT
  CAST(SUM(CASE WHEN b.dia = d.dia AND und_h IS NOT NULL THEN Cantidad END) * 1.0
       / NULLIF(SUM(CASE WHEN b.dia = d.dia THEN minutos * und_h / 60.0 END), 0) AS decimal(9,4)) AS [Eficiencia Hoy],
  CAST(SUM(CASE WHEN b.dia = DATEADD(DAY, -1, d.dia) AND und_h IS NOT NULL THEN Cantidad END) * 1.0
       / NULLIF(SUM(CASE WHEN b.dia = DATEADD(DAY, -1, d.dia) THEN minutos * und_h / 60.0 END), 0) AS decimal(9,4)) AS [Eficiencia Ayer],
  CAST(SUM(CASE WHEN b.dia >= DATEFROMPARTS(YEAR(d.dia), MONTH(d.dia), 1) AND und_h IS NOT NULL THEN Cantidad END) * 1.0
       / NULLIF(SUM(CASE WHEN b.dia >= DATEFROMPARTS(YEAR(d.dia), MONTH(d.dia), 1) THEN minutos * und_h / 60.0 END), 0) AS decimal(9,4)) AS [Eficiencia Mes]
FROM base b CROSS JOIN d;


/* ---------- Panel 6 · Análisis de engastador (tabla) — una sola lectura del mes con agregación condicional
   (la anterior leía la tabla 9 veces). Mismo día de Satélite, mismos filtros y eficiencia corregida. ---------- */
WITH d AS (SELECT CAST(DATEADD(HOUR, -7, GETDATE()) AS date) AS dia),
r AS (SELECT dia, DATEADD(DAY, -1, dia) AS ayer,
             DATEFROMPARTS(YEAR(DATEADD(DAY, -1, dia)), MONTH(DATEADD(DAY, -1, dia)), 1) AS desde,
             DATEFROMPARTS(YEAR(dia), MONTH(dia), 1) AS mes FROM d),
base AS (
    SELECT CAST(DATEADD(HOUR, -7, ed.FechaInicio) AS date) AS dia, ed.CodEngastador, ed.Cantidad,
           DATEDIFF(MINUTE, ed.FechaInicio, ed.FechaFin) AS minutos, std.und_h
    FROM r
    JOIN SatelliteCore.dbo.TBMEngasteDigitador ed WITH (NOLOCK)
      ON ed.FechaInicio >= DATEADD(HOUR, 7, CAST(r.desde AS datetime)) AND ed.FechaInicio < DATEADD(HOUR, 31, CAST(r.dia AS datetime))
    JOIN PROD_UNILENE2.dbo.EP_ProgramacionLote pl WITH (NOLOCK) ON pl.NumeroLote = ed.OrdenFabricacion
    JOIN PROD_UNILENE2.dbo.WH_ItemMast im WITH (NOLOCK) ON im.Item = pl.Item
    JOIN PROD_UNILENE2.dbo.WH_ClaseSubFamilia csf WITH (NOLOCK)
      ON csf.Linea = im.Linea AND csf.Familia = im.Familia AND csf.SubFamilia = im.SubFamilia
    OUTER APPLY (SELECT TOP 1 ISNULL(b.[Und_h_Teórica], b2.[Und_h_Teórica]) AS und_h
                 FROM PROD_UNILENE2.dbo.EP_ITEMCOMPONENTE ic WITH (NOLOCK)
                 JOIN PROD_UNILENE2.dbo.WH_ItemMast i2 WITH (NOLOCK) ON i2.Item = ic.ITEMCOMPONENTE
                 LEFT JOIN SatelliteCore.dbo.AlambresBonoCP b WITH (NOLOCK)
                        ON CAST(SUBSTRING(i2.NumeroDeParte, 10, 3) / 100.000 AS decimal(10,3)) = b.Alambre_mm
                       AND IIF(SUBSTRING(im.NumeroDeParte, 18, 1) = 'B', 'SI', 'NO') = b.Doble_Aguja
                 LEFT JOIN SatelliteCore.dbo.AlambresBonoCP b2 WITH (NOLOCK)
                        ON CAST(SUBSTRING(i2.NumeroDeParte, 10, 3) / 100.000 AS decimal(10,3)) + 0.01 = b2.Alambre_mm
                       AND IIF(SUBSTRING(im.NumeroDeParte, 18, 1) = 'B', 'SI', 'NO') = b2.Doble_Aguja
                 WHERE ic.ITEM = im.Item AND ic.ITEMCOMPONENTE LIKE 'ISTAG%' AND im.Item LIKE 'PS%'
                 ORDER BY CASE WHEN ISNULL(b.[Und_h_Teórica], b2.[Und_h_Teórica]) IS NULL THEN 1 ELSE 0 END) std
    WHERE ed.Estado = 'R' AND ed.TipoProceso = 'P' AND ed.CodEngastador <> 24205
),
eng AS (
    SELECT b.CodEngastador,
           SUM(CASE WHEN b.dia = r.dia  THEN Cantidad ELSE 0 END) AS hoy,
           SUM(CASE WHEN b.dia = r.ayer THEN Cantidad ELSE 0 END) AS ayer,
           SUM(CASE WHEN b.dia >= r.mes THEN Cantidad ELSE 0 END) AS mes,
           SUM(CASE WHEN b.dia = r.dia  AND und_h IS NOT NULL THEN Cantidad END) AS n_hoy,
           SUM(CASE WHEN b.dia = r.dia  THEN minutos * und_h / 60.0 END)            AS e_hoy,
           SUM(CASE WHEN b.dia = r.ayer AND und_h IS NOT NULL THEN Cantidad END) AS n_ayer,
           SUM(CASE WHEN b.dia = r.ayer THEN minutos * und_h / 60.0 END)            AS e_ayer,
           SUM(CASE WHEN b.dia >= r.mes AND und_h IS NOT NULL THEN Cantidad END) AS n_mes,
           SUM(CASE WHEN b.dia >= r.mes THEN minutos * und_h / 60.0 END)            AS e_mes
    FROM base b CROSS JOIN r
    GROUP BY b.CodEngastador
),
mer AS (   -- merma de los avances probados, por el día de Satélite de la hora de registro
    SELECT e.CodPersona,
           SUM(CASE WHEN x.dia = r.dia  THEN a.Merma END) AS m_hoy,  SUM(CASE WHEN x.dia = r.dia  THEN a.Cantidad + a.Merma END) AS t_hoy,
           SUM(CASE WHEN x.dia = r.ayer THEN a.Merma END) AS m_ayer, SUM(CASE WHEN x.dia = r.ayer THEN a.Cantidad + a.Merma END) AS t_ayer,
           SUM(CASE WHEN x.dia >= r.mes THEN a.Merma END) AS m_mes,  SUM(CASE WHEN x.dia >= r.mes THEN a.Cantidad + a.Merma END) AS t_mes
    FROM r
    JOIN SatelliteCore.dbo.TBDEngasteAvances a WITH (NOLOCK)
      ON a.FechaHoraRegistro >= DATEADD(HOUR, 7, CAST(r.desde AS datetime)) AND a.FechaHoraRegistro < DATEADD(HOUR, 31, CAST(r.dia AS datetime))
    JOIN SatelliteCore.dbo.TBMEngaste e WITH (NOLOCK) ON e.Id = a.IdEngaste
    CROSS APPLY (SELECT CAST(DATEADD(HOUR, -7, a.FechaHoraRegistro) AS date) AS dia) x
    WHERE a.Estado = 'I'
    GROUP BY e.CodPersona
)
SELECT pm.NombreCompleto AS Engastador,
       g.hoy AS [Engaste Hoy], g.ayer AS [Engaste Ayer], g.mes AS [Engaste Mes],
       CAST(ISNULL(g.n_hoy  / NULLIF(g.e_hoy, 0), 0)  AS decimal(9,4)) AS [Eficiencia Hoy],
       CAST(ISNULL(g.n_ayer / NULLIF(g.e_ayer, 0), 0) AS decimal(9,4)) AS [Eficiencia Ayer],
       CAST(ISNULL(g.n_mes  / NULLIF(g.e_mes, 0), 0)  AS decimal(9,4)) AS [Eficiencia Mes],
       CAST(ISNULL(m.m_hoy  * 1.0 / NULLIF(m.t_hoy, 0), 0)  AS decimal(9,4)) AS [Merma Hoy],
       CAST(ISNULL(m.m_ayer * 1.0 / NULLIF(m.t_ayer, 0), 0) AS decimal(9,4)) AS [Merma Ayer],
       CAST(ISNULL(m.m_mes  * 1.0 / NULLIF(m.t_mes, 0), 0)  AS decimal(9,4)) AS [Merma Mes]
FROM eng g
JOIN PROD_UNILENE2.dbo.PersonaMast pm WITH (NOLOCK) ON pm.Persona = g.CodEngastador
LEFT JOIN mer m ON m.CodPersona = g.CodEngastador
WHERE g.hoy + g.ayer > 0
ORDER BY [Eficiencia Mes] DESC;
