"""Monitoreo diario (la 'matriz' para Gerencia y planta).

Tablas Gold que produce:
  agg_personal_proceso   proceso x (asignados hoy, presentes, productividad real, requeridos, faltan)
  fact_monitor_dia       día x (meta, eficiencia plan, personas, asistieron, producción real, cumplimiento, brecha)
  fact_pedidos           pedido x (cliente, canal, pedida, ingresada, pendiente, condición, fecha de entrega)

Productividad por proceso = producción real del ERP (hoja INGRESOS del PCP) por día laborable / personas asignadas
en la misma época. Todos los procesos procesan las mismas unidades (flujo en serie), así que
requeridos_p = meta_día / productividad_p. Es real (incluye ausentismo y pérdidas), no teórica.
"""
from __future__ import annotations

import datetime as dt
import math

import pandas as pd

from scm import mapping

# operación del ERP que mide la salida de cada proceso
SALIDA = {"ENGASTE": "ENGASTE", "ENROLLADO_ENSOBRADO": "ACONDICIONADO", "ETIQUETADO": "ACONDICIONADO",
          "SELLADO_SQG": "ACONDICIONADO", "ESTERILIZADO": "ACONDICIONADO", "SELLADO_SINT_ABS": "ACONDICIONADO",
          "ENCAJADO": "PT"}

# Meta unificada al 04/01/2027 (PT para entregar el 05/01): 9,692,912 = 01.Original (SharePoint) hoja General · Resumen:
# México 5,912,912 + nov nacional 575,000 + nov exportación 1,243,000 + dic nacional 599,000 + dic exportación 1,013,000
# + imprevistos y oportunidades 350,000 (scm.metas). Calendario L-V sin feriados (08/12, 09/12, 25/12, 01/01): 42 días.
# México e imprevistos se reparten por días laborables (21 nov / 20 dic / 1 ene); «regulares» = nacional + exportación
# del mes + su parte de imprevistos.
# Es la misma base del Directorio (scm.directorio / scm.parte). Editable en la hoja cfg_monitor_meta del Excel de inputs.
META_TOTAL = 9_692_912
META_DEFECTO = pd.DataFrame([
    ("2026-11", "2026-11-02", "2026-11-30", 2_956_456, 1_993_000, 0.65, "", "L-V"),
    ("2026-12", "2026-12-01", "2026-12-31", 2_815_672, 1_778_667, 0.68, "2026-12-08,2026-12-09,2026-12-25", "L-V"),
    ("2027-01", "2027-01-01", "2027-01-04", 140_784, 8_333, 0.68, "2027-01-01", "L-V"),
], columns=["mes", "desde", "hasta", "licitacion", "regulares", "eficiencia_plan", "no_laborables", "calendario"])


def _d(x) -> dt.date:
    return pd.to_datetime(x).date()


def productividad(real: pd.DataFrame, hc: pd.DataFrame, desde="2026-10-01", hasta="2026-10-31") -> pd.DataFrame:
    """Unidades por persona asignada y día laborable (L-S), por proceso."""
    r = real.copy()
    r["fecha"] = pd.to_datetime(r.fecha)
    r = r[(r.fecha >= desde) & (r.fecha <= hasta) & (r.fecha.dt.dayofweek < 6)]
    h = hc.copy()
    h["fecha"] = pd.to_datetime(h.fecha)
    ref = h[(h.fecha >= desde) & (h.fecha <= hasta)]
    ref = ref if len(ref) else h[h.fecha == h.fecha.min()]
    if ref.fecha.nunique() > 1:  # asistencia diaria (Hub): producción y personas sobre los mismos días
        r = r[r.fecha.isin(set(ref.fecha))]
    dias = r.fecha.dt.date.nunique() or 1
    salida = r.groupby("operacion").cantidad.sum() / dias
    # promedio diario de asignados (con el Hub hay asistencia de todos los días, no una sola foto)
    op = ref[ref.rol == "OPERADOR"].groupby(["fecha", "proceso_scm"]).asignados.sum().groupby("proceso_scm").mean().round()
    out = []
    for p in mapping.PROCESOS:
        und, pers = float(salida.get(SALIDA[p], 0)), float(op.get(p, 0))
        out.append((p, SALIDA[p], round(und), int(pers), round(und / pers) if pers else None, dias,
                    f"ERP {SALIDA[p]} {desde}..{hasta} / asignados promedio {ref.fecha.dt.date.nunique()} días"))
    return pd.DataFrame(out, columns=["proceso_scm", "operacion_erp", "salida_dia", "asignados_ref", "und_persona_dia", "dias", "fuente"])


