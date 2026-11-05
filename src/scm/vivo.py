"""Producción "en vivo" para la Torre: cuánto se engastó, acondicionó, enrolló... en cualquier rango de fechas.

Fuente principal: vistas torre.* en SQL Server (sql/vivo/01_vistas_torre_vivo.sql), usuario de SOLO LECTURA.
  .env: SCM_VIVO_SERVER, SCM_VIVO_DATABASE, SCM_VIVO_USER, SCM_VIVO_PASSWORD  (SCM_VIVO_TTL segundos de caché, 300)
Sin SQL configurado (o si falla) usa el Gold (historia diaria de los archivos) para que la pestaña funcione igual.

Reglas: los números se calculan aquí (deterministas). Eficiencia = Σcantidad / Σesperada (engaste) o
Σseg_estandar / Σseg_reales (enrollado); nunca se promedian eficiencias. Los nombres de personas solo se
muestran en la Torre interna; no se envían al asistente IA.
"""
from __future__ import annotations

import datetime as dt
import os
import time
from pathlib import Path

import pandas as pd

from scm.store import registros

ROOT = Path(__file__).resolve().parents[2]
INPUTS = ROOT / "data" / "input" / "inputs_scm.xlsx"
EF_OBJETIVO = 0.85
MAQUINAS_ENGASTE = 45
ORDEN = ["ENGASTE", "ACONDICIONADO", "ENROLLADO", "ENSOBRADO", "ALUPOL", "ETIQUETADO", "ENCAJADO"]
PRESETS = {"hoy": "Hoy", "ayer": "Ayer", "hace7": "Mismo día de la semana pasada", "semana": "Esta semana",
           "semana_pasada": "Semana pasada", "mes": "Este mes", "mes_anterior": "Mes anterior", "rango": "Rango"}

SQL_REGISTROS = """
SELECT r.fecha, r.proceso, r.turno, r.cod_persona, p.nombre, r.lote,
       SUM(r.cantidad) AS cantidad, SUM(r.minutos) AS minutos, SUM(r.cantidad_esperada) AS esperada,
       SUM(r.seg_estandar) AS seg_estandar, SUM(r.seg_reales) AS seg_reales, SUM(r.merma) AS merma,
       MAX(r.registrado) AS ultimo
FROM torre.vw_produccion_registro r
LEFT JOIN torre.vw_persona p ON p.cod_persona = r.cod_persona
WHERE r.fecha BETWEEN ? AND ?
GROUP BY r.fecha, r.proceso, r.turno, r.cod_persona, p.nombre, r.lote
"""
SQL_HORA = """
SELECT r.proceso, r.hora, SUM(r.cantidad) AS cantidad
FROM torre.vw_produccion_registro r WHERE r.fecha = ? AND r.hora IS NOT NULL GROUP BY r.proceso, r.hora
"""
SQL_MERMA = """
SELECT fecha, cod_persona, SUM(cantidad) AS cantidad, SUM(merma) AS merma
FROM torre.vw_merma_engaste WHERE fecha BETWEEN ? AND ? GROUP BY fecha, cod_persona
"""

_cache: dict = {}


