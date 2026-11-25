"""PCP en base de datos: capa de datos del registro diario de Producción y PCP (reemplaza «UNIFICADO PCP.xlsm»).

Tablas = esquema pcp de sql/pcp/01_esquema_pcp.sql (mismos nombres de tablas y columnas).
  SCM_PCP_DB_URL = mssql+pyodbc://...  (producción; las tablas las crea el DBA con sql/pcp/01..03)
                 = sin definir          -> SQLite en data/pcp.db (pruebas locales, sin servidor; sin esquema)

Reglas:
  - Eficiencia = Σhicimos / Σdebimos. Nunca se promedian eficiencias.
  - Turno DIA24 = consolidado del día (lo que se importa del Excel). Si un área registró por turnos ese día,
    el consolidado se ignora al sumar (no se cuenta dos veces).
  - canal_codigo / familia_codigo NULL en backlog y programa = total reportado por PCP.
  - El Excel solo se LEE (openpyxl read_only); nunca se escribe.

CLI:
  python -m scm.pcp_db --init                 crea tablas (SQLite) + catálogos + foto del 08/11/2026
  python -m scm.pcp_db --importar <xlsm>      siembra backlog, producción, metas, programa y capacidad por dado
  python -m scm.pcp_db --resumen              conteos, último backlog, debimos vs hicimos y avance de la meta
"""
from __future__ import annotations

import argparse
import calendar
import datetime as dt
import decimal
import os
import sys
import unicodedata
from pathlib import Path

from sqlalchemy import (Boolean, CheckConstraint, Column, Computed, Date, DateTime, Float, ForeignKey, Integer, MetaData,
                        Numeric, SmallInteger, String, Table, Time, UniqueConstraint, and_, create_engine, event, func,
                        select, update)
from sqlalchemy.engine import Engine

ROOT = Path(__file__).resolve().parents[2]
ESQUEMA = "pcp"

# Semáforo de debimos vs hicimos (SUPUESTO: lo valida Producción)
UMBRAL_VERDE, UMBRAL_AMARILLO = 0.95, 0.85
ESTADOS_BACKLOG = ["SIN_MP", "CONTROL_CALIDAD", "POR_LOTEAR", "EN_FABRICACION", "TOTAL_PEDIDO"]
ETIQUETA_ESTADO = {"SIN_MP": "Sin MP", "CONTROL_CALIDAD": "MP en control de calidad", "POR_LOTEAR": "Por lotear",
                   "EN_FABRICACION": "En proceso de fabricación", "TOTAL_PEDIDO": "Total de pedido"}

md = MetaData(schema=ESQUEMA)


def _auditoria():
    return [Column("creado_por", String(120), nullable=False, server_default="sistema"),
            Column("creado_en", DateTime, nullable=False, server_default=func.current_timestamp()),
            Column("modificado_en", DateTime)]


def _fk(col: str, tipo, ref: str, nullable=True, **kw):
    return Column(col, tipo, ForeignKey(f"{ESQUEMA}.{ref}"), nullable=nullable, **kw)


DEC = Numeric(10, 2, asdecimal=False)

# ------------------------------------------------ catálogos ------------------------------------------------
canal = Table("canal", md, Column("codigo", String(10), primary_key=True), Column("nombre", String(60), nullable=False, unique=True),
              Column("orden", SmallInteger, nullable=False, default=0), Column("activo", Boolean, nullable=False, default=True),
              *_auditoria())
etapa = Table("etapa", md, Column("codigo", String(20), primary_key=True), Column("nombre", String(60), nullable=False),
              Column("orden", SmallInteger, nullable=False, default=0), *_auditoria())
familia = Table("familia", md, Column("codigo", String(20), primary_key=True), Column("nombre", String(60), nullable=False),
                Column("orden", SmallInteger, nullable=False, default=0), *_auditoria())
planta = Table("planta", md, Column("codigo", String(10), primary_key=True), Column("nombre", String(80), nullable=False),
               Column("activa", Boolean, nullable=False, default=True), *_auditoria())
area = Table("area", md, Column("codigo", String(20), primary_key=True), Column("nombre", String(60), nullable=False),
             _fk("etapa_codigo", String(20), "etapa.codigo", nullable=False), Column("orden", SmallInteger, nullable=False, default=0),
             Column("dueno_nombre", String(120)), Column("dueno_correo", String(120)),
             Column("lider_nombre", String(120)), Column("lider_correo", String(120)),
             Column("activa", Boolean, nullable=False, default=True), *_auditoria())
turno = Table("turno", md, Column("codigo", String(10), primary_key=True), Column("nombre", String(60), nullable=False),
              Column("hora_inicio", Time, nullable=False), Column("hora_fin", Time, nullable=False),
              Column("horas", Numeric(4, 2, asdecimal=False), nullable=False), Column("esquema", String(10), nullable=False),
              Column("activo", Boolean, nullable=False, default=True), *_auditoria(),
              CheckConstraint("horas > 0 AND horas <= 24", name="ck_turno_horas"),
              CheckConstraint("esquema IN ('12H', '8H', '24H')", name="ck_turno_esquema"))
causa_brecha = Table("causa_brecha", md, Column("codigo", String(20), primary_key=True), Column("nombre", String(60), nullable=False),
                     Column("orden", SmallInteger, nullable=False, default=0), *_auditoria())
maquina = Table("maquina", md, Column("codigo", String(10), primary_key=True),
                _fk("planta_codigo", String(10), "planta.codigo", nullable=False),
                _fk("area_codigo", String(20), "area.codigo", nullable=False, default="ENGASTE"),
                Column("tipo_dado", String(10)), Column("estandar_turno", Integer),
                Column("operativa", Boolean, nullable=False, default=True), Column("observacion", String(200)), *_auditoria(),
                CheckConstraint("codigo LIKE 'PREE-%'", name="ck_maquina_codigo"),
                CheckConstraint("tipo_dado IN ('REDONDO', 'CUADRADO')", name="ck_maquina_dado"),
                CheckConstraint("estandar_turno >= 0", name="ck_maquina_estandar"))
capacidad_dado = Table("capacidad_dado", md, Column("dado", Numeric(5, 2, asdecimal=False), primary_key=True),
                       Column("agrupador", SmallInteger), Column("maximo_dia", Integer, nullable=False),
                       Column("maquinas", SmallInteger), Column("capacidad_persona_dia", Integer), *_auditoria(),
                       CheckConstraint("dado > 0", name="ck_dado_pos"), CheckConstraint("maximo_dia >= 0", name="ck_dado_max"))

# ------------------------------------------------ metas y programa ------------------------------------------------
meta_mes = Table("meta_mes", md, Column("mes", Date, primary_key=True), Column("segmento", String(10), primary_key=True),
                 Column("cantidad", Integer, nullable=False), *_auditoria(),
                 CheckConstraint("segmento IN ('MEXICO', 'REGULAR', 'TOTAL')", name="ck_meta_mes_seg"),
                 CheckConstraint("cantidad >= 0", name="ck_meta_mes_cant"))
meta_dia = Table("meta_dia", md, Column("fecha", Date, primary_key=True),
                 Column("area_codigo", String(20), ForeignKey(f"{ESQUEMA}.area.codigo"), primary_key=True),
                 Column("cantidad", Integer, nullable=False), Column("fuente", String(30), nullable=False, default="PCP"),
                 *_auditoria(), CheckConstraint("cantidad >= 0", name="ck_meta_dia_cant"))
programa_dia = Table("programa_dia", md, Column("id", Integer, primary_key=True, autoincrement=True),
                     Column("fecha", Date, nullable=False), _fk("etapa_codigo", String(20), "etapa.codigo", nullable=False),
                     _fk("canal_codigo", String(10), "canal.codigo"), _fk("familia_codigo", String(20), "familia.codigo"),
                     Column("cantidad", Integer), Column("horas_programadas", DEC), Column("horas_instaladas", DEC),
                     Column("maquinas", SmallInteger), *_auditoria(),
                     # anular = borrado lógico (nunca físico): la fila queda para auditoría y deja de contar
                     Column("anulado_por", String(120)), Column("anulado_en", DateTime),
                     CheckConstraint("canal_codigo IS NULL OR familia_codigo IS NULL", name="ck_programa_dim"),
                     CheckConstraint("cantidad >= 0", name="ck_programa_cant"),
                     UniqueConstraint("fecha", "etapa_codigo", "canal_codigo", "familia_codigo", name="uq_programa_dia"))
