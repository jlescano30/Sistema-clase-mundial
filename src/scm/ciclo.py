"""Ciclo de vida de la sutura día a día: ENGASTE -> ACONDICIONADO -> ESTERILIZADO -> ENCAJADO (= producto terminado).

Tablas Gold:
  fact_ciclo_dia   fecha x etapa: meta (flujo en serie), plan PCP pendiente, real, personas asignadas/presentes, cumplimiento
  agg_periodos     etapa x periodo (semana pasada, ayer, hoy, mes): real, meta, plan, cumplimiento

Fuentes: real = INGRESOS del PCP + Hub (engaste, PT); plan = hoja PCP (plan_pcp_of); personas = Hub AsistenciaOperaciones;
ESTERILIZADO solo tiene real si planta lo registra en el Control diario (no existe en ningún sistema).
reales_validados (Reales_Validados.csv) corrige un día puntual con una cifra manual y manda sobre todo (el engaste ya viene oficial de Satélite).
"""
from __future__ import annotations

import datetime as dt

import pandas as pd

from scm import monitor, pcp

ETAPAS = ["ENGASTE", "ACONDICIONADO", "ESTERILIZADO", "ENCAJADO"]
ETIQUETA = {"ENGASTE": "Engaste", "ACONDICIONADO": "Acondicionado (enrollado, ensobrado, etiquetado, sellado)",
            "ESTERILIZADO": "Esterilizado (ETO)", "ENCAJADO": "Encajado = producto terminado"}
PROCESOS_ETAPA = {"ENGASTE": ["ENGASTE"], "ACONDICIONADO": ["ENROLLADO_ENSOBRADO", "ETIQUETADO", "SELLADO_SQG", "SELLADO_SINT_ABS"],
                  "ESTERILIZADO": ["ESTERILIZADO"], "ENCAJADO": ["ENCAJADO"]}
OPERACION_ETAPA = {"ENGASTE": "ENGASTE", "ACONDICIONADO": "ACONDICIONADO", "ENCAJADO": "PT"}


def _fecha(s: pd.Series) -> pd.Series:
    return pd.to_datetime(s, errors="coerce").dt.date


def meta_referencia(meta: pd.DataFrame, desde: dt.date, hasta: dt.date) -> pd.Series:
    """Meta diaria de PT; antes del inicio del plan se usa la del primer mes como referencia (solo L-S)."""
    m = meta.set_index("fecha").meta_dia
    primera = float(meta[meta.laborable].meta_dia.iloc[0])
    dias = [d.date() for d in pd.date_range(desde, hasta)]
    return pd.Series([m.get(d, primera if (d < meta.fecha.min() and d.weekday() < 6) else 0.0) for d in dias], index=dias)


