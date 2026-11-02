-- Gold: DS_SCM_ProduccionPersonaDia  (persona x dia x proceso)
-- Fuente: datasets Gold existentes DS_Engaste y DS_Acondicionado (DWH_DATASET_UNILENE, 172.168.60.28)
-- Linaje: SatelliteCore.dbo.TBMEngasteDigitador / TBDRecordProdDetalle + TBMRecordProdCabecera (172.168.60.20)
-- Regla: eficiencia = SUM(cantidad) / SUM(cantidad esperada)  (nunca promedio de eficiencias)
-- Regla: turno noche -> el tramo que empieza >= 17:00 o termina antes de 12:00 del dia siguiente se asigna al dia de inicio

WITH engaste AS (
    SELECT
        CAST(e.FechaInicio AS date)                     AS fecha,
        CASE WHEN DATEPART(hour, e.FechaInicio) >= 17
              OR DATEPART(hour, e.FechaInicio) < 6 THEN 'T2' ELSE 'T1' END AS turno,
        CAST(e.CodEngastador AS varchar(20))            AS cod_persona,
        'ENGASTE'                                       AS proceso,
        e.CodSut                                        AS codsut,
        e.CodMaquinaEngaste                             AS maquina,
        CAST(e.Cantidad AS float)                       AS unidades,
        CAST(0 AS float)                                AS merma,          -- DS_Engaste aun no trae merma (pendiente doc 02 SPCM)
        CAST(e.CantidadEsperada AS float)               AS esperada,
        CAST(e.Minutos AS float) / 60.0                 AS horas,
        CAST(ISNULL(e.TiempoParada, 0) AS float) / 60.0 AS horas_parada
    FROM dbo.DS_Engaste e
    WHERE e.FechaInicio >= '2026-11-01'
),
acond AS (
    SELECT
        CAST(a.HoraInicioProceso AS date)               AS fecha,
        CASE WHEN DATEPART(hour, a.HoraInicioProceso) >= 17
              OR DATEPART(hour, a.HoraInicioProceso) < 6 THEN 'T2' ELSE 'T1' END AS turno,
        CAST(a.CodPersona AS varchar(20))               AS cod_persona,
        UPPER(a.Actividad)                              AS proceso,         -- ENROLLADO, ENSOBRADO, SELLADO, ENCAJADO...
        a.CodSut                                        AS codsut,
        COALESCE(a.Maquina, a.Mesa)                     AS maquina,
        CAST(a.Cantidad AS float)                       AS unidades,
        CAST(ISNULL(a.Merma, 0) AS float)               AS merma,
        CASE WHEN a.Velocidad > 0 THEN a.TiempoSegundos / a.Velocidad END AS esperada,  -- Velocidad = seg/unidad
        CAST(a.TiempoSegundos AS float) / 3600.0        AS horas,
        CAST(ISNULL(a.TiempoInterrumpido, 0) AS float) / 3600.0 AS horas_parada
    FROM dbo.DS_Acondicionado a
    WHERE a.HoraInicioProceso >= '2026-11-01'
)
SELECT
    fecha, turno, cod_persona, proceso,
    SUM(unidades)                                         AS unidades,
    SUM(merma)                                            AS merma,
    SUM(esperada)                                         AS esperada,
    SUM(horas)                                            AS horas,
    SUM(horas_parada)                                     AS horas_parada,
    COUNT(DISTINCT maquina)                               AS maquinas_usadas,
    CASE WHEN SUM(esperada) > 0 THEN SUM(unidades) / SUM(esperada) END AS eficiencia,
    CASE WHEN SUM(unidades) + SUM(merma) > 0 THEN SUM(merma) / (SUM(unidades) + SUM(merma)) END AS pct_merma,
    CASE WHEN SUM(esperada) > 0 AND SUM(unidades) / SUM(esperada) > 1.2 THEN 1 ELSE 0 END AS flag_eficiencia_atipica
FROM (SELECT * FROM engaste UNION ALL SELECT * FROM acond) x
GROUP BY fecha, turno, cod_persona, proceso;