plan_capacidad_dia = Table("plan_capacidad_dia", md, Column("fecha", Date, primary_key=True),
                           Column("planta_codigo", String(10), ForeignKey(f"{ESQUEMA}.planta.codigo"), primary_key=True),
                           Column("turno_codigo", String(10), ForeignKey(f"{ESQUEMA}.turno.codigo"), primary_key=True),
                           Column("maquinas_planificadas", SmallInteger, nullable=False),
                           Column("operarios_planificados", SmallInteger, nullable=False),
                           Column("eficiencia_objetivo", Numeric(4, 3, asdecimal=False)), Column("observacion", String(300)),
                           *_auditoria(),
                           CheckConstraint("maquinas_planificadas >= 0 AND operarios_planificados >= 0", name="ck_plancap"))

# ------------------------------------------------ backlog ------------------------------------------------
backlog_foto = Table("backlog_foto", md, Column("foto_id", Integer, primary_key=True, autoincrement=True),
                     Column("fecha_corte", Date, nullable=False, unique=True), Column("fuente", String(200)),
                     Column("meta_mes", Integer), Column("falta_engastar", Integer), Column("falta_enrollar", Integer),
                     Column("falta_encajar", Integer), Column("observacion", String(500)), *_auditoria())
backlog_foto_detalle = Table("backlog_foto_detalle", md, Column("id", Integer, primary_key=True, autoincrement=True),
                             Column("foto_id", Integer, ForeignKey(f"{ESQUEMA}.backlog_foto.foto_id", ondelete="CASCADE"), nullable=False),
                             _fk("etapa_codigo", String(20), "etapa.codigo", nullable=False), _fk("canal_codigo", String(10), "canal.codigo"),
                             Column("cantidad", Integer, nullable=False), Column("stand_by", Integer, nullable=False, default=0),
                             *_auditoria(), CheckConstraint("stand_by >= 0", name="ck_bfd_standby"),
                             UniqueConstraint("foto_id", "etapa_codigo", "canal_codigo", name="uq_backlog_foto_detalle"))
backlog_estado = Table("backlog_estado", md, Column("id", Integer, primary_key=True, autoincrement=True),
                       Column("foto_id", Integer, ForeignKey(f"{ESQUEMA}.backlog_foto.foto_id", ondelete="CASCADE"), nullable=False),
                       Column("estado", String(20), nullable=False), _fk("canal_codigo", String(10), "canal.codigo"),
                       Column("cantidad", Integer, nullable=False), *_auditoria(),
                       CheckConstraint("estado IN ('SIN_MP', 'CONTROL_CALIDAD', 'POR_LOTEAR', 'EN_FABRICACION', 'TOTAL_PEDIDO')",
                                       name="ck_be_estado"),
                       UniqueConstraint("foto_id", "estado", "canal_codigo", name="uq_backlog_estado"))

# ------------------------------------------------ registro diario ------------------------------------------------
registro_area_dia = Table(
    "registro_area_dia", md, Column("id", Integer, primary_key=True, autoincrement=True),
    Column("fecha", Date, nullable=False), _fk("turno_codigo", String(10), "turno.codigo", nullable=False),
    _fk("area_codigo", String(20), "area.codigo", nullable=False), _fk("planta_codigo", String(10), "planta.codigo"),
    Column("debimos", Integer, nullable=False), Column("hicimos", Integer, nullable=False),
    Column("personas_asignadas", SmallInteger), Column("personas_presentes", SmallInteger), Column("horas", Numeric(5, 2, asdecimal=False)),
    Column("eficiencia", Float, Computed("CAST(hicimos AS FLOAT) / NULLIF(debimos, 0)", persisted=True)),
    Column("merma", Integer, nullable=False, default=0), _fk("causa_codigo", String(20), "causa_brecha.codigo"),
    Column("observacion", String(500)), Column("registrado_por", String(120), nullable=False),
    Column("fuente", String(10), nullable=False, default="APP"), *_auditoria(),
    CheckConstraint("debimos >= 0 AND hicimos >= 0 AND merma >= 0", name="ck_rad_cantidades"),
    CheckConstraint("personas_asignadas >= 0 AND personas_presentes >= 0", name="ck_rad_personas"),
    CheckConstraint("horas BETWEEN 0 AND 24", name="ck_rad_horas"),
    CheckConstraint("fuente IN ('APP', 'EXCEL')", name="ck_rad_fuente"),
    UniqueConstraint("fecha", "turno_codigo", "area_codigo", name="uq_registro_area_dia"))
asistencia_area_dia = Table(
    "asistencia_area_dia", md, Column("id", Integer, primary_key=True, autoincrement=True),
    Column("fecha", Date, nullable=False), _fk("turno_codigo", String(10), "turno.codigo", nullable=False),
    _fk("area_codigo", String(20), "area.codigo", nullable=False), Column("asignados", SmallInteger),
    Column("asistieron", SmallInteger, nullable=False, default=0), Column("vacaciones", SmallInteger, nullable=False, default=0),
    Column("permiso", SmallInteger, nullable=False, default=0), Column("descanso_medico", SmallInteger, nullable=False, default=0),
    Column("injustificado", SmallInteger, nullable=False, default=0), Column("observacion", String(300)),
    Column("registrado_por", String(120), nullable=False), *_auditoria(),
    CheckConstraint("asistieron >= 0 AND vacaciones >= 0 AND permiso >= 0 AND descanso_medico >= 0 AND injustificado >= 0",
                    name="ck_aad_no_negativos"),
    UniqueConstraint("fecha", "turno_codigo", "area_codigo", name="uq_asistencia_area_dia"))
maquina_estado_dia = Table(
    "maquina_estado_dia", md, Column("fecha", Date, primary_key=True),
    Column("maquina_codigo", String(10), ForeignKey(f"{ESQUEMA}.maquina.codigo"), primary_key=True),
    Column("operativa", Boolean, nullable=False), Column("motivo", String(200)), Column("horas_paro", Numeric(5, 2, asdecimal=False)),
    Column("registrado_por", String(120), nullable=False), *_auditoria(),
    CheckConstraint("operativa = 1 OR motivo IS NOT NULL", name="ck_med_motivo"))

TABLAS = [t.name for t in md.sorted_tables]

# ------------------------------------------------ catálogos iniciales (= sql/pcp/02_datos_iniciales.sql) -------------
CANALES = [("CD", "Compra Directa", 1), ("EXP", "Exportación", 2), ("LIC", "Licitaciones", 3),
           ("SP", "Stock Permanente", 4), ("VH", "Venta Horizontal", 5)]
ETAPAS = [("ENGASTE", "Engaste", 1), ("ACONDICIONADO", "Acondicionado (enrollado)", 2), ("ENCAJADO", "Encajado", 3),
          ("PT", "PT ingresado a almacén", 4)]
FAMILIAS = [("ACIDOS", "Ácidos", 1), ("NO_ABSORBIBLES", "No absorbibles", 2), ("CATGUT", "Catgut", 3),
            ("OFTALMICO", "Oftálmico", 4), ("MULTIEMPAQUE", "Multiempaque", 5)]
PLANTAS = [("P1", "Planta 1 · Napo 450")]
AREAS = [("ENGASTE", "Engaste", "ENGASTE", 1), ("PROBADO", "Probado", "ENGASTE", 2),
         ("ENROLLADO", "Enrollado", "ACONDICIONADO", 3), ("ACONDICIONADO", "Acondicionado", "ACONDICIONADO", 4),
         ("SELLADO", "Sellado", "ACONDICIONADO", 5), ("ESTERILIZADO", "Esterilizado", "ENCAJADO", 6),
         ("ETIQUETADO", "Etiquetado", "ENCAJADO", 7), ("TROQUELADO", "Troquelado", "ENCAJADO", 8),
         ("ENCAJADO", "Encajado / PT", "ENCAJADO", 9)]
