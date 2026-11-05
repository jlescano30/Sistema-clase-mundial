"""Avance desde el lunes: ¿cuánto programó PCP, cuánto hicimos y cuánto falta? Por día, etapa y segmento.

  Programado = Σ Cantidad Programada de las OF que la hoja PCP fecha ese día en ENGASTE / ACOND, / ENCAJADO
               (pcp.meta_pcp_dia: misma regla que MetaEngaste/MetaAcondicionado de los Power BI de Producción).
  Real       = ENGASTE: registro de engaste por OF (Hub o Power BI, el más completo; reales validados mandan en el total)
               ACONDICIONADO: ingreso de acondicionado al ERP por OF (hoja INGRESOS del PCP)
               ENROLLADO: registro de enrollado por OF (Power BI LC_Acondicionado) — avance de proceso dentro de acond.
               ENCAJADO: producto terminado ingresado (PT)
  Segmento   = LICITACION_MX (Birmex/Insomed/Impoexpo) · LICITACION_OTRAS (canal Licitaciones) · REGULAR (resto)
               según la OF en la hoja PCP; OF que no está en el PCP -> REGULAR (se cuenta aparte en 'sin_pcp').
  Ritmo requerido = meta diaria del monitor (licitación para llegar a la 1.ª entrega + regulares), para comparar.

Día en curso: se marca 'en curso' (hoy) y no se suma a la brecha cerrada.
"""
from __future__ import annotations

import datetime as dt

import pandas as pd

from scm import pcp

SEGMENTOS = ["LICITACION_MX", "LICITACION_OTRAS", "REGULAR"]
ETAPAS = ["ENGASTE", "ENROLLADO", "ACONDICIONADO", "ENCAJADO"]


def lunes(d: dt.date) -> dt.date:
    return d - dt.timedelta(days=d.weekday())


def _fechas(s: pd.Series) -> pd.Series:
    return pd.to_datetime(s, errors="coerce").dt.date


def mapa_segmento(t: dict) -> dict:
    """orden_fabricacion -> segmento (hoja PCP; si falta, hoja BD)."""
    out = {}
    for k in ("lotes_pcp", "plan_pcp_of"):  # el PCP vigente pisa a la BD antigua
        of = t.get(k)
        if of is None or of.empty or "orden_fabricacion" not in of:
            continue
        lic = of.licitacion_mexico if "licitacion_mexico" in of else pd.Series(False, index=of.index)
        canal = of.canal if "canal" in of else pd.Series("", index=of.index)
        for o, c, l in zip(of.orden_fabricacion.astype(str).str.strip(), canal, lic.fillna(False)):
            out[o] = pcp.segmento(c, l)
    return out


def _real_por_of(df: pd.DataFrame, col_fecha: str, col_of: str, col_cant: str, seg: dict, etapa: str,
                 d1: dt.date, d2: dt.date) -> pd.DataFrame:
    if df is None or df.empty:
        return pd.DataFrame(columns=["fecha", "etapa", "segmento", "real", "sin_pcp"])
    x = pd.DataFrame({"fecha": _fechas(df[col_fecha]), "of": df[col_of].astype(str).str.strip(),
                      "cant": pd.to_numeric(df[col_cant], errors="coerce")})
    x = x[(x.fecha >= d1) & (x.fecha <= d2) & x.cant.notna()]
    x["segmento"] = x.of.map(seg)
    x["sin_pcp"] = x.cant.where(x.segmento.isna(), 0)
    x["segmento"] = x.segmento.fillna("REGULAR")
    g = x.groupby(["fecha", "segmento"], as_index=False).agg(real=("cant", "sum"), sin_pcp=("sin_pcp", "sum"))
    return g.assign(etapa=etapa)


def _validar_totales(real: pd.DataFrame, validados: pd.DataFrame | None) -> pd.DataFrame:
    """Si hay un real validado (Grafana) para el día, el total del día es ese; se reparte en proporción a los segmentos."""
    if validados is None or validados.empty or real.empty:
        return real
    v = validados.copy()
    v["fecha"] = _fechas(v.fecha)
    v["operacion"] = v.operacion.astype(str).str.upper().replace({"PT": "ENCAJADO"})
    v = v.groupby(["fecha", "operacion"]).cantidad.last()
    real = real.copy()
    for (f, op), total in v.items():
        m = (real.fecha == f) & (real.etapa == op)
        actual = real.loc[m, "real"].sum()
        if actual > 0 and pd.notna(total):
            real.loc[m, "real"] = real.loc[m, "real"] * float(total) / actual
    return real