# ---------------------------------------------------------------- fechas
def rango(preset: str = "ayer", desde: dt.date | None = None, hasta: dt.date | None = None,
          hoy: dt.date | None = None) -> tuple[dt.date, dt.date, str]:
    hoy = hoy or dt.date.today()
    lunes = hoy - dt.timedelta(days=hoy.weekday())
    primero = hoy.replace(day=1)
    if preset == "hoy":
        return hoy, hoy, f"Hoy {hoy:%d/%m}"
    if preset == "hace7":
        d = hoy - dt.timedelta(days=7)
        return d, d, f"{d:%d/%m} (hace una semana)"
    if preset == "semana":
        return lunes, hoy, f"Esta semana {lunes:%d/%m}–{hoy:%d/%m}"
    if preset == "semana_pasada":
        a = lunes - dt.timedelta(days=7)
        return a, a + dt.timedelta(days=6), f"Semana pasada {a:%d/%m}–{a + dt.timedelta(days=6):%d/%m}"
    if preset == "mes":
        return primero, hoy, f"Este mes {primero:%d/%m}–{hoy:%d/%m}"
    if preset == "mes_anterior":
        fin = primero - dt.timedelta(days=1)
        return fin.replace(day=1), fin, f"Mes anterior {fin:%m/%Y}"
    if preset == "rango" and desde:
        hasta = hasta or desde
        desde, hasta = min(desde, hasta), max(desde, hasta)
        return desde, hasta, f"{desde:%d/%m/%Y}–{hasta:%d/%m/%Y}" if desde != hasta else f"{desde:%d/%m/%Y}"
    d = hoy - dt.timedelta(days=1)
    return d, d, f"Ayer {d:%d/%m}"


def rango_anterior(d1: dt.date, d2: dt.date) -> tuple[dt.date, dt.date]:
    """Periodo de comparación de igual largo justo antes (para un día: el mismo día de la semana anterior)."""
    n = (d2 - d1).days + 1
    salto = 7 if n == 1 else n
    return d1 - dt.timedelta(days=salto), d2 - dt.timedelta(days=salto)


# ---------------------------------------------------------------- SQL
def sql_configurado() -> bool:
    return bool(os.environ.get("SCM_VIVO_USER") and os.environ.get("SCM_VIVO_PASSWORD"))


def _conexion():
    import pyodbc
    return pyodbc.connect(
        f"DRIVER={{{os.environ.get('SCM_SQL_DRIVER', 'ODBC Driver 17 for SQL Server')}}};"
        f"SERVER={os.environ.get('SCM_VIVO_SERVER', '172.168.60.20')};"
        f"DATABASE={os.environ.get('SCM_VIVO_DATABASE', 'DM_PRODUCCION')};"
        f"UID={os.environ['SCM_VIVO_USER']};PWD={os.environ['SCM_VIVO_PASSWORD']};"
        "ApplicationIntent=ReadOnly;TrustServerCertificate=yes",
        timeout=20,
    )


def _leer_sql(d1: dt.date, d2: dt.date) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    clave = (d1, d2)
    ttl = int(os.environ.get("SCM_VIVO_TTL", "300"))
    if clave in _cache and time.time() - _cache[clave][0] < ttl:
        return _cache[clave][1]
    with _conexion() as cn:
        reg = pd.read_sql(SQL_REGISTROS, cn, params=[d1, d2])
        hora = pd.read_sql(SQL_HORA, cn, params=[d2])
        merma = pd.read_sql(SQL_MERMA, cn, params=[d1, d2])
    res = (reg, hora, merma)
    _cache[clave] = (time.time(), res)
    if len(_cache) > 50:
        _cache.pop(next(iter(_cache)))
    return res


# ---------------------------------------------------------------- clasificación licitación / regular
_lotes: dict = {"mtime": None, "lic": set(), "todos": set()}


def lotes_licitacion() -> tuple[set, set]:
    """Lotes de la licitación México según UNIFICADO PCP (hoja lotes_pcp de inputs_scm.xlsx)."""
    if not INPUTS.exists():
        return set(), set()
    m = INPUTS.stat().st_mtime
    if _lotes["mtime"] != m:
        try:
            lp = pd.read_excel(INPUTS, sheet_name="lotes_pcp", usecols=["lote", "licitacion_mexico"])
            lp["lote"] = lp.lote.astype(str).str.strip()
            _lotes.update(mtime=m, lic=set(lp.loc[lp.licitacion_mexico.astype(bool), "lote"]), todos=set(lp.lote))
        except Exception:  # hoja ausente o con otro formato: todo queda "sin clasificar"
            _lotes.update(mtime=m, lic=set(), todos=set())
    return _lotes["lic"], _lotes["todos"]