TURNOS = [("DIA", "Día 07:00–19:00", "07:00", "19:00", 12, "12H"), ("NOCHE", "Noche 19:00–07:00", "19:00", "07:00", 12, "12H"),
          ("T1", "T1 07:00–15:00", "07:00", "15:00", 8, "8H"), ("T2", "T2 15:00–23:00", "15:00", "23:00", 8, "8H"),
          ("T3", "T3 23:00–07:00", "23:00", "07:00", 8, "8H"),
          ("DIA24", "Consolidado del día (importado del Excel)", "07:00", "07:00", 24, "24H")]
CAUSAS = [("FALTA_MP", "Falta de materia prima", 1), ("MAQUINA", "Máquina (falla / inoperativa)", 2),
          ("PERSONAL", "Falta de personal", 3), ("CALIDAD", "Calidad / liberación", 4), ("OTRO", "Otro", 5)]
DADOS = [(0.10, 640), (0.14, 1080), (0.20, 1200), (0.24, 1920), (0.28, 2400), (0.33, 2400), (0.38, 6000), (0.40, 1200),
         (0.43, 12000), (0.45, 12000), (0.48, 14400), (0.50, 28800), (0.53, 1440), (0.55, 32000), (0.58, 24000), (0.60, 51200),
         (0.61, 1600), (0.65, 51200), (0.66, 1600), (0.68, 25600), (0.70, 51200), (0.75, 16000), (0.80, 41600), (0.85, 9600),
         (0.90, 30400), (0.92, 1600), (0.99, 51200), (1.10, 7200), (1.27, 9600)]
OBS_MAQUINA = "SUPUESTO: tipo de dado y estado asignados por número; CONFIRMAR con Mantenimiento"


def _maquinas():
    """PREE-01..42 (scm/capacidad.py: 42 engastadoras, 23 redondo + 14 cuadrado operativas, 5 inoperativas). SUPUESTO."""
    for i in range(1, 43):
        cuadrado = 24 <= i <= 37
        yield {"codigo": f"PREE-{i:02d}", "planta_codigo": "P1", "area_codigo": "ENGASTE",
               "tipo_dado": "CUADRADO" if cuadrado else "REDONDO", "estandar_turno": 3500 if cuadrado else 2500,
               "operativa": i <= 37, "observacion": OBS_MAQUINA}


SNAPSHOT_0811 = {
    "fecha_corte": dt.date(2026, 11, 8), "fuente": "UNIFICADO PCP · REPORTE DE BACKLOG (imagen del 08/11/2026)",
    "meta_mes": 1_650_000, "falta_engastar": 187_354, "falta_enrollar": 1_043_976, "falta_encajar": 1_456_623,
    "observacion": "Acondicionado: la suma de canales (880,322) no cuadra con el total reportado (856,622); "
                   "CD y VH no legibles. CONFIRMAR con PCP.",
    "detalle": [("ENGASTE", "CD", 0, 0), ("ENGASTE", "EXP", 382_693, 49_032), ("ENGASTE", "LIC", 20_955, 0),
                ("ENGASTE", "SP", 153_548, 0), ("ENGASTE", "VH", 1_464, 0), ("ENGASTE", None, 558_660, 0),
                ("ACONDICIONADO", "EXP", 795_847, 81_016), ("ACONDICIONADO", "LIC", 53_055, 0),
                ("ACONDICIONADO", "SP", 31_420, 0), ("ACONDICIONADO", None, 856_622, 0),
                ("ENCAJADO", "CD", 0, 0), ("ENCAJADO", "EXP", 358_795, 96_855), ("ENCAJADO", "LIC", 51_546, 0),
                ("ENCAJADO", "SP", 2_066, 0), ("ENCAJADO", "VH", 240, 0), ("ENCAJADO", None, 412_647, 0),
                ("PT", "CD", 4_055, 0), ("PT", "EXP", 182_502, 0), ("PT", "LIC", 148, 0), ("PT", "SP", 6_672, 0),
                ("PT", None, 193_377, 0)],
    "estados": [("SIN_MP", None, 778_560), ("CONTROL_CALIDAD", None, 67_658), ("POR_LOTEAR", None, 16_616),
                ("EN_FABRICACION", None, 2_690_763), ("TOTAL_PEDIDO", None, 2_907_840)],
    "meta_dia_engaste": {"2026-11-02": 79_328, "2026-11-03": 74_346, "2026-11-04": 75_507, "2026-11-05": 79_420,
                         "2026-11-06": 75_832},
    # Engaste del 06/11 figura 0 (no digitado): no se carga para no marcar una brecha falsa.
    "produccion": {"ENGASTE": [72_942, 97_852, 99_591, 103_783, None],
                   "ACONDICIONADO": [54_956, 76_066, 102_295, 113_932, 123_536],
                   "ENCAJADO": [31_744, 20_996, 24_312, 49_671, 66_654]},
    "fechas_produccion": ["2026-11-02", "2026-11-03", "2026-11-04", "2026-11-05", "2026-11-06"],
}


# ------------------------------------------------ motor ------------------------------------------------
_motores: dict[str, Engine] = {}


def url_bd() -> str:
    return os.environ.get("SCM_PCP_DB_URL") or f"sqlite:///{(ROOT / 'data' / 'pcp.db').as_posix()}"


def motor(url: str | None = None) -> Engine:
    """Engine por URL (cacheado). En SQLite crea las tablas y siembra catálogos si están vacíos."""
    url = url or url_bd()
    if url in _motores:
        return _motores[url]
    sqlite = url.startswith("sqlite")
    if sqlite and ":memory:" not in url:
        Path(url.replace("sqlite:///", "")).parent.mkdir(parents=True, exist_ok=True)
    eng = create_engine(url, future=True)
    if sqlite:
        @event.listens_for(eng, "connect")
        def _fk_on(dbapi, _):  # SQLite no valida FK si no se pide
            dbapi.execute("PRAGMA foreign_keys = ON")
        eng = eng.execution_options(schema_translate_map={ESQUEMA: None})
        md.create_all(eng)  # en SQL Server las crea el DBA con sql/pcp/01_esquema_pcp.sql
        with eng.begin() as cn:  # BD creada antes de «anular»: agrega las columnas (solo agrega, nunca borra)
            cols = {r[1] for r in cn.exec_driver_sql("PRAGMA table_info(programa_dia)")}
            for c, tipo in (("anulado_por", "VARCHAR(120)"), ("anulado_en", "DATETIME")):
                if c not in cols:
                    cn.exec_driver_sql(f"ALTER TABLE programa_dia ADD COLUMN {c} {tipo}")
        with eng.connect() as cn:
            vacio = cn.execute(select(func.count()).select_from(canal)).scalar() == 0
        if vacio:
            sembrar_catalogos(eng)
    else:  # SQL Server: si el DBA aún no corrió sql/pcp/04_programa_anular.sql, se lee sin esas columnas
        from sqlalchemy import inspect
        try:
            cols = {c["name"] for c in inspect(eng).get_columns("programa_dia", schema=ESQUEMA)}
            if "anulado_en" not in cols:
                _SIN_ANULAR.add(id(eng))
        except Exception:
            _SIN_ANULAR.add(id(eng))
    _motores[url] = eng
    return eng


_SIN_ANULAR: set[int] = set()   # engines cuya tabla programa_dia aún no tiene anulado_por / anulado_en


def _con_anular(eng: Engine) -> bool:
    return id(eng) not in _SIN_ANULAR


def _cols_programa(eng: Engine) -> list:
    return [c for c in programa_dia.c if _con_anular(eng) or c.name not in ("anulado_por", "anulado_en")]


def _ahora() -> dt.datetime:
    return dt.datetime.now().replace(microsecond=0)


def _fecha(v) -> dt.date | None:
    if v in (None, ""):
        return None
    if isinstance(v, dt.datetime):
        return v.date()
    if isinstance(v, dt.date):
        return v
    return dt.date.fromisoformat(str(v)[:10])


def _json(v):
    if isinstance(v, (dt.datetime, dt.date, dt.time)):
        return v.isoformat()
    if isinstance(v, decimal.Decimal):
        return float(v)
    return v


def _filas(res) -> list[dict]:
    return [{k: _json(v) for k, v in dict(r).items()} for r in res.mappings().all()]