def meta_diaria(cfg: pd.DataFrame | None = None) -> pd.DataFrame:
    cfg = META_DEFECTO if cfg is None or cfg.empty else cfg
    filas = []
    for _, m in cfg.iterrows():
        no_lab = {_d(x) for x in str(m.no_laborables or "").replace(";", ",").split(",") if x.strip() and x.strip() != "nan"}
        if str(m.get("calendario", "") or "").upper() == "L-V":  # sábados y domingos fuera de la meta
            no_lab |= {d.date() for d in pd.date_range(m.desde, m.hasta) if d.dayofweek >= 5}
        dias = [d.date() for d in pd.date_range(m.desde, m.hasta) if d.date() not in no_lab]
        n = len(dias) or 1
        for d in pd.date_range(m.desde, m.hasta):
            lab = d.date() not in no_lab
            filas.append((d.date(), str(m.mes), lab, m.licitacion / n if lab else 0.0, m.regulares / n if lab else 0.0, float(m.eficiencia_plan)))
    df = pd.DataFrame(filas, columns=["fecha", "mes", "laborable", "meta_licitacion", "meta_regulares", "eficiencia_plan"])
    df["meta_dia"] = df.meta_licitacion + df.meta_regulares
    return df


def personal_proceso(hc: pd.DataFrame, prod: pd.DataFrame, meta_dia: float) -> pd.DataFrame:
    h = hc.copy()
    h["fecha"] = pd.to_datetime(h.fecha).dt.date
    hoy = h.fecha.max()
    u = h[(h.fecha == hoy) & (h.rol == "OPERADOR")].groupby("proceso_scm")[["asignados", "presentes"]].sum(min_count=1)
    out = []
    for _, p in prod.iterrows():
        ok = pd.notna(p.und_persona_dia) and p.und_persona_dia > 0
        asg = int(u.asignados.get(p.proceso_scm, 0) or 0) if len(u) else 0
        pres = u.presentes.get(p.proceso_scm) if len(u) else None
        pres = None if pres is None or (isinstance(pres, float) and math.isnan(pres)) else int(pres)
        req = math.ceil(meta_dia / p.und_persona_dia) if ok else None
        out.append({"proceso_scm": p.proceso_scm, "concepto": mapping.ETIQUETAS[p.proceso_scm], "fecha_hoy": hoy,
                    "asignados_hoy": asg, "presentes_hoy": pres, "pct_asistencia": (pres / asg) if (pres is not None and asg) else None,
                    "und_persona_dia": p.und_persona_dia, "meta_dia": round(meta_dia),
                    "capacidad_hoy": round(asg * p.und_persona_dia) if ok else None,
                    "requeridos": req, "faltan": (req - asg) if req is not None else None,
                    "cobertura": (asg * p.und_persona_dia / meta_dia) if ok else None,
                    "nota": p.fuente if ok else "Sin personal asignado ni histórico: definir centro de costo"})
    return pd.DataFrame(out)


