/* =====================================================================================================================
   PCP en Base de Datos · 02 · Catálogos + foto inicial del 08/11/2026
   Idempotente: usa MERGE / NOT EXISTS, se puede volver a ejecutar sin duplicar.
   Lo marcado CONFIRMAR / SUPUESTO debe validarlo Producción (dueños de área, tipo de dado por máquina).
   Fuente de las cifras: UNIFICADO PCP · REPORTE DE BACKLOG y PRODUCCIÓN (imagen enviada por el usuario el 08/11/2026).
   ===================================================================================================================== */
SET NOCOUNT ON;
SET XACT_ABORT ON;
BEGIN TRAN;

/* ---------- canal ---------- */
MERGE pcp.canal AS t
USING (VALUES ('CD', N'Compra Directa', 1), ('EXP', N'Exportación', 2), ('LIC', N'Licitaciones', 3),
              ('SP', N'Stock Permanente', 4), ('VH', N'Venta Horizontal', 5)) AS s (codigo, nombre, orden)
ON t.codigo = s.codigo
WHEN MATCHED THEN UPDATE SET nombre = s.nombre, orden = s.orden, modificado_en = SYSDATETIME()
WHEN NOT MATCHED THEN INSERT (codigo, nombre, orden) VALUES (s.codigo, s.nombre, s.orden);

/* ---------- etapa ---------- */
MERGE pcp.etapa AS t
USING (VALUES ('ENGASTE', N'Engaste', 1), ('ACONDICIONADO', N'Acondicionado (enrollado)', 2),
              ('ENCAJADO', N'Encajado', 3), ('PT', N'PT ingresado a almacén', 4)) AS s (codigo, nombre, orden)
ON t.codigo = s.codigo
WHEN MATCHED THEN UPDATE SET nombre = s.nombre, orden = s.orden, modificado_en = SYSDATETIME()
WHEN NOT MATCHED THEN INSERT (codigo, nombre, orden) VALUES (s.codigo, s.nombre, s.orden);

/* ---------- familia ---------- */
MERGE pcp.familia AS t
USING (VALUES ('ACIDOS', N'Ácidos', 1), ('NO_ABSORBIBLES', N'No absorbibles', 2), ('CATGUT', N'Catgut', 3),
              ('OFTALMICO', N'Oftálmico', 4), ('MULTIEMPAQUE', N'Multiempaque', 5)) AS s (codigo, nombre, orden)
ON t.codigo = s.codigo
WHEN MATCHED THEN UPDATE SET nombre = s.nombre, orden = s.orden, modificado_en = SYSDATETIME()
WHEN NOT MATCHED THEN INSERT (codigo, nombre, orden) VALUES (s.codigo, s.nombre, s.orden);

/* ---------- planta ---------- */
MERGE pcp.planta AS t
USING (VALUES ('P1', N'Planta 1 · Napo 450')) AS s (codigo, nombre)
ON t.codigo = s.codigo
WHEN NOT MATCHED THEN INSERT (codigo, nombre) VALUES (s.codigo, s.nombre);

/* ---------- area (dueño y líder: CONFIRMAR con Producción; se editan aquí o desde SSMS) ---------- */
MERGE pcp.area AS t
USING (VALUES ('ENGASTE', N'Engaste', 'ENGASTE', 1), ('PROBADO', N'Probado', 'ENGASTE', 2),
              ('ENROLLADO', N'Enrollado', 'ACONDICIONADO', 3), ('ACONDICIONADO', N'Acondicionado', 'ACONDICIONADO', 4),
              ('SELLADO', N'Sellado', 'ACONDICIONADO', 5), ('ESTERILIZADO', N'Esterilizado', 'ENCAJADO', 6),
              ('ETIQUETADO', N'Etiquetado', 'ENCAJADO', 7), ('TROQUELADO', N'Troquelado', 'ENCAJADO', 8),
              ('ENCAJADO', N'Encajado / PT', 'ENCAJADO', 9)) AS s (codigo, nombre, etapa_codigo, orden)