def _upsert(cn, t: Table, claves: dict, valores: dict, usuario: str = "sistema"):
    """UPDATE si existe la fila del grano (NULL = NULL en la clave), si no INSERT. Devuelve la PK (id si la hay)."""
    cond = and_(*[t.c[k].is_(None) if v is None else t.c[k] == v for k, v in claves.items()])
    fila = cn.execute(select(*t.primary_key.columns).where(cond)).mappings().first()  # solo la PK: no depende de columnas nuevas
    if fila is not None:
        if valores:
            cn.execute(update(t).where(cond).values(**valores, modificado_en=_ahora()))
        pk = list(t.primary_key.columns)
        return fila[pk[0].name] if len(pk) == 1 else None
    res = cn.execute(t.insert().values(**claves, **valores, creado_por=usuario, creado_en=_ahora()))
    pk = res.inserted_primary_key
    return pk[0] if pk and len(pk) == 1 else None


def sembrar_catalogos(eng: Engine | None = None, usuario: str = "sistema") -> None:
    eng = eng or motor()
    with eng.begin() as cn:
        for c, n, o in CANALES:
            _upsert(cn, canal, {"codigo": c}, {"nombre": n, "orden": o}, usuario)
        for c, n, o in ETAPAS:
            _upsert(cn, etapa, {"codigo": c}, {"nombre": n, "orden": o}, usuario)
        for c, n, o in FAMILIAS:
            _upsert(cn, familia, {"codigo": c}, {"nombre": n, "orden": o}, usuario)
        for c, n in PLANTAS:
            _upsert(cn, planta, {"codigo": c}, {"nombre": n}, usuario)
        for c, n, e, o in AREAS:
            _upsert(cn, area, {"codigo": c}, {"nombre": n, "etapa_codigo": e, "orden": o}, usuario)
        for c, n, hi, hf, h, esq in TURNOS:
            _upsert(cn, turno, {"codigo": c}, {"nombre": n, "hora_inicio": dt.time.fromisoformat(hi),
                                               "hora_fin": dt.time.fromisoformat(hf), "horas": h, "esquema": esq}, usuario)
        for c, n, o in CAUSAS:
            _upsert(cn, causa_brecha, {"codigo": c}, {"nombre": n, "orden": o}, usuario)
        for m in _maquinas():
            if cn.execute(select(maquina.c.codigo).where(maquina.c.codigo == m["codigo"])).first() is None:
                cn.execute(maquina.insert().values(**m, creado_por=usuario, creado_en=_ahora()))
        for d, mx in DADOS:
            _upsert(cn, capacidad_dado, {"dado": d}, {"maximo_dia": mx}, usuario)


def sembrar_snapshot_0811(eng: Engine | None = None, usuario: str = "sistema") -> int:
    """Foto inicial del 08/11/2026 (misma que sql/pcp/02_datos_iniciales.sql)."""
    eng = eng or motor()
    s = SNAPSHOT_0811
    registrar_meta_mes(dt.date(2026, 11, 1), "TOTAL", s["meta_mes"], usuario, eng)
    for f, c in s["meta_dia_engaste"].items():
        registrar_meta_dia(_fecha(f), "ENGASTE", c, usuario, eng, fuente="EXCEL")
    for area_cod, valores in s["produccion"].items():
        for f, v in zip(s["fechas_produccion"], valores):
            if v is None:
                continue
            debimos = s["meta_dia_engaste"].get(f, 0) if area_cod == "ENGASTE" else 0
            registrar_area_dia({"fecha": _fecha(f), "turno_codigo": "DIA24", "area_codigo": area_cod, "planta_codigo": "P1",
                                "debimos": debimos, "hicimos": v, "fuente": "EXCEL"}, "importacion_excel", eng)
    return registrar_backlog_foto(
        s["fecha_corte"], [dict(zip(("etapa_codigo", "canal_codigo", "cantidad", "stand_by"), d)) for d in s["detalle"]],
        [dict(zip(("estado", "canal_codigo", "cantidad"), e)) for e in s["estados"]], usuario=usuario, eng=eng,
        fuente=s["fuente"], meta_mes=s["meta_mes"], falta_engastar=s["falta_engastar"], falta_enrollar=s["falta_enrollar"],
        falta_encajar=s["falta_encajar"], observacion=s["observacion"])


def init_db(url: str | None = None, snapshot: bool = True) -> Engine:
    """SQLite: crea tablas + catálogos (+ foto 08/11). SQL Server: las tablas y vistas las crea el DBA con
    sql/pcp/01..03; aquí solo se siembran catálogos (requiere permisos de escritura sobre los catálogos)."""
    eng = motor(url)
    sembrar_catalogos(eng)
    if snapshot:
        sembrar_snapshot_0811(eng)
    return eng


# ------------------------------------------------ escrituras ------------------------------------------------
CAMPOS_REGISTRO = ["planta_codigo", "debimos", "hicimos", "personas_asignadas", "personas_presentes", "horas", "merma",
                   "causa_codigo", "observacion", "fuente"]


def registrar_area_dia(datos: dict, usuario: str, eng: Engine | None = None) -> int:
    """Upsert por (fecha, turno, área). Si hicimos < debimos en un registro de la app, la causa es obligatoria."""
    d = dict(datos)
    d.setdefault("merma", 0)
    d.setdefault("fuente", "APP")
    if d["fuente"] == "APP" and d["hicimos"] < d["debimos"] and not d.get("causa_codigo"):
        raise ValueError("Hay brecha (hicimos < debimos): indique la causa")
    claves = {"fecha": _fecha(d["fecha"]), "turno_codigo": d["turno_codigo"], "area_codigo": d["area_codigo"]}
    valores = {k: d.get(k) for k in CAMPOS_REGISTRO if k in d}
    valores["registrado_por"] = usuario
    with (eng or motor()).begin() as cn:
        return _upsert(cn, registro_area_dia, claves, valores, usuario)


def registrar_asistencia(datos: dict, usuario: str, eng: Engine | None = None) -> int:
    claves = {"fecha": _fecha(datos["fecha"]), "turno_codigo": datos["turno_codigo"], "area_codigo": datos["area_codigo"]}
    valores = {k: datos.get(k) or 0 for k in ("asistieron", "vacaciones", "permiso", "descanso_medico", "injustificado")}
    valores.update(asignados=datos.get("asignados"), observacion=datos.get("observacion"), registrado_por=usuario)
    with (eng or motor()).begin() as cn:
        return _upsert(cn, asistencia_area_dia, claves, valores, usuario)


def registrar_maquina_estado(datos: dict, usuario: str, eng: Engine | None = None) -> None:
    f = _fecha(datos["fecha"])
    if not datos["operativa"] and not datos.get("motivo"):
        raise ValueError("Máquina inoperativa: indique el motivo")
    with (eng or motor()).begin() as cn:
        _upsert(cn, maquina_estado_dia, {"fecha": f, "maquina_codigo": datos["maquina_codigo"]},
                {"operativa": bool(datos["operativa"]), "motivo": datos.get("motivo"), "horas_paro": datos.get("horas_paro"),
                 "registrado_por": usuario}, usuario)
        ultima = cn.execute(select(func.max(maquina_estado_dia.c.fecha))
                            .where(maquina_estado_dia.c.maquina_codigo == datos["maquina_codigo"])).scalar()
        if _fecha(ultima) == f:  # el catálogo refleja el último estado registrado
            cn.execute(update(maquina).where(maquina.c.codigo == datos["maquina_codigo"])
                       .values(operativa=bool(datos["operativa"]), modificado_en=_ahora()))


def registrar_backlog_foto(fecha_corte, detalle: list[dict], estados: list[dict] | None = None, usuario: str = "sistema",
                           eng: Engine | None = None, **cabecera) -> int:
    """Foto de backlog al corte (reemplaza valores de la misma fecha). detalle: etapa_codigo, canal_codigo|None, cantidad, stand_by."""
    cab = {k: cabecera.get(k) for k in ("fuente", "meta_mes", "falta_engastar", "falta_enrollar", "falta_encajar", "observacion")
           if cabecera.get(k) is not None}
    with (eng or motor()).begin() as cn:
        foto = _upsert(cn, backlog_foto, {"fecha_corte": _fecha(fecha_corte)}, cab, usuario)
        for d in detalle:
            _upsert(cn, backlog_foto_detalle, {"foto_id": foto, "etapa_codigo": d["etapa_codigo"], "canal_codigo": d.get("canal_codigo")},
                    {"cantidad": int(d["cantidad"]), "stand_by": int(d.get("stand_by") or 0)}, usuario)
        for e in estados or []:
            _upsert(cn, backlog_estado, {"foto_id": foto, "estado": e["estado"], "canal_codigo": e.get("canal_codigo")},
                    {"cantidad": int(e["cantidad"])}, usuario)
    return foto


