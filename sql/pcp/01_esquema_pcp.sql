/* =====================================================================================================================
   PCP en Base de Datos · 01 · Esquema pcp (SQL Server 2016+)
   Reemplaza el registro manual en «UNIFICADO PCP.xlsm» (hojas PROGRAMACIÓN / REPORTE DE BACKLOG) por tablas.
   Orden: 01_esquema_pcp.sql -> 02_datos_iniciales.sql -> 03_permisos.sql   (lo ejecuta el DBA una vez)
   La versión SQLite de pruebas la crea src/scm/pcp_db.py con los MISMOS nombres de tablas y columnas.

   Convenciones
   - Catálogos con clave natural corta (codigo). Hechos con id IDENTITY + UNIQUE del grano.
   - canal_codigo / familia_codigo NULL en backlog y programa = «TOTAL reportado por PCP» (sin desglose).
   - Auditoría: creado_por, creado_en, modificado_en (la API llena modificado_en al actualizar).
   - Eficiencia = hicimos / debimos por fila; al agregar SIEMPRE Σhicimos / Σdebimos (nunca promediar eficiencias).
   ===================================================================================================================== */
SET ANSI_NULLS ON;
SET QUOTED_IDENTIFIER ON;
GO
IF NOT EXISTS (SELECT 1 FROM sys.schemas WHERE name = 'pcp') EXEC('CREATE SCHEMA pcp');
GO

/* ------------------------------------------------ CATÁLOGOS ------------------------------------------------------- */
CREATE TABLE pcp.canal (
    codigo         VARCHAR(10)   NOT NULL CONSTRAINT pk_canal PRIMARY KEY,
    nombre         NVARCHAR(60)  NOT NULL CONSTRAINT uq_canal_nombre UNIQUE,
    orden          SMALLINT      NOT NULL DEFAULT 0,
    activo         BIT           NOT NULL DEFAULT 1,
    creado_por     VARCHAR(120)  NOT NULL DEFAULT SUSER_SNAME(),
    creado_en      DATETIME2(0)  NOT NULL DEFAULT SYSDATETIME(),
    modificado_en  DATETIME2(0)  NULL
);

CREATE TABLE pcp.etapa (
    codigo         VARCHAR(20)   NOT NULL CONSTRAINT pk_etapa PRIMARY KEY,
    nombre         NVARCHAR(60)  NOT NULL,
    orden          SMALLINT      NOT NULL DEFAULT 0,
    creado_por     VARCHAR(120)  NOT NULL DEFAULT SUSER_SNAME(),
    creado_en      DATETIME2(0)  NOT NULL DEFAULT SYSDATETIME(),
    modificado_en  DATETIME2(0)  NULL
);

CREATE TABLE pcp.familia (
    codigo         VARCHAR(20)   NOT NULL CONSTRAINT pk_familia PRIMARY KEY,
    nombre         NVARCHAR(60)  NOT NULL,
    orden          SMALLINT      NOT NULL DEFAULT 0,
    creado_por     VARCHAR(120)  NOT NULL DEFAULT SUSER_SNAME(),
    creado_en      DATETIME2(0)  NOT NULL DEFAULT SYSDATETIME(),
    modificado_en  DATETIME2(0)  NULL
);

CREATE TABLE pcp.planta (
    codigo         VARCHAR(10)   NOT NULL CONSTRAINT pk_planta PRIMARY KEY,
    nombre         NVARCHAR(80)  NOT NULL,
    activa         BIT           NOT NULL DEFAULT 1,
    creado_por     VARCHAR(120)  NOT NULL DEFAULT SUSER_SNAME(),
    creado_en      DATETIME2(0)  NOT NULL DEFAULT SYSDATETIME(),
    modificado_en  DATETIME2(0)  NULL
);