ON t.codigo = s.codigo
WHEN MATCHED THEN UPDATE SET nombre = s.nombre, etapa_codigo = s.etapa_codigo, orden = s.orden, modificado_en = SYSDATETIME()
WHEN NOT MATCHED THEN INSERT (codigo, nombre, etapa_codigo, orden) VALUES (s.codigo, s.nombre, s.etapa_codigo, s.orden);

/* ---------- turno ---------- */
MERGE pcp.turno AS t
USING (VALUES ('DIA',   N'Día 07:00–19:00',   '07:00', '19:00', 12, '12H'),
              ('NOCHE', N'Noche 19:00–07:00', '19:00', '07:00', 12, '12H'),
              ('T1',    N'T1 07:00–15:00',    '07:00', '15:00', 8,  '8H'),
              ('T2',    N'T2 15:00–23:00',    '15:00', '23:00', 8,  '8H'),
              ('T3',    N'T3 23:00–07:00',    '23:00', '07:00', 8,  '8H'),
              ('DIA24', N'Consolidado del día (importado del Excel)', '07:00', '07:00', 24, '24H'))
      AS s (codigo, nombre, hora_inicio, hora_fin, horas, esquema)
ON t.codigo = s.codigo
WHEN MATCHED THEN UPDATE SET nombre = s.nombre, hora_inicio = s.hora_inicio, hora_fin = s.hora_fin, horas = s.horas,
                             esquema = s.esquema, modificado_en = SYSDATETIME()
WHEN NOT MATCHED THEN INSERT (codigo, nombre, hora_inicio, hora_fin, horas, esquema)
                      VALUES (s.codigo, s.nombre, s.hora_inicio, s.hora_fin, s.horas, s.esquema);

/* ---------- causa de brecha ---------- */
MERGE pcp.causa_brecha AS t
USING (VALUES ('FALTA_MP', N'Falta de materia prima', 1), ('MAQUINA', N'Máquina (falla / inoperativa)', 2),
              ('PERSONAL', N'Falta de personal', 3), ('CALIDAD', N'Calidad / liberación', 4), ('OTRO', N'Otro', 5))
      AS s (codigo, nombre, orden)
ON t.codigo = s.codigo
WHEN MATCHED THEN UPDATE SET nombre = s.nombre, orden = s.orden, modificado_en = SYSDATETIME()
WHEN NOT MATCHED THEN INSERT (codigo, nombre, orden) VALUES (s.codigo, s.nombre, s.orden);

/* ---------- máquinas de engaste PREE-01..PREE-42 ----------
   SUPUESTO / CONFIRMAR con Mantenimiento: 42 engastadoras (scm/capacidad.py), 23 con dado redondo (2,500 und/turno 8 h),
   14 con dado cuadrado (3,500) y 5 inoperativas. No se sabe cuáles: se asignan por número y se marca la observación. */
DECLARE @i INT = 1;
WHILE @i <= 42
BEGIN
    DECLARE @cod VARCHAR(10) = CONCAT('PREE-', RIGHT(CONCAT('0', @i), 2));
    IF NOT EXISTS (SELECT 1 FROM pcp.maquina WHERE codigo = @cod)
        INSERT pcp.maquina (codigo, planta_codigo, area_codigo, tipo_dado, estandar_turno, operativa, observacion)
        VALUES (@cod, 'P1', 'ENGASTE',
                CASE WHEN @i BETWEEN 24 AND 37 THEN 'CUADRADO' ELSE 'REDONDO' END,
                CASE WHEN @i BETWEEN 24 AND 37 THEN 3500 ELSE 2500 END,
                CASE WHEN @i <= 37 THEN 1 ELSE 0 END,
                N'SUPUESTO: tipo de dado y estado asignados por número; CONFIRMAR con Mantenimiento');
    SET @i += 1;
END;