def _tipo(lote, lic: set, todos: set) -> str:
    if lote is None or (isinstance(lote, float) and pd.isna(lote)) or str(lote).strip() == "":
        return "sin_lote"
    lote = str(lote).strip()
    return "licitacion" if lote in lic else "regular" if lote in todos else "regular"


# ---------------------------------------------------------------- metas del Gold
def metas(g: dict, d1: dt.date, d2: dt.date) -> pd.DataFrame:
    md = g.get("fact_monitor_dia", pd.DataFrame())
    dias = pd.DataFrame({"fecha": pd.date_range(d1, d2).date})
    if md is None or md.empty:
        dias[["meta_dia", "meta_licitacion", "meta_regulares", "laborable"]] = [None, None, None, True]
        return dias
    m = md.copy()
    m["fecha"] = pd.to_datetime(m.fecha).dt.date
    cols = [c for c in ("fecha", "meta_dia", "meta_licitacion", "meta_regulares", "laborable") if c in m]
    return dias.merge(m[cols], on="fecha", how="left")


def _ef(c, e):
    return float(c) / float(e) if e and pd.notna(e) and float(e) > 0 else None


# ---------------------------------------------------------------- armado desde SQL
def _desde_sql(d1, d2, g, hoy) -> dict:
    reg, hora, merma = _leer_sql(d1, d2)
    lic, todos = lotes_licitacion()
    reg["fecha"] = pd.to_datetime(reg.fecha).dt.date
    reg["tipo"] = [_tipo(x, lic, todos) for x in reg.lote]
    for c in ("cantidad", "minutos", "esperada", "seg_estandar", "seg_reales", "merma"):
        reg[c] = pd.to_numeric(reg[c], errors="coerce")
    me = metas(g, d1, d2)

    procesos = []
    for p, df in reg.groupby("proceso"):
        tot = float(df.cantidad.sum())
        e_eng = _ef(df.cantidad[df.esperada.notna()].sum(), df.esperada.sum())
        e_enr = _ef(df.seg_estandar.sum(), df.seg_reales.sum())
        merma_pct = None
        if p == "ENGASTE" and len(merma):
            merma_pct = _ef(merma.merma.sum(), merma.cantidad.sum() + merma.merma.sum())
        elif df.merma.notna().any():
            merma_pct = _ef(df.merma.sum(), tot + df.merma.sum())
        por_tipo = df.groupby("tipo").cantidad.sum()
        dias_con = df.fecha.nunique()
        personas = df.cod_persona.nunique()
        procesos.append({
            "proceso": p, "cantidad": tot, "personas": int(personas),
            "personas_dia": round(df.groupby("fecha").cod_persona.nunique().mean(), 1) if dias_con else 0,
            "und_persona_dia": tot / max(1, df.groupby("fecha").cod_persona.nunique().sum()),
            "eficiencia": e_eng if p == "ENGASTE" else e_enr, "merma_pct": merma_pct,
            "licitacion": float(por_tipo.get("licitacion", 0)), "regular": float(por_tipo.get("regular", 0)),
            "sin_lote": float(por_tipo.get("sin_lote", 0)),
            "ultimo_registro": str(df.ultimo.max())[:16] if df.ultimo.notna().any() else None,
        })
    procesos.sort(key=lambda r: ORDEN.index(r["proceso"]) if r["proceso"] in ORDEN else 99)

    dia = reg.groupby(["fecha", "proceso"]).agg(cantidad=("cantidad", "sum"), personas=("cod_persona", "nunique")).reset_index()
    lic_dia = reg[reg.proceso == "ENGASTE"].pivot_table(index="fecha", columns="tipo", values="cantidad", aggfunc="sum").reset_index()
    turno = (reg[reg.turno.notna()].groupby(["proceso", "turno"])
             .agg(cantidad=("cantidad", "sum"), personas=("cod_persona", "nunique"),
                  esperada=("esperada", "sum")).reset_index())
    turno["und_persona"] = turno.cantidad / turno.personas.clip(lower=1)
    turno["eficiencia"] = [_ef(c, e) for c, e in zip(turno.cantidad, turno.esperada)]

    pers = (reg.groupby(["proceso", "cod_persona", "nombre"], dropna=False)
            .agg(cantidad=("cantidad", "sum"), esperada=("esperada", "sum"), seg_estandar=("seg_estandar", "sum"),
                 seg_reales=("seg_reales", "sum"), dias=("fecha", "nunique"),
                 turno=("turno", lambda s: "/".join(sorted({x for x in s if isinstance(x, str)})))).reset_index())
    pers["eficiencia"] = [(_ef(c, e) if p == "ENGASTE" else _ef(a, b))
                          for p, c, e, a, b in zip(pers.proceso, pers.cantidad, pers.esperada, pers.seg_estandar, pers.seg_reales)]
    pers["und_dia"] = pers.cantidad / pers.dias.clip(lower=1)
    if len(merma):
        mm = merma.groupby("cod_persona")[["cantidad", "merma"]].sum()
        mm["merma_pct"] = mm.merma / (mm.cantidad + mm.merma).where(lambda s: s > 0)
        pers = pers.merge(mm[["merma_pct"]], left_on="cod_persona", right_index=True, how="left")
    pers["nombre"] = pers.nombre.fillna(pers.cod_persona)
    pers = pers.sort_values(["proceso", "cantidad"], ascending=[True, False])

    return {"procesos": procesos, "dia": dia, "lic_dia": lic_dia, "turno": turno, "metas": me,
            "personas": pers.drop(columns=["cod_persona", "esperada", "seg_estandar", "seg_reales"], errors="ignore"),
            "hora": hora}