-- Área de planta con su dueño (jefe que responde por el número) y líder (quien registra cada turno).
CREATE TABLE pcp.area (
    codigo         VARCHAR(20)   NOT NULL CONSTRAINT pk_area PRIMARY KEY,
    nombre         NVARCHAR(60)  NOT NULL,
    etapa_codigo   VARCHAR(20)   NOT NULL CONSTRAINT fk_area_etapa REFERENCES pcp.etapa(codigo),
    orden          SMALLINT      NOT NULL DEFAULT 0,
    dueno_nombre   NVARCHAR(120) NULL,
    dueno_correo   VARCHAR(120)  NULL,
    lider_nombre   NVARCHAR(120) NULL,
    lider_correo   VARCHAR(120)  NULL,
    activa         BIT           NOT NULL DEFAULT 1,
    creado_por     VARCHAR(120)  NOT NULL DEFAULT SUSER_SNAME(),
    creado_en      DATETIME2(0)  NOT NULL DEFAULT SYSDATETIME(),
    modificado_en  DATETIME2(0)  NULL
);

CREATE TABLE pcp.turno (
    codigo         VARCHAR(10)   NOT NULL CONSTRAINT pk_turno PRIMARY KEY,
    nombre         NVARCHAR(60)  NOT NULL,
    hora_inicio    TIME(0)       NOT NULL,
    hora_fin       TIME(0)       NOT NULL,
    horas          DECIMAL(4,2)  NOT NULL CONSTRAINT ck_turno_horas CHECK (horas > 0 AND horas <= 24),
    esquema        VARCHAR(10)   NOT NULL CONSTRAINT ck_turno_esquema CHECK (esquema IN ('12H', '8H', '24H')),
    activo         BIT           NOT NULL DEFAULT 1,
    creado_por     VARCHAR(120)  NOT NULL DEFAULT SUSER_SNAME(),
    creado_en      DATETIME2(0)  NOT NULL DEFAULT SYSDATETIME(),
    modificado_en  DATETIME2(0)  NULL
);

CREATE TABLE pcp.causa_brecha (
    codigo         VARCHAR(20)   NOT NULL CONSTRAINT pk_causa_brecha PRIMARY KEY,
    nombre         NVARCHAR(60)  NOT NULL,
    orden          SMALLINT      NOT NULL DEFAULT 0,
    creado_por     VARCHAR(120)  NOT NULL DEFAULT SUSER_SNAME(),
    creado_en      DATETIME2(0)  NOT NULL DEFAULT SYSDATETIME(),
    modificado_en  DATETIME2(0)  NULL
);

CREATE TABLE pcp.maquina (
    codigo         VARCHAR(10)   NOT NULL CONSTRAINT pk_maquina PRIMARY KEY
                                 CONSTRAINT ck_maquina_codigo CHECK (codigo LIKE 'PREE-[0-9][0-9]%'),
    planta_codigo  VARCHAR(10)   NOT NULL CONSTRAINT fk_maquina_planta REFERENCES pcp.planta(codigo),
    area_codigo    VARCHAR(20)   NOT NULL DEFAULT 'ENGASTE' CONSTRAINT fk_maquina_area REFERENCES pcp.area(codigo),
    tipo_dado      VARCHAR(10)   NULL CONSTRAINT ck_maquina_dado CHECK (tipo_dado IN ('REDONDO', 'CUADRADO')),
    estandar_turno INT           NULL CONSTRAINT ck_maquina_estandar CHECK (estandar_turno >= 0),  -- und por turno de 8 h
    operativa      BIT           NOT NULL DEFAULT 1,
    observacion    NVARCHAR(200) NULL,
    creado_por     VARCHAR(120)  NOT NULL DEFAULT SUSER_SNAME(),
    creado_en      DATETIME2(0)  NOT NULL DEFAULT SYSDATETIME(),
    modificado_en  DATETIME2(0)  NULL
);

-- Capacidad por DADO (calibre de aguja) de la hoja PROGRAMACIÓN (columna «MÁX X DÍA»).
CREATE TABLE pcp.capacidad_dado (
    dado                  DECIMAL(5,2)  NOT NULL CONSTRAINT pk_capacidad_dado PRIMARY KEY CONSTRAINT ck_dado_pos CHECK (dado > 0),
    agrupador             SMALLINT      NULL,
    maximo_dia            INT           NOT NULL CONSTRAINT ck_dado_max CHECK (maximo_dia >= 0),
    maquinas              SMALLINT      NULL CONSTRAINT ck_dado_maq CHECK (maquinas >= 0),
    capacidad_persona_dia INT           NULL CONSTRAINT ck_dado_cap CHECK (capacidad_persona_dia >= 0),
    creado_por            VARCHAR(120)  NOT NULL DEFAULT SUSER_SNAME(),
    creado_en             DATETIME2(0)  NOT NULL DEFAULT SYSDATETIME(),
    modificado_en         DATETIME2(0)  NULL
);
GO