def registrar_programa(filas: list[dict], usuario: str = "sistema", eng: Engine | None = None) -> int:
    """Filas: fecha, etapa_codigo, canal_codigo|None, familia_codigo|None, cantidad, horas_programadas, horas_instaladas, maquinas."""
    n = 0
    eng = eng or motor()
    with eng.begin() as cn:
        for f in filas:
            claves = {"fecha": _fecha(f["fecha"]), "etapa_codigo": f["etapa_codigo"], "canal_codigo": f.get("canal_codigo"),
                      "familia_codigo": f.get("familia_codigo")}
            valores = {k: f[k] for k in ("cantidad", "horas_programadas", "horas_instaladas", "maquinas") if f.get(k) is not None}
            if _con_anular(eng):  # volver a registrar una fila anulada la reactiva
                valores.update(anulado_por=None, anulado_en=None)
            _upsert(cn, programa_dia, claves, valores, usuario)
            n += 1
    return n


def anular_programa(fecha, etapa_codigo: str | None = None, canal_codigo: str | None = None,
                    familia_codigo: str | None = None, usuario: str = "sistema", eng: Engine | None = None) -> int:
    """Borrado LÓGICO del programa de una fecha (toda la fecha, una etapa o una celda etapa+canal/familia).
    La fila queda en la base con quién y cuándo la anuló; deja de contar en la Torre y en el debimos sugerido."""
    eng = eng or motor()
    if not _con_anular(eng):
        raise ValueError("La tabla pcp.programa_dia aún no tiene las columnas para anular: el DBA debe correr "
                         "sql/pcp/04_programa_anular.sql")
    p = programa_dia.c
    cond = [p.fecha == _fecha(fecha), p.anulado_en.is_(None)]
    if etapa_codigo:
        cond.append(p.etapa_codigo == etapa_codigo)
        if canal_codigo or familia_codigo:
            cond += [p.canal_codigo == canal_codigo if canal_codigo else p.canal_codigo.is_(None),
                     p.familia_codigo == familia_codigo if familia_codigo else p.familia_codigo.is_(None)]
    with eng.begin() as cn:
        res = cn.execute(update(programa_dia).where(and_(*cond)).values(anulado_por=usuario, anulado_en=_ahora(),
                                                                        modificado_en=_ahora()))
        return res.rowcount or 0


def registrar_meta_dia(fecha, area_codigo: str, cantidad: int, usuario: str = "sistema", eng: Engine | None = None,
                       fuente: str = "PCP") -> None:
    with (eng or motor()).begin() as cn:
        _upsert(cn, meta_dia, {"fecha": _fecha(fecha), "area_codigo": area_codigo}, {"cantidad": int(cantidad), "fuente": fuente}, usuario)


def registrar_meta_mes(mes, segmento: str, cantidad: int, usuario: str = "sistema", eng: Engine | None = None) -> None:
    m = _fecha(mes).replace(day=1)
    with (eng or motor()).begin() as cn:
        _upsert(cn, meta_mes, {"mes": m, "segmento": segmento}, {"cantidad": int(cantidad)}, usuario)


def registrar_plan_capacidad(datos: dict, usuario: str = "sistema", eng: Engine | None = None) -> None:
    with (eng or motor()).begin() as cn:
        _upsert(cn, plan_capacidad_dia, {"fecha": _fecha(datos["fecha"]), "planta_codigo": datos["planta_codigo"],
                                         "turno_codigo": datos["turno_codigo"]},
                {k: datos.get(k) for k in ("maquinas_planificadas", "operarios_planificados", "eficiencia_objetivo", "observacion")},
                usuario)


# ------------------------------------------------ consultas ------------------------------------------------
def catalogos(eng: Engine | None = None) -> dict:
    eng = eng or motor()
    with eng.connect() as cn:
        q = lambda t, orden: _filas(cn.execute(select(t).order_by(orden)))  # noqa: E731
        out = {"canales": q(canal, canal.c.orden), "etapas": q(etapa, etapa.c.orden), "familias": q(familia, familia.c.orden),
               "plantas": q(planta, planta.c.codigo), "areas": q(area, area.c.orden), "turnos": q(turno, turno.c.hora_inicio),
               "causas": q(causa_brecha, causa_brecha.c.orden), "maquinas": q(maquina, maquina.c.codigo),
               "capacidad_dado": q(capacidad_dado, capacidad_dado.c.dado)}
    out["estados_backlog"] = [{"codigo": e, "nombre": ETIQUETA_ESTADO[e]} for e in ESTADOS_BACKLOG]
    out["semaforo"] = {"verde": UMBRAL_VERDE, "amarillo": UMBRAL_AMARILLO, "nota": "SUPUESTO: umbrales a validar con Producción"}
    return out


def _factor_turno(cn, turno_codigo: str) -> float:
    h = cn.execute(select(turno.c.horas).where(turno.c.codigo == turno_codigo)).scalar()
    return 1.0 if not h or h >= 24 else float(h) / 24.0


def debimos_sugerido(fecha, turno_codigo: str, area_codigo: str, eng: Engine | None = None) -> dict:
    """Precarga de «debimos»: meta del día del área; si no hay, programa del día de su etapa (total o Σ canales).
    Se prorratea por horas del turno (12 h = 1/2 del día, 8 h = 1/3); DIA24 = día completo."""
    f = _fecha(fecha)
    with (eng or motor()).connect() as cn:
        k = _factor_turno(cn, turno_codigo)
        m = cn.execute(select(meta_dia.c.cantidad).where(meta_dia.c.fecha == f, meta_dia.c.area_codigo == area_codigo)).scalar()
        if m is not None:
            return {"debimos": round(m * k), "fuente": "META_DIA", "base_dia": m, "factor_turno": k}
        et = cn.execute(select(area.c.etapa_codigo).where(area.c.codigo == area_codigo)).scalar()
        p = programa_dia.c
        vivo = [p.anulado_en.is_(None)] if _con_anular(eng or motor()) else []
        tot = cn.execute(select(p.cantidad).where(p.fecha == f, p.etapa_codigo == et, p.canal_codigo.is_(None),
                                                  p.familia_codigo.is_(None), *vivo)).scalar()
        if tot is None:
            tot = cn.execute(select(func.sum(p.cantidad)).where(p.fecha == f, p.etapa_codigo == et,
                                                                p.canal_codigo.is_not(None), *vivo)).scalar()
    if tot:
        return {"debimos": round(tot * k), "fuente": "PROGRAMA_DIA", "base_dia": tot, "factor_turno": k}
    return {"debimos": 0, "fuente": "SIN_META", "base_dia": None, "factor_turno": k}


def listar_registros(fecha=None, area_codigo: str | None = None, desde=None, hasta=None, eng: Engine | None = None) -> list[dict]:
    r = registro_area_dia.c
    q = select(registro_area_dia).order_by(r.fecha.desc(), r.area_codigo, r.turno_codigo)
    if fecha:
        q = q.where(r.fecha == _fecha(fecha))
    if desde:
        q = q.where(r.fecha >= _fecha(desde))
    if hasta:
        q = q.where(r.fecha <= _fecha(hasta))
    if area_codigo:
        q = q.where(r.area_codigo == area_codigo)
    with (eng or motor()).connect() as cn:
        return _filas(cn.execute(q.limit(1000)))


def _semaforo(debimos: float, hicimos: float) -> str:
    if not debimos:
        return "SIN_META"
    e = hicimos / debimos
    return "VERDE" if e >= UMBRAL_VERDE else "AMARILLO" if e >= UMBRAL_AMARILLO else "ROJO"