def monitor_dia(meta: pd.DataFrame, real: pd.DataFrame, hc: pd.DataFrame, req_total: int | None,
                prod_real: pd.DataFrame | None = None, captura: pd.DataFrame | None = None) -> pd.DataFrame:
    """Matriz diaria. Producción real = PT del ERP; si planta registró ENCAJADO en la app ese día, se usa lo registrado."""
    m = meta.copy()
    r = real.copy()
    r["fecha"] = pd.to_datetime(r.fecha).dt.date
    pt = r[r.operacion == "PT"].groupby("fecha").cantidad.sum()
    if captura is not None and len(captura):
        c = captura[captura.proceso == "ENCAJADO"].copy()
        c["fecha"] = pd.to_datetime(c.fecha).dt.date
        pt = c.groupby("fecha").unidades_buenas.sum().combine_first(pt)
    h = hc.copy()
    h["fecha"] = pd.to_datetime(h.fecha).dt.date
    op = h[h.rol == "OPERADOR"].groupby("fecha")[["asignados", "presentes"]].sum(min_count=1)
    efic = {}
    if prod_real is not None and len(prod_real) and "CantidadEsperada" in prod_real:
        p = prod_real.copy()
        p["fecha"] = pd.to_datetime(p.Fecha).dt.date
        g = p.groupby("fecha")[["Cantidad", "CantidadEsperada"]].sum()
        efic = (g.Cantidad / g.CantidadEsperada).to_dict()
    m["personas_requeridas"] = req_total
    m["personas"] = m.fecha.map(op.asignados.to_dict()) if len(op) else None
    m["asistieron"] = m.fecha.map(op.presentes.to_dict()) if len(op) else None
    m["produccion_real"] = m.fecha.map(pt.to_dict())
    m["eficiencia_real"] = m.fecha.map(efic)
    m["cumplimiento"] = (m.produccion_real / m.meta_dia).where(m.meta_dia > 0)
    m["brecha"] = (m.meta_dia - m.produccion_real).where(m.produccion_real.notna())
    m["brecha_acumulada"] = m.brecha.fillna(0).cumsum().where(m.produccion_real.notna())
    m["meta_acumulada"] = m.meta_dia.cumsum()
    return m


def pedidos(lotes: pd.DataFrame) -> pd.DataFrame:
    if lotes is None or lotes.empty:
        return pd.DataFrame()
    lt = lotes.copy()
    lt["pedido"] = lt.pedido.astype(str).str.strip()
    g = lt.groupby(["pedido", "cliente", "canal"], dropna=False).agg(
        ordenes=("orden_fabricacion", "nunique"), cant_pedida=("cant_pedida", "sum"), cant_ingresada=("cant_ingresada", "sum"),
        cant_pendiente=("cant_pendiente", "sum"), fecha_entrega=("fecha_entrega", "max"),
        condicion=("condicion", lambda s: ", ".join(sorted({str(x) for x in s if pd.notna(x)}))),
        licitacion_mexico=("licitacion_mexico", "max")).reset_index()
    g["pct_avance"] = (g.cant_ingresada.fillna(0) / g.cant_pedida).where(g.cant_pedida > 0)
    return g.sort_values(["licitacion_mexico", "cant_pendiente"], ascending=[False, False])


# de dónde sale el producido de cada proceso cuando el supervisor no lo registró en el Control diario
PRODUCIDO_SISTEMA = {"ENGASTE": ("ENGASTE", "Hub Engaste"), "ENROLLADO_ENSOBRADO": ("ACONDICIONADO", "PCP INGRESOS acondicionado"),
                     "ENCAJADO": ("PT", "PT ingresado (PCP / Hub Pedidos)")}