/* ------------------------------------------------ METAS Y PROGRAMA ------------------------------------------------ */
CREATE TABLE pcp.meta_mes (
    mes            DATE          NOT NULL CONSTRAINT ck_meta_mes_dia1 CHECK (DAY(mes) = 1),
    segmento       VARCHAR(10)   NOT NULL CONSTRAINT ck_meta_mes_seg CHECK (segmento IN ('MEXICO', 'REGULAR', 'TOTAL')),
    cantidad       INT           NOT NULL CONSTRAINT ck_meta_mes_cant CHECK (cantidad >= 0),
    creado_por     VARCHAR(120)  NOT NULL DEFAULT SUSER_SNAME(),
    creado_en      DATETIME2(0)  NOT NULL DEFAULT SYSDATETIME(),
    modificado_en  DATETIME2(0)  NULL,
    CONSTRAINT pk_meta_mes PRIMARY KEY (mes, segmento)
);

CREATE TABLE pcp.meta_dia (
    fecha          DATE          NOT NULL,
    area_codigo    VARCHAR(20)   NOT NULL CONSTRAINT fk_meta_dia_area REFERENCES pcp.area(codigo),
    cantidad       INT           NOT NULL CONSTRAINT ck_meta_dia_cant CHECK (cantidad >= 0),
    fuente         VARCHAR(30)   NOT NULL DEFAULT 'PCP',
    creado_por     VARCHAR(120)  NOT NULL DEFAULT SUSER_SNAME(),
    creado_en      DATETIME2(0)  NOT NULL DEFAULT SYSDATETIME(),
    modificado_en  DATETIME2(0)  NULL,
    CONSTRAINT pk_meta_dia PRIMARY KEY (fecha, area_codigo)
);

-- Programa diario: fila por canal (familia NULL), por familia (canal NULL) o total del día (ambos NULL) con horas y máquinas.
CREATE TABLE pcp.programa_dia (
    id                 INT IDENTITY(1,1) NOT NULL CONSTRAINT pk_programa_dia PRIMARY KEY,
    fecha              DATE          NOT NULL,
    etapa_codigo       VARCHAR(20)   NOT NULL CONSTRAINT fk_programa_etapa REFERENCES pcp.etapa(codigo),
    canal_codigo       VARCHAR(10)   NULL CONSTRAINT fk_programa_canal REFERENCES pcp.canal(codigo),
    familia_codigo     VARCHAR(20)   NULL CONSTRAINT fk_programa_familia REFERENCES pcp.familia(codigo),
    cantidad           INT           NULL CONSTRAINT ck_programa_cant CHECK (cantidad >= 0),
    horas_programadas  DECIMAL(10,2) NULL CONSTRAINT ck_programa_hp CHECK (horas_programadas >= 0),
    horas_instaladas   DECIMAL(10,2) NULL CONSTRAINT ck_programa_hi CHECK (horas_instaladas >= 0),
    maquinas           SMALLINT      NULL CONSTRAINT ck_programa_maq CHECK (maquinas >= 0),
    creado_por         VARCHAR(120)  NOT NULL DEFAULT SUSER_SNAME(),
    creado_en          DATETIME2(0)  NOT NULL DEFAULT SYSDATETIME(),
    modificado_en      DATETIME2(0)  NULL,
    CONSTRAINT ck_programa_dim CHECK (canal_codigo IS NULL OR familia_codigo IS NULL),
    CONSTRAINT uq_programa_dia UNIQUE (fecha, etapa_codigo, canal_codigo, familia_codigo)
);
CREATE INDEX ix_programa_dia_fecha ON pcp.programa_dia (fecha, etapa_codigo) INCLUDE (cantidad);