def debimos_hicimos(area_codigo: str | None = None, desde=None, hasta=None, eng: Engine | None = None) -> list[dict]:
    """Debimos vs hicimos por día y área (= vista pcp.v_debimos_hicimos). Eficiencia = Σhicimos / Σdebimos."""
    r, a = registro_area_dia.c, area.c
    q = (select(r.fecha, r.turno_codigo, r.area_codigo, a.nombre.label("area_nombre"), a.etapa_codigo, a.orden, a.dueno_nombre,
                r.debimos, r.hicimos, r.merma, r.personas_asignadas, r.personas_presentes, r.horas, r.causa_codigo)
         .join(area, a.codigo == r.area_codigo))
    if area_codigo:
        q = q.where(r.area_codigo == area_codigo)
    if desde:
        q = q.where(r.fecha >= _fecha(desde))
    if hasta:
        q = q.where(r.fecha <= _fecha(hasta))
    with (eng or motor()).connect() as cn:
        filas = [dict(x) for x in cn.execute(q).mappings().all()]
    con_turnos = {(f["fecha"], f["area_codigo"]) for f in filas if f["turno_codigo"] != "DIA24"}
    grupos: dict[tuple, dict] = {}
    for f in filas:
        if f["turno_codigo"] == "DIA24" and (f["fecha"], f["area_codigo"]) in con_turnos:
            continue  # ya hay registro por turnos: el consolidado no se suma
        k = (f["fecha"], f["area_codigo"])
        g = grupos.setdefault(k, {"fecha": f["fecha"], "area_codigo": f["area_codigo"], "area_nombre": f["area_nombre"],
                                  "etapa_codigo": f["etapa_codigo"], "dueno_nombre": f["dueno_nombre"], "_orden": f["orden"],
                                  "turnos": [], "debimos": 0, "hicimos": 0, "merma": 0, "personas_asignadas": None,
                                  "personas_presentes": None, "horas": None, "causas": []})
        g["turnos"].append(f["turno_codigo"])
        for c in ("debimos", "hicimos", "merma"):
            g[c] += f[c] or 0
        for c in ("personas_asignadas", "personas_presentes", "horas"):
            if f[c] is not None:
                g[c] = (g[c] or 0) + float(f[c])
        if f["causa_codigo"] and f["causa_codigo"] not in g["causas"]:
            g["causas"].append(f["causa_codigo"])
    out = []
    for g in sorted(grupos.values(), key=lambda g: (g["fecha"], g["_orden"])):
        g.pop("_orden")
        g["brecha"] = g["debimos"] - g["hicimos"]
        g["eficiencia"] = g["hicimos"] / g["debimos"] if g["debimos"] else None
        g["semaforo"] = _semaforo(g["debimos"], g["hicimos"])
        g["und_persona"] = g["hicimos"] / g["personas_presentes"] if g["personas_presentes"] else None
        out.append({k: _json(v) for k, v in g.items()})
    return out


def backlog_ultimo(eng: Engine | None = None) -> dict:
    """Última foto de backlog: matriz etapa × canal, stand by, total reportado vs suma de canales, y estados."""
    eng = eng or motor()
    with eng.connect() as cn:
        f = cn.execute(select(backlog_foto).order_by(backlog_foto.c.fecha_corte.desc()).limit(1)).mappings().first()
        canales = _filas(cn.execute(select(canal.c.codigo, canal.c.nombre).order_by(canal.c.orden)))
        if f is None:
            return {"foto": None, "canales": canales, "etapas": [], "estados": []}
        det = cn.execute(select(backlog_foto_detalle, etapa.c.nombre.label("etapa_nombre"), etapa.c.orden)
                         .join(etapa, etapa.c.codigo == backlog_foto_detalle.c.etapa_codigo)
                         .where(backlog_foto_detalle.c.foto_id == f["foto_id"]).order_by(etapa.c.orden)).mappings().all()
        est = cn.execute(select(backlog_estado).where(backlog_estado.c.foto_id == f["foto_id"])).mappings().all()
    etapas: dict[str, dict] = {}
    for d in det:
        e = etapas.setdefault(d["etapa_codigo"], {"etapa_codigo": d["etapa_codigo"], "etapa_nombre": d["etapa_nombre"],
                                                  "canales": {}, "stand_by": 0, "suma_canales": 0, "total_reportado": None})
        if d["canal_codigo"] is None:
            e["total_reportado"] = d["cantidad"]
        else:
            e["canales"][d["canal_codigo"]] = d["cantidad"]
            e["suma_canales"] += d["cantidad"]
        e["stand_by"] += d["stand_by"] or 0
    for e in etapas.values():
        e["diferencia"] = None if e["total_reportado"] is None else e["total_reportado"] - e["suma_canales"]
    estados: dict[str, dict] = {}
    for x in est:
        s = estados.setdefault(x["estado"], {"estado": x["estado"], "nombre": ETIQUETA_ESTADO[x["estado"]], "canales": {},
                                             "total_reportado": None})
        if x["canal_codigo"] is None:
            s["total_reportado"] = x["cantidad"]
        else:
            s["canales"][x["canal_codigo"]] = x["cantidad"]
    for s in estados.values():
        s["suma_canales"] = sum(s["canales"].values())
        s["total"] = s["total_reportado"] if s["total_reportado"] is not None else s["suma_canales"]
    orden_est = {e: i for i, e in enumerate(ESTADOS_BACKLOG)}
    return {"foto": {k: _json(v) for k, v in dict(f).items()}, "canales": canales, "etapas": list(etapas.values()),
            "estados": sorted(estados.values(), key=lambda s: orden_est[s["estado"]])}


def _dias_habiles(desde: dt.date, hasta: dt.date) -> int:
    return sum(1 for i in range((hasta - desde).days + 1) if (desde + dt.timedelta(days=i)).weekday() < 5) if hasta >= desde else 0


def avance_meta(mes=None, eng: Engine | None = None) -> dict:
    """Meta del mes vs producido (hicimos) por etapa; falta calculada y la reportada por PCP en su última foto del mes."""
    eng = eng or motor()
    with eng.connect() as cn:
        if mes is None:
            hoy = dt.date.today().replace(day=1)
            hay = cn.execute(select(meta_mes.c.mes).where(meta_mes.c.mes == hoy)).first()
            mes = hoy if hay else cn.execute(select(func.max(meta_mes.c.mes))).scalar()
        if mes is None:
            return {"mes": None, "meta": None, "etapas": []}
        m0 = _fecha(mes).replace(day=1)
        m1 = m0.replace(day=calendar.monthrange(m0.year, m0.month)[1])
        metas = {r.segmento: r.cantidad for r in cn.execute(select(meta_mes).where(meta_mes.c.mes == m0))}
        foto = cn.execute(select(backlog_foto).where(backlog_foto.c.fecha_corte.between(m0, m1))
                          .order_by(backlog_foto.c.fecha_corte.desc()).limit(1)).mappings().first()
    meta = metas.get("TOTAL") if "TOTAL" in metas else (sum(metas.values()) or None)
    dh = debimos_hicimos(desde=m0, hasta=m1, eng=eng)
    ultimo = max((_fecha(r["fecha"]) for r in dh), default=None)
    restantes = _dias_habiles((ultimo or m0 - dt.timedelta(days=1)) + dt.timedelta(days=1), m1)
    clave_falta = {"ENGASTE": "falta_engastar", "ACONDICIONADO": "falta_enrollar", "ENCAJADO": "falta_encajar"}
    etapas = []
    for et, k in clave_falta.items():
        prod = sum(r["hicimos"] for r in dh if r["area_codigo"] == et)
        falta_calc = None if meta is None else meta - prod
        falta_pcp = foto[k] if foto is not None else None
        falta = falta_pcp if falta_pcp is not None else falta_calc
        etapas.append({"etapa_codigo": et, "meta": meta, "producido": prod, "falta_calculada": falta_calc,
                       "falta_reportada_pcp": falta_pcp, "avance": (prod / meta) if meta else None,
                       "ritmo_necesario_dia": round(falta / restantes) if falta is not None and restantes else None})
    return {"mes": m0.isoformat(), "meta": meta, "metas_segmento": metas, "ultimo_dia_registrado": _json(ultimo),
            "dias_habiles_restantes": restantes, "fecha_corte_pcp": _json(foto["fecha_corte"]) if foto is not None else None,
            "etapas": etapas}


def listar_asistencia(fecha=None, eng: Engine | None = None) -> list[dict]:
    a = asistencia_area_dia.c
    q = select(asistencia_area_dia).order_by(a.fecha.desc(), a.area_codigo, a.turno_codigo)
    if fecha:
        q = q.where(a.fecha == _fecha(fecha))
    with (eng or motor()).connect() as cn:
        return _filas(cn.execute(q.limit(1000)))


