-- Tablas transaccionales de la app SCM (lo que planta registra desde web/celular).
-- Servidor: 172.168.60.28 · Base: DWH_DATASET_UNILENE · Esquema: prd  (lo ejecuta el DBA una vez)
-- La API escribe aquí con una cuenta con INSERT/SELECT solo sobre el esquema prd.
-- El pipeline las toma como fuente: brz.prd_scm_* -> slv.scm_* -> gold_scm.fact_monitor_dia.

IF NOT EXISTS (SELECT 1 FROM sys.schemas WHERE name = 'prd') EXEC('CREATE SCHEMA prd');
GO

CREATE TABLE prd.scm_registro_turno (
    id                 INT IDENTITY(1,1) PRIMARY KEY,
    fecha              DATE          NOT NULL,
    turno              VARCHAR(4)    NOT NULL CHECK (turno IN ('T1', 'T2')),
    proceso            VARCHAR(30)   NOT NULL CHECK (proceso IN ('ENGASTE','ENROLLADO_ENSOBRADO','ETIQUETADO','SELLADO_SQG','ESTERILIZADO','SELLADO_SINT_ABS','ENCAJADO')),
    orden_fabricacion  VARCHAR(30)   NULL,
    cod_persona        VARCHAR(20)   NULL,
    maquina            VARCHAR(20)   NULL,
    unidades_buenas    FLOAT         NOT NULL CHECK (unidades_buenas >= 0),
    unidades_merma     FLOAT         NOT NULL DEFAULT 0 CHECK (unidades_merma >= 0),
    causa_merma        VARCHAR(40)   NULL,
    personas           INT           NULL,
    minutos_paro       FLOAT         NOT NULL DEFAULT 0,
    causa_paro         VARCHAR(40)   NULL,
    comentario         NVARCHAR(400) NULL,
    usuario            VARCHAR(120)  NOT NULL,          -- UPN de Entra ID (auditoría)
    ts_registro        DATETIME2     NOT NULL DEFAULT SYSDATETIME()
);
CREATE INDEX ix_scm_registro_turno_fecha ON prd.scm_registro_turno (fecha, proceso, turno);
GO

CREATE TABLE prd.scm_asistencia_ajuste (
    id           INT IDENTITY(1,1) PRIMARY KEY,
    fecha        DATE          NOT NULL,
    turno        VARCHAR(4)    NOT NULL,
    proceso      VARCHAR(30)   NOT NULL,
    cod_persona  VARCHAR(20)   NOT NULL,
    estado       VARCHAR(30)   NOT NULL,
    motivo       NVARCHAR(200) NULL,
    usuario      VARCHAR(120)  NOT NULL,
    ts_registro  DATETIME2     NOT NULL DEFAULT SYSDATETIME()
);
CREATE INDEX ix_scm_asistencia_ajuste_fecha ON prd.scm_asistencia_ajuste (fecha, proceso);
GO
-- Sin borrado físico: las correcciones se registran como nueva fila (la última por clave gana en Silver).