CREATE TABLE pcp.plan_capacidad_dia (
    fecha                  DATE          NOT NULL,
    planta_codigo          VARCHAR(10)   NOT NULL CONSTRAINT fk_plancap_planta REFERENCES pcp.planta(codigo),
    turno_codigo           VARCHAR(10)   NOT NULL CONSTRAINT fk_plancap_turno REFERENCES pcp.turno(codigo),
    maquinas_planificadas  SMALLINT      NOT NULL CONSTRAINT ck_plancap_maq CHECK (maquinas_planificadas >= 0),
    operarios_planificados SMALLINT      NOT NULL CONSTRAINT ck_plancap_ope CHECK (operarios_planificados >= 0),
    eficiencia_objetivo    DECIMAL(4,3)  NULL CONSTRAINT ck_plancap_ef CHECK (eficiencia_objetivo BETWEEN 0 AND 1.5),
    observacion            NVARCHAR(300) NULL,
    creado_por             VARCHAR(120)  NOT NULL DEFAULT SUSER_SNAME(),
    creado_en              DATETIME2(0)  NOT NULL DEFAULT SYSDATETIME(),
    modificado_en          DATETIME2(0)  NULL,
    CONSTRAINT pk_plan_capacidad_dia PRIMARY KEY (fecha, planta_codigo, turno_codigo)
);
GO

/* ------------------------------------------------ BACKLOG (foto de PCP) ------------------------------------------- */
CREATE TABLE pcp.backlog_foto (
    foto_id         INT IDENTITY(1,1) NOT NULL CONSTRAINT pk_backlog_foto PRIMARY KEY,
    fecha_corte     DATE          NOT NULL CONSTRAINT uq_backlog_foto_fecha UNIQUE,
    fuente          NVARCHAR(200) NULL,
    meta_mes        INT           NULL,          -- meta del mes vigente al corte (referencia)
    falta_engastar  INT           NULL,          -- cifras «Falta …» tal como las reporta PCP al corte
    falta_enrollar  INT           NULL,
    falta_encajar   INT           NULL,
    observacion     NVARCHAR(500) NULL,
    creado_por      VARCHAR(120)  NOT NULL DEFAULT SUSER_SNAME(),
    creado_en       DATETIME2(0)  NOT NULL DEFAULT SYSDATETIME(),
    modificado_en   DATETIME2(0)  NULL
);

-- Grano: foto × etapa × canal. canal_codigo NULL = total de la etapa reportado por PCP (para cuadrar contra la suma).
CREATE TABLE pcp.backlog_foto_detalle (
    id             INT IDENTITY(1,1) NOT NULL CONSTRAINT pk_backlog_foto_detalle PRIMARY KEY,
    foto_id        INT           NOT NULL CONSTRAINT fk_bfd_foto REFERENCES pcp.backlog_foto(foto_id) ON DELETE CASCADE,
    etapa_codigo   VARCHAR(20)   NOT NULL CONSTRAINT fk_bfd_etapa REFERENCES pcp.etapa(codigo),
    canal_codigo   VARCHAR(10)   NULL CONSTRAINT fk_bfd_canal REFERENCES pcp.canal(codigo),
    cantidad       INT           NOT NULL,       -- puede ser negativa: el Excel resta ingresos > pedido
    stand_by       INT           NOT NULL DEFAULT 0 CONSTRAINT ck_bfd_standby CHECK (stand_by >= 0),
    creado_por     VARCHAR(120)  NOT NULL DEFAULT SUSER_SNAME(),
    creado_en      DATETIME2(0)  NOT NULL DEFAULT SYSDATETIME(),
    modificado_en  DATETIME2(0)  NULL,
    CONSTRAINT uq_backlog_foto_detalle UNIQUE (foto_id, etapa_codigo, canal_codigo)
);
CREATE INDEX ix_bfd_foto ON pcp.backlog_foto_detalle (foto_id, etapa_codigo);