def construir(t: dict, gold: dict, hoy: dt.date, desde: dt.date | None = None) -> dict[str, pd.DataFrame]:
    desde = desde or lunes(hoy)
    seg = mapa_segmento(t)
    # ---- programado (PCP)
    meta = t.get("meta_pcp_dia")
    if (meta is None or meta.empty) and t.get("plan_pcp_of") is not None:
        meta = pcp.meta_pcp_dia(t["plan_pcp_of"])
    prog = pd.DataFrame(columns=["fecha", "etapa", "segmento", "programado"])
    if meta is not None and len(meta):
        m = meta.copy()
        m["fecha"] = _fechas(m.fecha)
        m = m[(m.fecha >= desde) & (m.fecha <= hoy)]
        prog = m.groupby(["fecha", "etapa", "segmento"], as_index=False).cantidad.sum().rename(columns={"cantidad": "programado"})
    # ---- real
    partes = [_real_por_of(t.get("produccion_real"), "Fecha", "OrdenFabricacion", "Cantidad", seg, "ENGASTE", desde, hoy)]
    rop = t.get("real_operacion_pcp", t.get("real_operacion_dia"))
    if rop is not None and len(rop):
        for op, etapa in (("ACONDICIONADO", "ACONDICIONADO"), ("PT", "ENCAJADO")):
            partes.append(_real_por_of(rop[rop.operacion == op], "fecha", "orden_fabricacion", "cantidad", seg, etapa, desde, hoy))
    ac = t.get("acond_actividad_dia")
    if ac is not None and len(ac):
        partes.append(_real_por_of(ac[ac.actividad == "Enrollado"], "fecha", "orden_fabricacion", "cantidad", seg, "ENROLLADO",
                                   desde, hoy))
    real = pd.concat([p for p in partes if len(p)], ignore_index=True) if any(len(p) for p in partes) else \
        pd.DataFrame(columns=["fecha", "etapa", "segmento", "real", "sin_pcp"])
    real = _validar_totales(real, t.get("reales_validados"))
    # ---- grilla completa: todos los días × etapas × segmentos (un día sin registro es 0 solo si ya cerró y hubo programa)
    dias = [desde + dt.timedelta(days=i) for i in range((hoy - desde).days + 1)]
    grilla = pd.MultiIndex.from_product([dias, ETAPAS, SEGMENTOS], names=["fecha", "etapa", "segmento"]).to_frame(index=False)
    df = grilla.merge(prog, how="left").merge(real, how="left")
    df["programado"] = df.programado.fillna(0.0)
    hay_real = df.groupby(["fecha", "etapa"]).real.transform(lambda s: s.notna().any())
    df["real"] = df.real.where(df.real.notna(), 0.0).where(hay_real)  # etapa sin ningún registro ese día = sin dato
    df["sin_pcp"] = df.sin_pcp.fillna(0.0)
    df["brecha"] = df.programado - df.real.fillna(0)
    df["estado_dia"] = ["en curso" if f == hoy else "cerrado" for f in df.fecha]
    # ---- ritmo requerido (monitor): meta diaria de licitación México y de regulares
    md = gold.get("fact_monitor_dia")
    ritmo = {"LICITACION_MX": None, "REGULAR": None}
    if md is not None and len(md):
        r0 = md.iloc[0]
        ritmo = {"LICITACION_MX": float(r0.meta_licitacion), "REGULAR": float(r0.meta_regulares)}
    df["ritmo_requerido"] = [ritmo.get(s) if f.weekday() < 6 else None for f, s in zip(df.fecha, df.segmento)]
    fuente = t.get("fuente_engaste_dia", pd.DataFrame())
    return {"fact_semana_dia": df[["fecha", "etapa", "segmento", "programado", "real", "brecha", "sin_pcp", "ritmo_requerido",
                                   "estado_dia"]],
            "dim_fuente_engaste_dia": fuente}


def resumen_json(sem: pd.DataFrame, fuente: pd.DataFrame | None, hoy: dt.date) -> dict:
    """Estructura para la pestaña 'Semana' del HTML."""
    if sem is None or sem.empty:
        return {}
    s = sem.copy()
    s["fecha"] = _fechas(s.fecha)
    dias = []
    for f, g in s.groupby("fecha"):
        fila = {"fecha": str(f), "dia": ["Lun", "Mar", "Mié", "Jue", "Vie", "Sáb", "Dom"][f.weekday()],
                "estado": "en curso" if f == hoy else "cerrado"}
        for etapa in ETAPAS:
            e = g[g.etapa == etapa]
            fila[etapa] = {seg: {"prog": float(x.programado.sum()), "real": None if x.real.isna().all() else float(x.real.sum())}
                           for seg, x in e.groupby("segmento")}
            fila[etapa]["sin_pcp"] = float(e.sin_pcp.sum())
        dias.append(fila)
    cerr = s[s.fecha < hoy]
    tot = {}
    for etapa in ETAPAS:
        e = cerr[cerr.etapa == etapa]
        tot[etapa] = {seg: {"prog": float(x.programado.sum()), "real": None if x.real.isna().all() else float(x.real.sum()),
                            "ritmo": float(x.ritmo_requerido.sum()) if x.ritmo_requerido.notna().any() else None}
                      for seg, x in e.groupby("segmento")}
    hoy_tot = {etapa: (None if s[(s.fecha == hoy) & (s.etapa == etapa)].real.isna().all()
                       else float(s[(s.fecha == hoy) & (s.etapa == etapa)].real.sum())) for etapa in ETAPAS}
    fu = []
    if fuente is not None and len(fuente):
        f2 = fuente.copy()
        f2["fecha"] = _fechas(f2.fecha)
        fu = [{"fecha": str(r.fecha), "hub": None if pd.isna(r.hub) else float(r.hub), "pbix": None if pd.isna(r.pbix) else float(r.pbix),
               "fuente": r.fuente} for r in f2[f2.fecha >= s.fecha.min()].itertuples()]
    return {"desde": str(s.fecha.min()), "hasta": str(s.fecha.max()), "hoy": str(hoy), "dias": dias,
            "cerrado": tot, "hoy_real": hoy_tot, "fuente_engaste": fu}