# ---------------------------------------------------------------- armado desde el Gold (sin SQL)
def _desde_gold(d1, d2, g, historia: list[dict]) -> dict:
    h = pd.DataFrame(historia or [])
    me = metas(g, d1, d2)
    if h.empty:
        return {"procesos": [], "dia": pd.DataFrame(), "lic_dia": pd.DataFrame(), "turno": pd.DataFrame(),
                "metas": me, "personas": pd.DataFrame(), "hora": pd.DataFrame()}
    h["fecha"] = pd.to_datetime(h.fecha).dt.date
    h = h[(h.fecha >= d1) & (h.fecha <= d2)]
    filas, procesos = [], []
    for col, p, pers in (("engaste", "ENGASTE", "engaste_asignados"), ("acondicionado", "ACONDICIONADO", None),
                         ("pt", "ENCAJADO", None)):
        if col not in h:
            continue
        s = pd.to_numeric(h[col], errors="coerce")
        if not s.notna().any():  # sin registro en el periodo: no se muestra como 0
            continue
        n = pd.to_numeric(h[pers], errors="coerce") if pers and pers in h else pd.Series(dtype=float)
        procesos.append({"proceso": p, "cantidad": float(s.sum()), "personas": int(n.max()) if n.notna().any() else None,
                         "personas_dia": round(float(n.mean()), 1) if n.notna().any() else None,
                         "und_persona_dia": float(s.sum() / n.sum()) if n.notna().any() and n.sum() else None,
                         "eficiencia": (float(pd.to_numeric(h.eficiencia_engaste, errors="coerce").mean())
                                        if p == "ENGASTE" and "eficiencia_engaste" in h and h.eficiencia_engaste.notna().any() else None),
                         "merma_pct": None, "licitacion": None, "regular": None, "sin_lote": None, "ultimo_registro": None})
        filas += [{"fecha": f, "proceso": p, "cantidad": v, "personas": None} for f, v in zip(h.fecha, s) if pd.notna(v)]
    return {"procesos": procesos, "dia": pd.DataFrame(filas), "lic_dia": pd.DataFrame(), "turno": pd.DataFrame(),
            "metas": me, "personas": pd.DataFrame(), "hora": pd.DataFrame()}