-- Pedidos por estado (SIN MP, en control de calidad, por lotear, en fabricación, total). canal NULL = total.
CREATE TABLE pcp.backlog_estado (
    id             INT IDENTITY(1,1) NOT NULL CONSTRAINT pk_backlog_estado PRIMARY KEY,
    foto_id        INT           NOT NULL CONSTRAINT fk_be_foto REFERENCES pcp.backlog_foto(foto_id) ON DELETE CASCADE,
    estado         VARCHAR(20)   NOT NULL CONSTRAINT ck_be_estado
                                 CHECK (estado IN ('SIN_MP', 'CONTROL_CALIDAD', 'POR_LOTEAR', 'EN_FABRICACION', 'TOTAL_PEDIDO')),
    canal_codigo   VARCHAR(10)   NULL CONSTRAINT fk_be_canal REFERENCES pcp.canal(codigo),
    cantidad       INT           NOT NULL,
    creado_por     VARCHAR(120)  NOT NULL DEFAULT SUSER_SNAME(),
    creado_en      DATETIME2(0)  NOT NULL DEFAULT SYSDATETIME(),
    modificado_en  DATETIME2(0)  NULL,
    CONSTRAINT uq_backlog_estado UNIQUE (foto_id, estado, canal_codigo)
);
GO

/* ------------------------------------------------ REGISTRO DIARIO POR ÁREA ---------------------------------------- */
-- Lo que registra el líder de cada área al cerrar su turno. turno DIA24 = consolidado del día (importado del Excel).
CREATE TABLE pcp.registro_area_dia (
    id                  INT IDENTITY(1,1) NOT NULL CONSTRAINT pk_registro_area_dia PRIMARY KEY,
    fecha               DATE          NOT NULL,
    turno_codigo        VARCHAR(10)   NOT NULL CONSTRAINT fk_rad_turno REFERENCES pcp.turno(codigo),
    area_codigo         VARCHAR(20)   NOT NULL CONSTRAINT fk_rad_area REFERENCES pcp.area(codigo),
    planta_codigo       VARCHAR(10)   NULL CONSTRAINT fk_rad_planta REFERENCES pcp.planta(codigo),
    debimos             INT           NOT NULL CONSTRAINT ck_rad_debimos CHECK (debimos >= 0),
    hicimos             INT           NOT NULL CONSTRAINT ck_rad_hicimos CHECK (hicimos >= 0),
    personas_asignadas  SMALLINT      NULL CONSTRAINT ck_rad_pasig CHECK (personas_asignadas >= 0),
    personas_presentes  SMALLINT      NULL CONSTRAINT ck_rad_ppres CHECK (personas_presentes >= 0),
    horas               DECIMAL(5,2)  NULL CONSTRAINT ck_rad_horas CHECK (horas BETWEEN 0 AND 24),
    eficiencia          AS (CAST(hicimos AS FLOAT) / NULLIF(debimos, 0)) PERSISTED,
    merma               INT           NOT NULL DEFAULT 0 CONSTRAINT ck_rad_merma CHECK (merma >= 0),
    causa_codigo        VARCHAR(20)   NULL CONSTRAINT fk_rad_causa REFERENCES pcp.causa_brecha(codigo),
    observacion         NVARCHAR(500) NULL,
    registrado_por      VARCHAR(120)  NOT NULL,
    fuente              VARCHAR(10)   NOT NULL DEFAULT 'APP' CONSTRAINT ck_rad_fuente CHECK (fuente IN ('APP', 'EXCEL')),
    creado_por          VARCHAR(120)  NOT NULL DEFAULT SUSER_SNAME(),
    creado_en           DATETIME2(0)  NOT NULL DEFAULT SYSDATETIME(),
    modificado_en       DATETIME2(0)  NULL,
    CONSTRAINT uq_registro_area_dia UNIQUE (fecha, turno_codigo, area_codigo)
);
CREATE INDEX ix_rad_fecha_area ON pcp.registro_area_dia (fecha, area_codigo) INCLUDE (debimos, hicimos, merma);