def ciclo_dia(t: dict, meta: pd.DataFrame, desde: dt.date, hasta: dt.date, captura: pd.DataFrame | None = None) -> pd.DataFrame:
    real = t.get("real_operacion_dia", pd.DataFrame(columns=["fecha", "operacion", "cantidad"])).copy()
    real["fecha"] = _fecha(real.fecha)
    r = real.groupby(["fecha", "operacion"]).cantidad.sum().to_dict()
    fuente = {}
    val = t.get("reales_validados")
    if val is not None and len(val):
        v = val.copy()
        v["fecha"] = _fecha(v.fecha)
        for x in v.itertuples():
            r[(x.fecha, x.operacion)] = float(x.cantidad)
            fuente[(x.fecha, x.operacion)] = str(getattr(x, "fuente", "") or "validado")
    of = t.get("plan_pcp_of")
    plan = pcp.plan_etapa_dia(of) if of is not None and len(of) else pd.DataFrame(columns=["fecha", "etapa", "cantidad", "horas_std"])
    plan["fecha"] = _fecha(plan.fecha)
    p = plan.set_index(["fecha", "etapa"])
    hc = t.get("headcount_dia", pd.DataFrame(columns=["fecha", "proceso_scm", "rol", "asignados", "presentes"])).copy()
    hc["fecha"] = _fecha(hc.fecha)
    hc = hc[hc.rol == "OPERADOR"]
    cap = pd.Series(dtype=float)
    if captura is not None and len(captura):
        c = captura.copy()
        c["fecha"] = _fecha(c.fecha)
        cap = c.groupby(["fecha", "proceso"]).unidades_buenas.sum(min_count=1)
    mref = meta_referencia(meta, desde, hasta)
    filas = []
    for d in mref.index:
        for e in ETAPAS:
            op = OPERACION_ETAPA.get(e)
            real_v = r.get((d, op)) if op else None
            if e == "ESTERILIZADO" and (d, "ESTERILIZADO") in cap.index:
                real_v = cap[(d, "ESTERILIZADO")]
            if e == "ENCAJADO" and (d, "ENCAJADO") in cap.index and pd.notna(cap[(d, "ENCAJADO")]):
                real_v = cap[(d, "ENCAJADO")]  # lo registrado por el supervisor manda
            h = hc[(hc.fecha == d) & hc.proceso_scm.isin(PROCESOS_ETAPA[e])]
            filas.append({"fecha": d, "etapa": e, "etiqueta": ETIQUETA[e], "meta": round(mref[d]) or None,
                          "plan_pcp": p.cantidad.get((d, e)) if len(p) else None,
                          "horas_std_plan": p.horas_std.get((d, e)) if (len(p) and e == "ENGASTE") else None,
                          "real": real_v, "fuente_real": fuente.get((d, op)) if op else None, "asignados": h.asignados.sum() if len(h) else None,
                          "presentes": h.presentes.sum(min_count=1) if len(h) else None})
    df = pd.DataFrame(filas)
    df["cumplimiento_meta"] = (df.real / df.meta).where(df.meta > 0)
    df["cumplimiento_plan"] = (df.real / df.plan_pcp).where(df.plan_pcp > 0)
    df["und_persona"] = (df.real / df.presentes).where(df.presentes > 0)
    df["dia_semana"] = [["lun", "mar", "mié", "jue", "vie", "sáb", "dom"][d.weekday()] for d in df.fecha]
    return df


def periodos(cd: pd.DataFrame, hoy: dt.date) -> pd.DataFrame:
    lunes = hoy - dt.timedelta(days=hoy.weekday())
    con_real = sorted({f for f in cd[cd.real.notna() & (cd.etapa == "ENGASTE")].fecha if f < hoy})
    ayer = con_real[-1] if con_real else hoy - dt.timedelta(days=1)
    rangos = {"semana_pasada": (lunes - dt.timedelta(days=7), lunes - dt.timedelta(days=1)), "ayer": (ayer, ayer),
              "hoy": (hoy, hoy), "semana_actual": (lunes, hoy), "mes": (hoy.replace(day=1), hoy)}
    out = []
    for nombre, (a, b) in rangos.items():
        x = cd[(cd.fecha >= a) & (cd.fecha <= b)]
        for e in ETAPAS:
            y = x[x.etapa == e]
            real = y.real.sum(min_count=1)
            meta = y.meta.sum(min_count=1)
            plan = y.plan_pcp.sum(min_count=1)
            out.append({"periodo": nombre, "desde": a, "hasta": b, "etapa": e, "etiqueta": ETIQUETA[e], "real": real, "meta": meta,
                        "plan_pcp": plan, "cumplimiento_meta": (real / meta) if pd.notna(real) and meta else None,
                        "cumplimiento_plan": (real / plan) if pd.notna(real) and plan else None,
                        "dias_con_dato": int(y.real.notna().sum())})
    return pd.DataFrame(out)


def construir(t: dict, hoy: dt.date | None = None, captura: pd.DataFrame | None = None) -> dict[str, pd.DataFrame]:
    hoy = hoy or dt.date.today()
    meta = monitor.meta_diaria(t.get("cfg_monitor_meta"))
    if captura is None:
        captura = t.get("captura_planta")
    cd = ciclo_dia(t, meta, dt.date(2026, 10, 1), meta.fecha.max(), captura)
    return {"fact_ciclo_dia": cd, "agg_periodos": periodos(cd, hoy)}