/* ---------- capacidad por DADO (PROGRAMACIÓN, columna «MÁX X DÍA», copia local del 03/11/2026) ---------- */
MERGE pcp.capacidad_dado AS t
USING (VALUES (0.10, 640), (0.14, 1080), (0.20, 1200), (0.24, 1920), (0.28, 2400), (0.33, 2400), (0.38, 6000),
              (0.40, 1200), (0.43, 12000), (0.45, 12000), (0.48, 14400), (0.50, 28800), (0.53, 1440), (0.55, 32000),
              (0.58, 24000), (0.60, 51200), (0.61, 1600), (0.65, 51200), (0.66, 1600), (0.68, 25600), (0.70, 51200),
              (0.75, 16000), (0.80, 41600), (0.85, 9600), (0.90, 30400), (0.92, 1600), (0.99, 51200), (1.10, 7200),
              (1.27, 9600)) AS s (dado, maximo_dia)
ON t.dado = s.dado
WHEN MATCHED THEN UPDATE SET maximo_dia = s.maximo_dia, modificado_en = SYSDATETIME()
WHEN NOT MATCHED THEN INSERT (dado, maximo_dia) VALUES (s.dado, s.maximo_dia);

/* ---------- meta del mes y meta diaria de engaste ---------- */
IF NOT EXISTS (SELECT 1 FROM pcp.meta_mes WHERE mes = '2026-11-01' AND segmento = 'TOTAL')
    INSERT pcp.meta_mes (mes, segmento, cantidad) VALUES ('2026-11-01', 'TOTAL', 1650000);

MERGE pcp.meta_dia AS t
USING (VALUES ('2026-11-02', 79328), ('2026-11-03', 74346), ('2026-11-04', 75507), ('2026-11-05', 79420),
              ('2026-11-06', 75832)) AS s (fecha, cantidad)
ON t.fecha = s.fecha AND t.area_codigo = 'ENGASTE'
WHEN MATCHED THEN UPDATE SET cantidad = s.cantidad, modificado_en = SYSDATETIME()
WHEN NOT MATCHED THEN INSERT (fecha, area_codigo, cantidad, fuente) VALUES (s.fecha, 'ENGASTE', s.cantidad, 'EXCEL');

/* ---------- producción 02–06/11 (consolidado del día, turno DIA24, fuente EXCEL) ----------
   Engaste del 06/11 figura 0 en el Excel (aún no digitado): no se carga para no marcar una brecha falsa.
   Acondicionado y encajado no tienen meta diaria en el Excel: debimos = 0 (semáforo SIN_META). */
MERGE pcp.registro_area_dia AS t
USING (VALUES ('2026-11-02', 'ENGASTE', 79328, 72942), ('2026-11-03', 'ENGASTE', 74346, 97852),
              ('2026-11-04', 'ENGASTE', 75507, 99591), ('2026-11-05', 'ENGASTE', 79420, 103783),
              ('2026-11-02', 'ACONDICIONADO', 0, 54956), ('2026-11-03', 'ACONDICIONADO', 0, 76066),
              ('2026-11-04', 'ACONDICIONADO', 0, 102295), ('2026-11-05', 'ACONDICIONADO', 0, 113932),
              ('2026-11-06', 'ACONDICIONADO', 0, 123536),
              ('2026-11-02', 'ENCAJADO', 0, 31744), ('2026-11-03', 'ENCAJADO', 0, 20996),
              ('2026-11-04', 'ENCAJADO', 0, 24312), ('2026-11-05', 'ENCAJADO', 0, 49671),
              ('2026-11-06', 'ENCAJADO', 0, 66654)) AS s (fecha, area_codigo, debimos, hicimos)
ON t.fecha = s.fecha AND t.area_codigo = s.area_codigo AND t.turno_codigo = 'DIA24'
WHEN MATCHED THEN UPDATE SET debimos = s.debimos, hicimos = s.hicimos, modificado_en = SYSDATETIME()
WHEN NOT MATCHED THEN INSERT (fecha, turno_codigo, area_codigo, planta_codigo, debimos, hicimos, registrado_por, fuente)
                      VALUES (s.fecha, 'DIA24', s.area_codigo, 'P1', s.debimos, s.hicimos, 'importacion_excel', 'EXCEL');