CREATE TABLE pcp.asistencia_area_dia (
    id               INT IDENTITY(1,1) NOT NULL CONSTRAINT pk_asistencia_area_dia PRIMARY KEY,
    fecha            DATE          NOT NULL,
    turno_codigo     VARCHAR(10)   NOT NULL CONSTRAINT fk_aad_turno REFERENCES pcp.turno(codigo),
    area_codigo      VARCHAR(20)   NOT NULL CONSTRAINT fk_aad_area REFERENCES pcp.area(codigo),
    asignados        SMALLINT      NULL CONSTRAINT ck_aad_asig CHECK (asignados >= 0),
    asistieron       SMALLINT      NOT NULL DEFAULT 0 CONSTRAINT ck_aad_asis CHECK (asistieron >= 0),
    vacaciones       SMALLINT      NOT NULL DEFAULT 0 CONSTRAINT ck_aad_vac CHECK (vacaciones >= 0),
    permiso          SMALLINT      NOT NULL DEFAULT 0 CONSTRAINT ck_aad_per CHECK (permiso >= 0),
    descanso_medico  SMALLINT      NOT NULL DEFAULT 0 CONSTRAINT ck_aad_dm CHECK (descanso_medico >= 0),
    injustificado    SMALLINT      NOT NULL DEFAULT 0 CONSTRAINT ck_aad_inj CHECK (injustificado >= 0),
    observacion      NVARCHAR(300) NULL,
    registrado_por   VARCHAR(120)  NOT NULL,
    creado_por       VARCHAR(120)  NOT NULL DEFAULT SUSER_SNAME(),
    creado_en        DATETIME2(0)  NOT NULL DEFAULT SYSDATETIME(),
    modificado_en    DATETIME2(0)  NULL,
    CONSTRAINT uq_asistencia_area_dia UNIQUE (fecha, turno_codigo, area_codigo)
);
CREATE INDEX ix_aad_fecha ON pcp.asistencia_area_dia (fecha);

CREATE TABLE pcp.maquina_estado_dia (
    fecha            DATE          NOT NULL,
    maquina_codigo   VARCHAR(10)   NOT NULL CONSTRAINT fk_med_maquina REFERENCES pcp.maquina(codigo),
    operativa        BIT           NOT NULL,
    motivo           NVARCHAR(200) NULL,
    horas_paro       DECIMAL(5,2)  NULL CONSTRAINT ck_med_horas CHECK (horas_paro BETWEEN 0 AND 24),
    registrado_por   VARCHAR(120)  NOT NULL,
    creado_por       VARCHAR(120)  NOT NULL DEFAULT SUSER_SNAME(),
    creado_en        DATETIME2(0)  NOT NULL DEFAULT SYSDATETIME(),
    modificado_en    DATETIME2(0)  NULL,
    CONSTRAINT pk_maquina_estado_dia PRIMARY KEY (fecha, maquina_codigo),
    CONSTRAINT ck_med_motivo CHECK (operativa = 1 OR motivo IS NOT NULL)
);
GO

/* ------------------------------------------------ VISTAS ---------------------------------------------------------- */
-- Debimos vs hicimos por día y área. Si el área registró por turnos, se ignora el consolidado DIA24 de ese día
-- (evita contar dos veces lo importado del Excel). Semáforo: VERDE >= 95 %, AMARILLO >= 85 %, ROJO < 85 % (SUPUESTO).
CREATE OR ALTER VIEW pcp.v_debimos_hicimos AS
WITH r AS (
    SELECT x.*
    FROM pcp.registro_area_dia x
    WHERE x.turno_codigo <> 'DIA24'
       OR NOT EXISTS (SELECT 1 FROM pcp.registro_area_dia y
                      WHERE y.fecha = x.fecha AND y.area_codigo = x.area_codigo AND y.turno_codigo <> 'DIA24')
)
SELECT r.fecha,
       r.area_codigo,
       a.nombre                                                   AS area_nombre,
       a.etapa_codigo,
       a.dueno_nombre,
       COUNT(*)                                                   AS turnos,
       SUM(r.debimos)                                             AS debimos,
       SUM(r.hicimos)                                             AS hicimos,
       SUM(r.debimos) - SUM(r.hicimos)                            AS brecha,
       CAST(SUM(r.hicimos) AS FLOAT) / NULLIF(SUM(r.debimos), 0)  AS eficiencia,
       SUM(r.merma)                                               AS merma,
       SUM(r.personas_asignadas)                                  AS personas_asignadas,
       SUM(r.personas_presentes)                                  AS personas_presentes,
       SUM(r.horas)                                               AS horas,
       CASE WHEN SUM(r.debimos) = 0 THEN 'SIN_META'
            WHEN CAST(SUM(r.hicimos) AS FLOAT) / SUM(r.debimos) >= 0.95 THEN 'VERDE'
            WHEN CAST(SUM(r.hicimos) AS FLOAT) / SUM(r.debimos) >= 0.85 THEN 'AMARILLO'
            ELSE 'ROJO' END                                       AS semaforo,
       MAX(r.causa_codigo)                                        AS causa_codigo