def control_proceso_dia(meta: pd.DataFrame, hc: pd.DataFrame, real: pd.DataFrame, captura: pd.DataFrame | None,
                        desde="2026-11-02") -> pd.DataFrame:
    """Matriz día x proceso: programados, asistieron, faltaron, meta, producido, eficiencia y brecha.
    Manda lo que registró el supervisor (Control diario); si no hay, el sistema (Hub/PCP); si tampoco, queda vacío."""
    d0 = _d(desde)
    h = hc.copy()
    h["fecha"] = pd.to_datetime(h.fecha).dt.date
    h = h[(h.rol == "OPERADOR") & (h.fecha >= d0)].groupby(["fecha", "proceso_scm"])[["asignados", "presentes"]].sum(min_count=1)
    r = real.copy()
    r["fecha"] = pd.to_datetime(r.fecha).dt.date
    r = r[r.fecha >= d0].groupby(["fecha", "operacion"]).cantidad.sum()
    c = pd.DataFrame()
    if captura is not None and len(captura):
        c = captura.copy()
        c["fecha"] = pd.to_datetime(c.fecha).dt.date
        c = c.groupby(["fecha", "proceso"])[[k for k in ("programados", "personas", "unidades_buenas", "unidades_merma", "minutos_paro") if k in c]].sum(min_count=1)
    metas = meta.set_index("fecha").meta_dia.to_dict()
    fechas = sorted({f for f, _ in h.index} | {f for f, _ in r.index} | ({f for f, _ in c.index} if len(c) else set()))
    def val(df, k, col):
        return df[col].get(k) if len(df) and col in df and k in df.index else None

    def nn(v):
        return None if v is None or (isinstance(v, float) and math.isnan(v)) else v

    out = []
    for f in fechas:
        for p in mapping.PROCESOS:
            prog, asis = nn(val(c, (f, p), "programados")), nn(val(c, (f, p), "personas"))
            fp = "Control diario" if prog is not None or asis is not None else "Hub AsistenciaOperaciones"
            prog = prog if prog is not None else nn(val(h, (f, p), "asignados"))
            asis = asis if asis is not None else nn(val(h, (f, p), "presentes"))
            prod, fprod = nn(val(c, (f, p), "unidades_buenas")), "Control diario"
            if prod is None and p in PRODUCIDO_SISTEMA:
                op, fprod = PRODUCIDO_SISTEMA[p]
                prod = nn(r.get((f, op)))
            if prod is None:
                fprod = "sin registro"
            m = metas.get(f) or None
            out.append({"fecha": f, "proceso_scm": p, "concepto": mapping.ETIQUETAS[p].replace("Personas en ", ""),
                        "programados": prog, "asistieron": asis,
                        "faltaron": (prog - asis) if prog is not None and asis is not None else None,
                        "pct_asistencia": (asis / prog) if prog and asis is not None else None,
                        "meta": round(m) if m else None, "producido": prod,
                        "eficiencia": (prod / m) if prod is not None and m else None,
                        "brecha": (m - prod) if prod is not None and m else None,
                        "und_persona": (prod / asis) if prod is not None and asis else None,
                        "merma": nn(val(c, (f, p), "unidades_merma")), "minutos_paro": nn(val(c, (f, p), "minutos_paro")),
                        "fuente_personas": fp, "fuente_produccion": fprod})
    return pd.DataFrame(out)


def construir(t: dict, captura: pd.DataFrame | None = None) -> dict[str, pd.DataFrame]:
    hc = t.get("headcount_dia", pd.DataFrame())
    real = t.get("real_operacion_dia", pd.DataFrame())
    if hc.empty or real.empty:
        return {}
    if captura is None:
        captura = t.get("captura_planta")
    meta = meta_diaria(t.get("cfg_monitor_meta"))
    prod = productividad(real, hc)
    meta_hoy = float(meta[meta.laborable].meta_dia.iloc[0])
    pers = personal_proceso(hc, prod, meta_hoy)
    req_total = int(pers.requeridos.dropna().sum())
    return {"agg_personal_proceso": pers, "dim_productividad_proceso": prod,
            "fact_monitor_dia": monitor_dia(meta, real, hc, req_total, t.get("produccion_real"), captura),
            "fact_control_proceso_dia": control_proceso_dia(meta, hc, real, captura),
            "fact_pedidos": pedidos(t.get("lotes_pcp")),
            **({"dim_fuentes_datos": t["fuentes_datos"]} if "fuentes_datos" in t else {})}