/* ---------- foto de backlog al 08/11/2026 ---------- */
IF NOT EXISTS (SELECT 1 FROM pcp.backlog_foto WHERE fecha_corte = '2026-11-08')
    INSERT pcp.backlog_foto (fecha_corte, fuente, meta_mes, falta_engastar, falta_enrollar, falta_encajar, observacion)
    VALUES ('2026-11-08', N'UNIFICADO PCP · REPORTE DE BACKLOG (imagen del 08/11/2026)', 1650000, 187354, 1043976, 1456623,
            N'Acondicionado: la suma de canales (880,322) no cuadra con el total reportado (856,622); CD y VH no legibles. CONFIRMAR con PCP.');

DECLARE @foto INT = (SELECT foto_id FROM pcp.backlog_foto WHERE fecha_corte = '2026-11-08');

-- canal NULL = total de la etapa reportado por PCP. stand_by solo lo reporta el Excel en Exportación.
MERGE pcp.backlog_foto_detalle AS t
USING (VALUES ('ENGASTE', 'CD', 0, 0), ('ENGASTE', 'EXP', 382693, 49032), ('ENGASTE', 'LIC', 20955, 0),
              ('ENGASTE', 'SP', 153548, 0), ('ENGASTE', 'VH', 1464, 0), ('ENGASTE', NULL, 558660, 0),
              ('ACONDICIONADO', 'EXP', 795847, 81016), ('ACONDICIONADO', 'LIC', 53055, 0), ('ACONDICIONADO', 'SP', 31420, 0),
              ('ACONDICIONADO', NULL, 856622, 0),
              ('ENCAJADO', 'CD', 0, 0), ('ENCAJADO', 'EXP', 358795, 96855), ('ENCAJADO', 'LIC', 51546, 0),
              ('ENCAJADO', 'SP', 2066, 0), ('ENCAJADO', 'VH', 240, 0), ('ENCAJADO', NULL, 412647, 0),
              ('PT', 'CD', 4055, 0), ('PT', 'EXP', 182502, 0), ('PT', 'LIC', 148, 0), ('PT', 'SP', 6672, 0),
              ('PT', NULL, 193377, 0)) AS s (etapa_codigo, canal_codigo, cantidad, stand_by)
ON t.foto_id = @foto AND t.etapa_codigo = s.etapa_codigo
   AND (t.canal_codigo = s.canal_codigo OR (t.canal_codigo IS NULL AND s.canal_codigo IS NULL))
WHEN MATCHED THEN UPDATE SET cantidad = s.cantidad, stand_by = s.stand_by, modificado_en = SYSDATETIME()
WHEN NOT MATCHED THEN INSERT (foto_id, etapa_codigo, canal_codigo, cantidad, stand_by)
                      VALUES (@foto, s.etapa_codigo, s.canal_codigo, s.cantidad, s.stand_by);

MERGE pcp.backlog_estado AS t
USING (VALUES ('SIN_MP', 778560), ('CONTROL_CALIDAD', 67658), ('POR_LOTEAR', 16616), ('EN_FABRICACION', 2690763),
              ('TOTAL_PEDIDO', 2907840)) AS s (estado, cantidad)
ON t.foto_id = @foto AND t.estado = s.estado AND t.canal_codigo IS NULL
WHEN MATCHED THEN UPDATE SET cantidad = s.cantidad, modificado_en = SYSDATETIME()
WHEN NOT MATCHED THEN INSERT (foto_id, estado, canal_codigo, cantidad) VALUES (@foto, s.estado, NULL, s.cantidad);

COMMIT;
PRINT 'pcp: catálogos y foto 08/11/2026 cargados';