FROM r
JOIN pcp.area a ON a.codigo = r.area_codigo
GROUP BY r.fecha, r.area_codigo, a.nombre, a.etapa_codigo, a.dueno_nombre;
GO

-- Última foto de backlog por etapa × canal (fila canal NULL = total reportado por PCP).
CREATE OR ALTER VIEW pcp.v_backlog_ultimo AS
SELECT f.foto_id, f.fecha_corte, d.etapa_codigo, e.orden AS etapa_orden, d.canal_codigo, c.nombre AS canal_nombre,
       d.cantidad, d.stand_by
FROM pcp.backlog_foto f
JOIN pcp.backlog_foto_detalle d ON d.foto_id = f.foto_id
JOIN pcp.etapa e ON e.codigo = d.etapa_codigo
LEFT JOIN pcp.canal c ON c.codigo = d.canal_codigo
WHERE f.fecha_corte = (SELECT MAX(fecha_corte) FROM pcp.backlog_foto);
GO

-- Avance del mes contra la meta: producido (hicimos) por etapa y lo que falta. Producido de ENGASTE / ACONDICIONADO
-- (= «enrollar») / ENCAJADO = área del mismo código. La «falta» reportada por PCP viene de la última foto del mes.
CREATE OR ALTER VIEW pcp.v_avance_meta AS
WITH m AS (
    SELECT mes, SUM(CASE WHEN segmento = 'TOTAL' THEN cantidad END) AS meta_total,
           SUM(CASE WHEN segmento <> 'TOTAL' THEN cantidad END)      AS meta_segmentos
    FROM pcp.meta_mes GROUP BY mes
), p AS (
    SELECT DATEFROMPARTS(YEAR(fecha), MONTH(fecha), 1) AS mes, area_codigo AS etapa_codigo, SUM(hicimos) AS producido
    FROM pcp.v_debimos_hicimos
    WHERE area_codigo IN ('ENGASTE', 'ACONDICIONADO', 'ENCAJADO')
    GROUP BY DATEFROMPARTS(YEAR(fecha), MONTH(fecha), 1), area_codigo
), f AS (
    SELECT DATEFROMPARTS(YEAR(fecha_corte), MONTH(fecha_corte), 1) AS mes, fecha_corte, falta_engastar, falta_enrollar, falta_encajar,
           ROW_NUMBER() OVER (PARTITION BY YEAR(fecha_corte), MONTH(fecha_corte) ORDER BY fecha_corte DESC) AS rn
    FROM pcp.backlog_foto
)
SELECT m.mes, e.codigo AS etapa_codigo,
       COALESCE(m.meta_total, m.meta_segmentos)                         AS meta,
       COALESCE(p.producido, 0)                                         AS producido,
       COALESCE(m.meta_total, m.meta_segmentos) - COALESCE(p.producido, 0) AS falta_calculada,
       CASE e.codigo WHEN 'ENGASTE' THEN f.falta_engastar WHEN 'ACONDICIONADO' THEN f.falta_enrollar
                     WHEN 'ENCAJADO' THEN f.falta_encajar END            AS falta_reportada_pcp,
       f.fecha_corte                                                     AS fecha_corte_pcp,
       CAST(COALESCE(p.producido, 0) AS FLOAT) / NULLIF(COALESCE(m.meta_total, m.meta_segmentos), 0) AS avance
FROM m
CROSS JOIN (SELECT codigo FROM pcp.etapa WHERE codigo IN ('ENGASTE', 'ACONDICIONADO', 'ENCAJADO')) e
LEFT JOIN p ON p.mes = m.mes AND p.etapa_codigo = e.codigo
LEFT JOIN f ON f.mes = m.mes AND f.rn = 1;
GO