def programa(desde=None, hasta=None, etapa_codigo: str | None = None, eng: Engine | None = None,
             incluir_anulados: bool = False) -> list[dict]:
    p = programa_dia.c
    eng = eng or motor()
    q = select(*_cols_programa(eng)).order_by(p.fecha, p.etapa_codigo, p.canal_codigo, p.familia_codigo)
    if _con_anular(eng) and not incluir_anulados:
        q = q.where(p.anulado_en.is_(None))
    if desde:
        q = q.where(p.fecha >= _fecha(desde))
    if hasta:
        q = q.where(p.fecha <= _fecha(hasta))
    if etapa_codigo:
        q = q.where(p.etapa_codigo == etapa_codigo)
    with (eng or motor()).connect() as cn:
        return _filas(cn.execute(q))


def maquinas_dia(fecha=None, eng: Engine | None = None) -> list[dict]:
    """Máquinas con su estado del día (si no se registró, el del catálogo)."""
    f = _fecha(fecha) or dt.date.today()
    e = maquina_estado_dia
    q = (select(maquina, e.c.operativa.label("operativa_dia"), e.c.motivo, e.c.horas_paro, e.c.registrado_por)
         .outerjoin(e, and_(e.c.maquina_codigo == maquina.c.codigo, e.c.fecha == f)).order_by(maquina.c.codigo))
    with (eng or motor()).connect() as cn:
        filas = _filas(cn.execute(q))
    for r in filas:
        r["registrado_hoy"] = r["operativa_dia"] is not None
        r["operativa_dia"] = bool(r["operativa"] if r["operativa_dia"] is None else r["operativa_dia"])
    return filas


def plan_capacidad(desde=None, hasta=None, eng: Engine | None = None) -> list[dict]:
    p = plan_capacidad_dia.c
    q = select(plan_capacidad_dia).order_by(p.fecha, p.planta_codigo, p.turno_codigo)
    if desde:
        q = q.where(p.fecha >= _fecha(desde))
    if hasta:
        q = q.where(p.fecha <= _fecha(hasta))
    with (eng or motor()).connect() as cn:
        return _filas(cn.execute(q))


def conteos(eng: Engine | None = None) -> dict:
    with (eng or motor()).connect() as cn:
        return {t.name: cn.execute(select(func.count()).select_from(t)).scalar() for t in md.sorted_tables}


# ------------------------------------------------ importación del Excel (solo lectura) ------------------------------
def _txt(v) -> str:
    return unicodedata.normalize("NFKD", str(v or "")).encode("ascii", "ignore").decode().strip().upper()


def _num(v):
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def _es_fecha(v) -> bool:
    return isinstance(v, (dt.datetime, dt.date)) and v.year >= 2020


_CANAL_TXT = {"COMPRA DIRECTA": "CD", "EXPORTACION": "EXP", "LICITACIONES": "LIC", "LICITACION": "LIC",
              "STOCK PERMANENTE": "SP", "VENTA HORIZONTAL": "VH"}
_FAMILIA_TXT = {"ACIDOS": "ACIDOS", "NO ABSORBIBLES": "NO_ABSORBIBLES", "CATGUT": "CATGUT", "OFTALMICO": "OFTALMICO",
                "MULTIEMPAQUE": "MULTIEMPAQUE"}
_ESTADO_TXT = {"SIN MP": "SIN_MP", "CONTROL DE CALIDAD": "CONTROL_CALIDAD", "X LOTEAR": "POR_LOTEAR",
               "POR LOTEAR": "POR_LOTEAR", "EN PROCESO DE FAB.": "EN_FABRICACION", "EN PROCESO DE FABRICACION": "EN_FABRICACION",
               "TOTAL DE PEDIDO": "TOTAL_PEDIDO"}
# columnas (0 = A) de la hoja PROGRAMACIÓN
C_ETQ, C_STANDBY, C_CANAL0, C_TOTAL, C_LBL_META, C_LBL_PROD, C_DIA0, C_MAXDADO = 8, 9, 14, 20, 21, 22, 23, 30


def leer_programacion(ws) -> dict:
    """Lee la hoja PROGRAMACIÓN (REPORTE DE BACKLOG, PRODUCCIÓN, meta, programa por etapa y capacidad por DADO)."""
    filas = [tuple(f) + (None,) * (50 - len(f)) for f in ws.iter_rows(min_row=1, max_row=200, max_col=50, values_only=True)]
    out = {"backlog": [], "estados": [], "produccion": [], "personas": [], "meta_dia": [], "meta": {}, "programa": [], "dados": []}

    # --- REPORTE DE BACKLOG: etapa en col I; canales en O..S; stand by (Exportación) en J; total en U
    cols_canal: dict[int, str] = {}
    vistas = set()
    for r, f in enumerate(filas[:30]):
        et = _txt(f[C_ETQ])
        if et not in ("ENGASTE", "ACONDICIONADO", "ENCAJADO", "PT") or et in vistas:
            continue
        nombres = {j: _CANAL_TXT.get(_txt(f[j])) for j in range(C_CANAL0, C_CANAL0 + 5)}
        es_cabecera = sum(bool(v) for v in nombres.values()) >= 3
        if es_cabecera and not cols_canal:
            cols_canal = {j: c for j, c in nombres.items() if c}
        if not cols_canal:
            continue
        vistas.add(et)
        val = filas[r + 1] if es_cabecera and r + 1 < len(filas) else f
        for j, c in cols_canal.items():
            if _num(val[j]) is not None:
                out["backlog"].append({"etapa_codigo": et, "canal_codigo": c, "cantidad": int(round(_num(val[j]))),
                                       "stand_by": int(_num(val[C_STANDBY]) or 0) if c == "EXP" else 0})
        if _num(f[C_TOTAL]) is not None:
            out["backlog"].append({"etapa_codigo": et, "canal_codigo": None, "cantidad": int(round(_num(f[C_TOTAL]))), "stand_by": 0})
    for f in filas[:30]:
        est = _ESTADO_TXT.get(_txt(f[C_STANDBY]))
        if est and cols_canal:
            for j, c in cols_canal.items():
                if _num(f[j]) is not None:
                    out["estados"].append({"estado": est, "canal_codigo": c, "cantidad": int(round(_num(f[j])))})
            if _num(f[C_TOTAL]) is not None:
                out["estados"].append({"estado": est, "canal_codigo": None, "cantidad": int(round(_num(f[C_TOTAL])))})

    # --- PRODUCCIÓN por día (fechas en X..AD, etiqueta en W) y meta de engaste
    r_hdr = next((r for r, f in enumerate(filas[:25]) if sum(_es_fecha(v) for v in f[C_DIA0:C_DIA0 + 7]) >= 3), None)
    if r_hdr is not None:
        dias = {j: _fecha(filas[r_hdr][j]) for j in range(C_DIA0, C_DIA0 + 7) if _es_fecha(filas[r_hdr][j])}
        actual = None
        for f in filas[r_hdr + 1:r_hdr + 16]:
            e = _txt(f[C_LBL_PROD])
            if e in ("ENGASTE", "ACONDICIONADO", "ENCAJADO"):
                actual, destino = e, "produccion"
            elif e.startswith("NUM.PERSONAS") or e.startswith("NUM. PERSONAS"):
                destino = "personas"
            elif e.startswith("META ENGASTE"):
                actual, destino = "ENGASTE", "meta_dia"
            else:
                continue
            for j, d in dias.items():
                v = _num(f[j])
                if actual and v and v > 0:
                    out[destino].append({"fecha": d, "area_codigo": actual, "valor": int(round(v))})

    # --- Meta del mes y «Falta …» (etiqueta en V, valor en W)
    for f in filas[:45]:
        e = _txt(f[C_LBL_META])
        clave = ("meta_mes" if e.startswith("META") else "falta_engastar" if e.startswith("FALTA ENGASTAR")
                 else "falta_enrollar" if e.startswith("FALTA ENROLLAR") else "falta_encajar" if e.startswith("FALTA ENCAJAR") else None)
        if clave and _num(f[C_LBL_PROD]) is not None and clave not in out["meta"]:
            out["meta"][clave] = int(round(_num(f[C_LBL_PROD])))

    # --- Programa por etapa: cabecera con etapa en T y fechas en J..S; filas con etiqueta en I
    for r, f in enumerate(filas):
        et = _txt(f[19])
        if et not in ("ENGASTE", "ACONDICIONADO", "ENCAJADO"):
            continue
        dias = {j: _fecha(f[j]) for j in range(9, 19) if _es_fecha(f[j])}
        if len(dias) < 3:
            continue
        total: dict[dt.date, dict] = {}
        previa = None
        for g in filas[r + 1:r + 16]:
            e = _txt(g[C_ETQ])
            nums = {j: _num(g[j]) for j in dias}
            if not e and all(v is None for v in nums.values()):
                break
            canal_c, fam_c = _CANAL_TXT.get(e), _FAMILIA_TXT.get(e)
            campo = ("cantidad" if e.startswith("TOTAL PROGRAM") or (not e and previa == "canal") else
                     "horas_programadas" if e.startswith("HORAS PROGRAM") else "horas_instaladas" if e.startswith("HORAS INSTAL")
                     else "maquinas" if e.startswith("MAQUINA") else None)
            for j, d in dias.items():
                v = nums[j]
                if v is None or v < 0:
                    continue
                if canal_c or fam_c:
                    if v > 0:
                        out["programa"].append({"fecha": d, "etapa_codigo": et, "canal_codigo": canal_c, "familia_codigo": fam_c,
                                                "cantidad": int(round(v))})
                elif campo:
                    total.setdefault(d, {})[campo] = int(round(v)) if campo in ("cantidad", "maquinas") else round(v, 2)
            previa = "canal" if canal_c else "familia" if fam_c else "total"
        for d, vals in total.items():
            if any(vals.values()):
                out["programa"].append({"fecha": d, "etapa_codigo": et, "canal_codigo": None, "familia_codigo": None, **vals})

    # --- Capacidad por DADO (W = dado, AE = máx por día); primera tabla
    r_dado = next((r for r, f in enumerate(filas) if _txt(f[C_LBL_PROD]) == "DADO" and _txt(f[C_MAXDADO]).startswith("MAX")), None)
    if r_dado is not None:
        for f in filas[r_dado + 1:]:
            d, mx = _num(f[C_LBL_PROD]), _num(f[C_MAXDADO])
            if d is None:
                break
            if mx is not None and d > 0:
                out["dados"].append({"dado": round(d, 2), "maximo_dia": int(round(mx))})
    return out