# ---------------------------------------------------------------- recomendaciones (reglas deterministas)
def recomendar(r: dict, meta_total: float | None, laborables: int, turnos: pd.DataFrame) -> list[dict]:
    out = []
    eng = next((p for p in r["procesos"] if p["proceso"] == "ENGASTE"), None)
    if eng and meta_total:
        brecha = meta_total - eng["cantidad"]
        if brecha > 0:
            upd = eng.get("und_persona_dia") or 0
            extra = brecha / max(1, laborables) / upd if upd else None
            out.append({"nivel": "ALTA", "titulo": f"Engaste {brecha:,.0f} und debajo de la meta del periodo",
                        "accion": (f"Faltan ~{brecha / max(1, laborables):,.0f} und/día: equivale a ~{extra:,.0f} engastadores más "
                                   f"al ritmo actual ({upd:,.0f} und/persona·día)") if extra else "Reforzar engaste",
                        "responsable": "Jefatura de Planta + RRHH"})
        else:
            out.append({"nivel": "OK", "titulo": "Engaste cumple la meta del periodo",
                        "accion": "Mantener dotación; vigilar acondicionado y encajado para que no se acumule WIP",
                        "responsable": "Supervisores"})
    if eng and eng.get("eficiencia") is not None and eng["eficiencia"] < EF_OBJETIVO:
        perdida = eng["cantidad"] / eng["eficiencia"] * EF_OBJETIVO - eng["cantidad"]
        out.append({"nivel": "MEDIA", "titulo": f"Eficiencia de engaste {eng['eficiencia']:.0%} (objetivo {EF_OBJETIVO:.0%})",
                    "accion": f"Llegar a {EF_OBJETIVO:.0%} da ~{perdida:,.0f} und más sin contratar: revisar setup, cambios de calibre y material",
                    "responsable": "Ingeniería + Supervisores"})
    t = turnos[turnos.proceso == "ENGASTE"] if len(turnos) else pd.DataFrame()
    if len(t):
        t1 = t[t.turno == "T1"].personas.sum()
        t2 = t[t.turno == "T2"].personas.sum()
        puestos = MAQUINAS_ENGASTE * 2
        if t1 + t2 < puestos:
            out.append({"nivel": "ALTA" if t2 < t1 * 0.6 else "MEDIA",
                        "titulo": f"2 turnos: {t1:.0f} personas en T1 y {t2:.0f} en T2 de {puestos} puestos (45 máquinas × 2)",
                        "accion": f"Hay {puestos - t1 - t2:.0f} puestos de engaste libres; completar T2 (21–05) antes de agregar horas extra",
                        "responsable": "RRHH + Jefatura de Planta"})
    if eng and eng.get("licitacion") is not None and eng["cantidad"]:
        share = (eng["licitacion"] or 0) / eng["cantidad"]
        out.append({"nivel": "INFO", "titulo": f"Licitación = {share:.0%} del engaste del periodo",
                    "accion": "Si la licitación va atrasada, priorizar sus lotes en la programación de engaste del día",
                    "responsable": "PCP"})
    for p in r["procesos"]:
        if p.get("merma_pct") and p["merma_pct"] > 0.03:
            out.append({"nivel": "MEDIA", "titulo": f"Merma de {p['proceso'].lower()} {p['merma_pct']:.1%}",
                        "accion": "Revisar personas y lotes con mayor merma (tabla de personas)", "responsable": "Calidad"})
    return out


