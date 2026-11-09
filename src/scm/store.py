"""Almacenamiento para la app de producción.

GoldStore    -> lectura del Gold. SCM_GOLD_SOURCE=excel (archivo data/gold/gold_scm.xlsx) | sql (esquema gold_scm en 60.28)
CaptureStore -> escritura de lo que planta registra desde web/celular (tablas prd.scm_*).
                SCM_PRD_URL = sqlite:///data/prd_scm.db (desarrollo) | mssql+pyodbc://... (producción, esquema prd)
"""
from __future__ import annotations

import datetime as dt
import math
import os
from pathlib import Path

import pandas as pd
from sqlalchemy import Column, Date, DateTime, Float, Integer, MetaData, String, Table, create_engine, select

ROOT = Path(__file__).resolve().parents[2]

GOLD_TABLAS = ["meta", "agg_escenarios", "recomendaciones", "fact_sim_escenario_dia", "fact_sim_persona_dia", "dim_persona",
               "fact_demanda", "fact_real_persona_dia", "fact_real_dia", "dim_tasa_engaste", "dim_proceso_scm",
               "fact_headcount_proceso_turno", "fact_plan_engaste_dia", "fact_real_operacion_dia",
               "agg_cumplimiento_engaste_dia", "fact_lotes_mexico", "agg_sensibilidad_maquinas",
               "agg_personal_proceso", "dim_productividad_proceso", "fact_monitor_dia", "fact_pedidos"]


def _json(v):
    if v is None or (isinstance(v, float) and math.isnan(v)):
        return None
    if isinstance(v, (pd.Timestamp, dt.datetime)):
        return v.isoformat()[:19] if (v.hour or v.minute) else v.date().isoformat()
    if isinstance(v, dt.date):
        return v.isoformat()
    if hasattr(v, "item"):
        return v.item()
    return v


def registros(df: pd.DataFrame) -> list[dict]:
    return [{k: _json(v) for k, v in r.items()} for r in df.to_dict("records")]


class GoldStore:
    def __init__(self):
        self.fuente = os.environ.get("SCM_GOLD_SOURCE", "excel")
        self.path = Path(os.environ.get("SCM_GOLD_XLSX", ROOT / "data" / "gold" / "gold_scm.xlsx"))
        self._cache, self._mtime = None, None

    def tablas(self) -> dict[str, pd.DataFrame]:
        if self.fuente == "sql":
            from scm import sources
            return {t: sources.query(f"SELECT * FROM gold_scm.{t}") for t in GOLD_TABLAS}
        if not self.path.exists():  # servidor recién instalado: sin Gold aún, el tablero sigue con producción en vivo
            return {}
        m = self.path.stat().st_mtime
        if self._cache is None or m != self._mtime:  # se recarga solo cuando el job regenera el archivo
            self._cache, self._mtime = pd.read_excel(self.path, sheet_name=None), m
        return self._cache

    def generado(self) -> str:
        meta = self.tablas().get("meta")
        return str(dict(zip(meta.clave, meta.valor)).get("generado", "")) if meta is not None else ""


md = MetaData()
registro_turno = Table(
    "scm_registro_turno", md,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("fecha", Date, nullable=False), Column("turno", String(4), nullable=False),
    Column("proceso", String(30), nullable=False), Column("orden_fabricacion", String(30)),
    Column("cod_persona", String(20)), Column("maquina", String(20)),
    Column("unidades_buenas", Float, nullable=False), Column("unidades_merma", Float, default=0),
    Column("causa_merma", String(40)), Column("personas", Integer), Column("minutos_paro", Float, default=0),
    Column("causa_paro", String(40)), Column("comentario", String(400)),
    Column("usuario", String(120)), Column("ts_registro", DateTime, nullable=False),
)
asistencia_ajuste = Table(
    "scm_asistencia_ajuste", md,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("fecha", Date, nullable=False), Column("turno", String(4), nullable=False),
    Column("proceso", String(30), nullable=False), Column("cod_persona", String(20), nullable=False),
    Column("estado", String(30), nullable=False), Column("motivo", String(200)),
    Column("usuario", String(120)), Column("ts_registro", DateTime, nullable=False),
)


class CaptureStore:
    def __init__(self, url: str | None = None):
        url = url or os.environ.get("SCM_PRD_URL", f"sqlite:///{(ROOT / 'data' / 'prd_scm.db').as_posix()}")
        if url.startswith("sqlite"):
            Path(url.replace("sqlite:///", "")).parent.mkdir(parents=True, exist_ok=True)
        schema = None if url.startswith("sqlite") else "prd"
        for t in (registro_turno, asistencia_ajuste):
            t.schema = schema
        self.engine = create_engine(url, future=True)
        if url.startswith("sqlite"):
            md.create_all(self.engine)  # en SQL Server las tablas se crean con sql/prd/ddl_prd_scm.sql (DBA)

    def insertar(self, tabla: Table, fila: dict) -> int:
        fila = {**fila, "ts_registro": dt.datetime.now()}
        with self.engine.begin() as cn:
            return cn.execute(tabla.insert().values(**fila)).inserted_primary_key[0]

    def listar(self, tabla: Table, fecha: dt.date | None = None) -> list[dict]:
        q = select(tabla).order_by(tabla.c.id.desc())
        if fecha:
            q = q.where(tabla.c.fecha == fecha)
        with self.engine.connect() as cn:
            return registros(pd.DataFrame(cn.execute(q.limit(500)).mappings().all()))