def importar_desde_excel(ruta, fecha_corte=None, usuario: str = "importacion_excel", eng: Engine | None = None) -> dict:
    """Siembra la BD desde «UNIFICADO PCP.xlsm» (solo lectura): backlog del corte, producción diaria (turno DIA24),
    meta diaria de engaste, meta del mes, programa por etapa/canal/familia y capacidad por DADO."""
    import openpyxl

    ruta = Path(ruta)
    eng = eng or motor()
    wb = openpyxl.load_workbook(ruta, read_only=True, data_only=True, keep_vba=False)
    try:
        hoja = next(n for n in wb.sheetnames if _txt(n) == "PROGRAMACION")
        x = leer_programacion(wb[hoja])
    finally:
        wb.close()
    corte = _fecha(fecha_corte) or dt.date.fromtimestamp(ruta.stat().st_mtime)
    res = {"fecha_corte": corte.isoformat(), "hoja": hoja}

    if x["meta"].get("meta_mes"):
        registrar_meta_mes(corte, "TOTAL", x["meta"]["meta_mes"], usuario, eng)
    for m in x["meta_dia"]:
        registrar_meta_dia(m["fecha"], m["area_codigo"], m["valor"], usuario, eng, fuente="EXCEL")
    res["programa"] = registrar_programa(x["programa"], usuario, eng)
    with eng.begin() as cn:
        for d in x["dados"]:
            _upsert(cn, capacidad_dado, {"dado": d["dado"]}, {"maximo_dia": d["maximo_dia"]}, usuario)
    res["dados"] = len(x["dados"])

    personas = {(p["fecha"], p["area_codigo"]): p["valor"] for p in x["personas"]}
    for p in x["produccion"]:
        sug = debimos_sugerido(p["fecha"], "DIA24", p["area_codigo"], eng)
        registrar_area_dia({"fecha": p["fecha"], "turno_codigo": "DIA24", "area_codigo": p["area_codigo"], "planta_codigo": "P1",
                            "debimos": sug["debimos"], "hicimos": p["valor"],
                            "personas_presentes": personas.get((p["fecha"], p["area_codigo"])), "fuente": "EXCEL",
                            "observacion": f"Importado de {ruta.name}; debimos = {sug['fuente']}"}, usuario, eng)
    res["produccion"] = len(x["produccion"])
    res["meta_dia"] = len(x["meta_dia"])

    if x["backlog"] or x["estados"]:
        res["foto_id"] = registrar_backlog_foto(corte, x["backlog"], x["estados"], usuario, eng,
                                                fuente=f"{ruta.name} · hoja {hoja}", meta_mes=x["meta"].get("meta_mes"),
                                                falta_engastar=x["meta"].get("falta_engastar"),
                                                falta_enrollar=x["meta"].get("falta_enrollar"),
                                                falta_encajar=x["meta"].get("falta_encajar"))
    res["backlog"] = len(x["backlog"])
    res["estados"] = len(x["estados"])
    res["meta"] = x["meta"]
    return res


# ------------------------------------------------ CLI ------------------------------------------------
def _resumen(eng: Engine) -> None:
    print("BD:", eng.url.render_as_string(hide_password=True))
    for t, n in conteos(eng).items():
        print(f"  {t:<22} {n:>7,}")
    b = backlog_ultimo(eng)
    if b["foto"]:
        print(f"\nBacklog al {b['foto']['fecha_corte']}:")
        for e in b["etapas"]:
            dif = f"  (dif. {e['diferencia']:+,})" if e["diferencia"] else ""
            print(f"  {e['etapa_nombre']:<28} suma {e['suma_canales']:>10,}  reportado {e['total_reportado'] or 0:>10,}"
                  f"  stand by {e['stand_by']:>8,}{dif}")
        for s in b["estados"]:
            print(f"  {s['nombre']:<28} {s['total']:>10,}")
    print("\nDebimos vs hicimos (últimos 12):")
    for r in debimos_hicimos(eng=eng)[-12:]:
        ef = f"{r['eficiencia']:.0%}" if r["eficiencia"] is not None else "—"
        print(f"  {r['fecha']} {r['area_codigo']:<14} debimos {r['debimos']:>8,} hicimos {r['hicimos']:>8,} {ef:>5} {r['semaforo']}")
    a = avance_meta(eng=eng)
    if a["mes"]:
        print(f"\nMeta {a['mes'][:7]}: {a['meta']:,}  · días hábiles restantes {a['dias_habiles_restantes']}")
        for e in a["etapas"]:
            print(f"  {e['etapa_codigo']:<14} producido {e['producido']:>10,}  falta PCP {e['falta_reportada_pcp'] or 0:>10,}"
                  f"  ritmo/día {e['ritmo_necesario_dia'] or 0:>8,}")


def main(argv=None) -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(prog="python -m scm.pcp_db", description=__doc__.split("\n")[0])
    ap.add_argument("--init", action="store_true", help="crea tablas (SQLite), catálogos y foto del 08/11/2026")
    ap.add_argument("--sin-foto", action="store_true", help="con --init: solo catálogos")
    ap.add_argument("--importar", metavar="XLSM", help="siembra desde UNIFICADO PCP.xlsm (solo lectura)")
    ap.add_argument("--fecha-corte", help="fecha de corte de la foto de backlog (por defecto, fecha del archivo)")
    ap.add_argument("--resumen", action="store_true")
    a = ap.parse_args(argv)
    if not (a.init or a.importar or a.resumen):
        ap.print_help()
        return
    eng = motor()
    if a.init:
        init_db(snapshot=not a.sin_foto)
        print("Tablas y catálogos listos en", eng.url.render_as_string(hide_password=True))
    if a.importar:
        print(importar_desde_excel(a.importar, a.fecha_corte, eng=eng))
    if a.resumen:
        _resumen(eng)


if __name__ == "__main__":
    main()