# ---------------------------------------------------------------- punto de entrada
def resumen(g: dict, historia: list[dict] | None = None, preset: str = "ayer", desde: dt.date | None = None,
            hasta: dt.date | None = None, hoy: dt.date | None = None, solo_gold: bool = False) -> dict:
    hoy = hoy or dt.date.today()
    d1, d2, etiqueta = rango(preset, desde, hasta, hoy)
    fuente, aviso = "gold", None
    if sql_configurado() and not solo_gold:
        try:
            r = _desde_sql(d1, d2, g, hoy)
            fuente = "sql"
        except Exception as ex:  # sin red o sin vistas: se informa y se usa el Gold
            aviso = f"SQL no disponible ({type(ex).__name__}): se muestran datos de archivos"
            r = _desde_gold(d1, d2, g, historia)
    elif solo_gold:
        aviso = "Corte del reporte: Hub de Datos y reales validados de Grafana (SatelliteCore)"
    else:
        aviso = "Sin conexión SQL en vivo (SCM_VIVO_* en .env): datos de archivos hasta la última actualización"
        r = _desde_gold(d1, d2, g, historia)

    me = r["metas"]
    lab = int(sum(True if pd.isna(v) else bool(v) for v in me.laborable)) if "laborable" in me else len(me)
    meta_total = float(pd.to_numeric(me.meta_dia, errors="coerce").sum()) if me.meta_dia.notna().any() else None
    meta_lic = float(pd.to_numeric(me.meta_licitacion, errors="coerce").sum()) if "meta_licitacion" in me and me.meta_licitacion.notna().any() else None
    for p in r["procesos"]:
        p["meta"] = meta_total
        p["cumplimiento"] = p["cantidad"] / meta_total if meta_total else None

    dia = r["dia"]
    tabla_dia = []
    if len(dia):
        pv = dia.pivot_table(index="fecha", columns="proceso", values="cantidad", aggfunc="sum")
        lic = r["lic_dia"].set_index("fecha") if len(r["lic_dia"]) else pd.DataFrame()
        m = me.set_index("fecha")
        for f in sorted(set(pv.index) | set(m.index)):
            fila = {"fecha": str(f), "meta": _num(m.meta_dia.get(f)) if f in m.index else None,
                    "meta_licitacion": _num(m.meta_licitacion.get(f)) if "meta_licitacion" in m and f in m.index else None,
                    "meta_regulares": _num(m.meta_regulares.get(f)) if "meta_regulares" in m and f in m.index else None}
            for p in pv.columns:
                fila[p.lower()] = _num(pv[p].get(f))
            if len(lic) and f in lic.index:
                fila["engaste_licitacion"] = _num(lic.loc[f].get("licitacion"))
                fila["engaste_regular"] = _num(lic.loc[f].get("regular"))
            eng = fila.get("engaste")
            fila["cumple"] = (eng >= fila["meta"]) if eng is not None and fila["meta"] else None
            tabla_dia.append(fila)

    a1, a2 = rango_anterior(d1, d2)
    return {
        "fuente": fuente, "aviso": aviso, "actualizado": dt.datetime.now().strftime("%Y-%m-%d %H:%M"),
        "ttl_seg": int(os.environ.get("SCM_VIVO_TTL", "300")),
        "periodo": {"preset": preset, "desde": str(d1), "hasta": str(d2), "etiqueta": etiqueta, "dias": (d2 - d1).days + 1,
                    "laborables": lab, "anterior": {"desde": str(a1), "hasta": str(a2)}},
        "meta": {"total": meta_total, "licitacion": meta_lic,
                 "regulares": float(pd.to_numeric(me.meta_regulares, errors="coerce").sum()) if "meta_regulares" in me and me.meta_regulares.notna().any() else None},
        "procesos": r["procesos"],
        "por_dia": tabla_dia,
        "por_turno": registros(r["turno"]) if len(r["turno"]) else [],
        "por_hora": registros(r["hora"]) if len(r["hora"]) else [],
        "personas": registros(r["personas"].head(400)) if len(r["personas"]) else [],
        "recomendaciones": recomendar(r, meta_total, lab, r["turno"]),
        "presets": PRESETS,
    }


def _num(v):
    try:
        return None if v is None or pd.isna(v) else float(v)
    except (TypeError, ValueError):
        return None
