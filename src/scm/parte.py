"""Parte diario del agente de la Torre: ¿cuánto hicimos cada día?, ¿cuánto faltó?, ¿qué hacemos para cumplir?

Determinista: todas las cifras salen del Gold (Satélite para engaste, ERP/Hub para acondicionado y PT, asistencia del Hub).
El agente conversacional (scm.agente) y la Torre solo lo muestran o lo explican; no recalculan.

Meta unificada (monitor.META_DEFECTO): 9,064,608 suturas al 04/01/2027 = México 1.ª entrega 5,764,608 + regulares
nov 1,600,000 + dic 1,700,000, repartida en días L-V sin feriados (México 137,253/día; regulares 76,190/día en nov).

Tablas Gold:
  fact_parte_diario   día x (meta, engaste total / México / resto, día / noche, máquinas, engastadores, acondicionado, PT,
                      personas presentes, falta, acumulados desde el 02/11 y desde el lunes, requerido para cumplir)
  dim_parte_hoy       1 fila: mensaje del asistente ("Ayer hicimos … faltó …") y recomendaciones cuantificadas
"""
from __future__ import annotations

import datetime as dt
import json
import math
from pathlib import Path

import pandas as pd

from scm import capacidad, monitor

INICIO = dt.date(2026, 11, 2)       # arranque del plan México (lunes)
FIN_PT = dt.date(2027, 1, 4)        # último día de producto terminado (entrega 05/01)
CIERRE_PROD = dt.date(2026, 12, 31)  # todas las etapas cierran el 31/12: del 01 al 05/01 quedan 5 días para revisar y liberar
LEAD_ENGASTE = 8                    # días calendario entre engaste y PT (probado, acondicionado, esterilizado, encajado); igual que el Directorio
FOTO_PCP = Path(__file__).resolve().parents[2] / "config" / "directorio_pcp.json"
DIAS = ["lun", "mar", "mié", "jue", "vie", "sáb", "dom"]


def _n(v) -> str:
    return "—" if v is None or (isinstance(v, float) and math.isnan(v)) else f"{v:,.0f}"


def _pct(a, b) -> str:
    return f"{a / b * 100:.0f} %" if a is not None and b else "—"


def _num(v) -> float:
    try:
        f = float(v)
        return 0.0 if math.isnan(f) else f
    except (TypeError, ValueError):
        return 0.0


def falta_regular_nov(f: pd.DataFrame, meta_nov: float) -> tuple[float | None, str]:
    """Regulares de noviembre que faltan ENGASTAR: «falta engastar» del PCP (foto del backlog), ajustado de la meta del
    PCP a la meta de la Gerencia, menos lo regular engastado en días cerrados posteriores a la foto. Igual que el Directorio."""
    try:
        foto = json.loads(FOTO_PCP.read_text(encoding="utf-8"))
        m = foto["meta_pcp_nov"]
        fecha = dt.date.fromisoformat(foto["fecha"])
    except (OSError, ValueError, KeyError):
        return None, "sin foto del PCP"
    base = max(0.0, float(m["falta_engastar"]) - (float(m.get("meta") or meta_nov) - meta_nov))
    despues = f[(f.fecha >= fecha) & (f.estado == "CERRADO") & (pd.to_datetime(f.fecha).dt.month == 11)].engaste_resto.fillna(0).sum()
    return max(0.0, base - float(despues)), f"PCP {fecha:%d/%m}: falta engastar {float(m['falta_engastar']):,.0f}"


def dias_lv(desde: dt.date, hasta: dt.date, meta: pd.DataFrame) -> list[dt.date]:
    """Días laborables de la meta (L-V sin feriados) entre desde y hasta, inclusive."""
    lab = set(pd.to_datetime(meta[meta.laborable].fecha).dt.date)
    return [d.date() for d in pd.date_range(desde, hasta) if d.date() in lab]


def construir(g: dict, hoy: dt.date) -> dict[str, pd.DataFrame]:
    md = g.get("fact_monitor_dia")
    meta = md if md is not None and len(md) else monitor.meta_diaria()
    meta = meta.assign(fecha=pd.to_datetime(meta.fecha).dt.date)
    cd = g.get("fact_ciclo_dia", pd.DataFrame())
    tur = g.get("fact_engaste_turno_dia", pd.DataFrame())

    def real(etapa: str) -> dict:
        if not len(cd):
            return {}
        x = cd[cd.etapa == etapa]
        return dict(zip(pd.to_datetime(x.fecha).dt.date, pd.to_numeric(x.real, errors="coerce")))

    eng, acond, pt = real("ENGASTE"), real("ACONDICIONADO"), real("ENCAJADO")
    pres = {}
    if len(cd):
        p = cd.assign(fecha=pd.to_datetime(cd.fecha).dt.date).groupby("fecha").presentes.sum(min_count=1)
        pres = p.to_dict()
    t = tur.assign(fecha=pd.to_datetime(tur.fecha).dt.date) if len(tur) else pd.DataFrame(
        columns=["fecha", "turno", "segmento", "cantidad", "maquinas", "personas"])

    filas = []
    for d in pd.date_range(INICIO, hoy):
        d = d.date()
        m = meta[meta.fecha == d]
        lab = bool(m.laborable.iloc[0]) if len(m) else d.weekday() < 5
        td = t[t.fecha == d]
        dia, noche = td[td.turno == "DIA"], td[td.turno == "NOCHE"]
        e = eng.get(d)
        e = None if e is None or math.isnan(e) else float(e)
        filas.append({
            "fecha": d, "dia": DIAS[d.weekday()], "laborable": lab,
            "estado": "EN CURSO" if d >= hoy else "CERRADO",  # el día de Satélite cierra a las 06:59 del día siguiente
            "meta_dia": round(_num(m.meta_dia.sum())) if len(m) else 0,
            "meta_mexico": round(_num(m.meta_licitacion.sum())) if len(m) else 0,
            "meta_regulares": round(_num(m.meta_regulares.sum())) if len(m) else 0,
            "engaste": e,
            "engaste_mexico": float(td[td.segmento == "LICITACION_MX"].cantidad.sum()) if len(td) else None,
            "engaste_resto": float(td[td.segmento != "LICITACION_MX"].cantidad.sum()) if len(td) else None,
            "engaste_dia": float(dia.cantidad.sum()) if len(dia) else None,
            "engaste_noche": float(noche.cantidad.sum()) if len(noche) else None,
            "maquinas_dia": int(dia.maquinas.max()) if len(dia) else None,
            "maquinas_noche": int(noche.maquinas.max()) if len(noche) else None,
            "engastadores_dia": int(dia.personas.max()) if len(dia) else None,
            "engastadores_noche": int(noche.personas.max()) if len(noche) else None,
            "acondicionado": None if acond.get(d) is None or math.isnan(acond.get(d)) else float(acond[d]),
            "pt": None if pt.get(d) is None or math.isnan(pt.get(d)) else float(pt[d]),
            "presentes_planta": None if pres.get(d) is None or math.isnan(pres.get(d)) else float(pres[d]),
        })
    f = pd.DataFrame(filas)
    if f.empty:
        return {}
    f["semana"] = [d - dt.timedelta(days=d.weekday()) for d in f.fecha]
    f["falta_engaste"] = (f.meta_dia - f.engaste.fillna(0)).where(f.laborable | f.engaste.notna())
    f["falta_mexico"] = (f.meta_mexico - f.engaste_mexico.fillna(0)).where(f.laborable)
    f["cumplimiento_engaste"] = (f.engaste / f.meta_dia).where(f.meta_dia > 0)
    cerr = f.estado == "CERRADO"
    f["acum_meta"] = f.meta_dia.where(cerr, 0).cumsum()
    f["acum_engaste"] = f.engaste.fillna(0).where(cerr, 0).cumsum()
    f["acum_mexico"] = f.engaste_mexico.fillna(0).where(cerr, 0).cumsum()
    f["acum_pt"] = f.pt.fillna(0).where(cerr, 0).cumsum()
    f["brecha_acum_engaste"] = f.acum_meta - f.acum_engaste
    f["acum_semana_engaste"] = f.engaste.fillna(0).where(cerr, 0).groupby(f.semana).cumsum()
    f["acum_semana_meta"] = f.meta_dia.where(cerr, 0).groupby(f.semana).cumsum()

    # requerido desde hoy: todo el proceso (engaste ... PT) cierra el 31/12; quedan 5 días de revisión antes del 05/01
    resto_pt = dias_lv(hoy, CIERRE_PROD, meta)
    fin_eng = CIERRE_PROD
    resto_eng = dias_lv(hoy, fin_eng, meta)
    total = float(meta.meta_dia.sum()) or monitor.META_TOTAL
    mx_total = float(meta.meta_licitacion.sum())
    hecho_eng, hecho_mx, hecho_pt = (float(f[cerr][c].fillna(0).sum()) for c in ("engaste", "engaste_mexico", "pt"))
    # lo que falta engastar = México pendiente + regulares nov pendientes (PCP) + diciembre completo
    reg_nov = float(meta[pd.to_datetime(meta.fecha).dt.month == 11].meta_regulares.sum())
    reg_dic = float(meta[pd.to_datetime(meta.fecha).dt.month == 12].meta_regulares.sum())
    falta_rn, fuente_rn = falta_regular_nov(f, reg_nov)
    falta_eng = (max(0.0, mx_total - hecho_mx) + falta_rn + reg_dic) if falta_rn is not None else max(0.0, total - hecho_eng)
    req_eng = falta_eng / len(resto_eng) if resto_eng else None
    req_mx = (mx_total - hecho_mx) / len(resto_eng) if resto_eng else None
    req_pt = (total - hecho_pt) / len(resto_pt) if resto_pt else None
    f["requerido_engaste_desde_hoy"] = None
    f.loc[f.fecha == hoy, "requerido_engaste_desde_hoy"] = req_eng and round(req_eng)

    hoy_row = mensaje(f, hoy, g, {"total": total, "mx_total": mx_total, "hecho_eng": hecho_eng, "hecho_mx": hecho_mx,
                                  "hecho_pt": hecho_pt, "req_eng": req_eng, "req_mx": req_mx, "req_pt": req_pt,
                                  "dias_eng": len(resto_eng), "dias_pt": len(resto_pt), "fin_eng": fin_eng,
                                  "falta_eng": falta_eng, "falta_rn": falta_rn, "reg_dic": reg_dic, "fuente_rn": fuente_rn})
    return {"fact_parte_diario": f, "dim_parte_hoy": pd.DataFrame([hoy_row])}


def mensaje(f: pd.DataFrame, hoy: dt.date, g: dict, c: dict) -> dict:
    """El parte que lee la Gerencia: ayer, semana, acumulado y qué hacer. Solo cifras del Gold."""
    P = capacidad.PARAMETROS
    cerr = f[(f.estado == "CERRADO") & f.engaste.notna() & f.laborable]
    if cerr.empty:
        return {"fecha": hoy, "titulo": "Sin datos de engaste cerrados desde el 02/11", "mensaje": "", "recomendaciones": ""}
    a = cerr.iloc[-1]                                  # último día laborable cerrado ("ayer")
    sem = f[(f.semana == (hoy - dt.timedelta(days=hoy.weekday()))) & (f.estado == "CERRADO")]
    if sem.empty:                                      # lunes: la semana es la anterior
        sem = f[(f.semana == a.semana) & (f.estado == "CERRADO")]
    s_eng, s_meta = float(sem.engaste.fillna(0).sum()), float(sem.meta_dia.sum())
    ultimos = cerr.tail(5)
    ritmo = float(ultimos.engaste.mean())
    ritmo_dia = float(ultimos.engaste_dia.fillna(0).mean())
    ritmo_noche = float(ultimos.engaste_noche.fillna(0).mean())
    maq_d = float(ultimos.maquinas_dia.dropna().mean() or 0) if ultimos.maquinas_dia.notna().any() else 0
    maq_n = float(ultimos.maquinas_noche.dropna().mean() or 0) if ultimos.maquinas_noche.notna().any() else 0
    por_maq_d = ritmo_dia / maq_d if maq_d else None
    por_maq_n = ritmo_noche / maq_n if maq_n else None
    fecha_a = f"{a.dia} {a.fecha:%d/%m}"

    msg = (f"Ayer ({fecha_a}) engastamos {_n(a.engaste)} suturas de {_n(a.meta_dia)} que pedía la meta ({_pct(a.engaste, a.meta_dia)}): "
           f"faltaron {_n(max(0, a.meta_dia - a.engaste))}. "
           f"Turno día {_n(a.engaste_dia)} con {_n(a.maquinas_dia)} máquinas y {_n(a.engastadores_dia)} engastadores; "
           f"turno noche {_n(a.engaste_noche)} con {_n(a.maquinas_noche)} máquinas. "
           f"De México salieron {_n(a.engaste_mexico)} de {_n(a.meta_mexico)} ({_pct(a.engaste_mexico, a.meta_mexico)}). "
           f"Producto terminado: {_n(a.pt)}. "
           f"Esta semana llevamos {_n(s_eng)} de {_n(s_meta)} ({_pct(s_eng, s_meta)}). "
           f"Desde el 02/11: {_n(c['hecho_eng'])} engastadas de {_n(float(f[f.estado == 'CERRADO'].meta_dia.sum()))}; "
           f"brecha {_n(float(f[f.estado == 'CERRADO'].meta_dia.sum()) - c['hecho_eng'])}. "
           f"Faltan engastar {_n(c['falta_eng'])} (México {_n(c['mx_total'] - c['hecho_mx'])} + regulares de noviembre "
           f"{_n(c['falta_rn'])} + diciembre {_n(c['reg_dic'])}). "
           f"Para llegar a {_n(c['total'])} al {CIERRE_PROD:%d/%m} hay que engastar {_n(c['req_eng'])} por día hábil "
           f"durante {c['dias_eng']} días (hasta el {c['fin_eng']:%d/%m}); hoy el ritmo es {_n(ritmo)} por día.")

    rec = []
    gap = (c["req_eng"] or 0) - ritmo
    if gap > 0:
        rec.append(f"Subir el engaste en {_n(gap)} por día ({_pct(gap, ritmo)} más que el ritmo de los últimos {len(ultimos)} días).")
        if por_maq_n:
            libres = max(0, (P["maquinas_total"] - P["inoperativas"]) - maq_n)
            n = min(libres, math.ceil(gap / por_maq_n))
            rec.append(f"Noche: hoy trabajan ~{maq_n:.0f} máquinas y hay {libres:.0f} libres. Cada máquina adicional en la noche "
                       f"aporta ~{_n(por_maq_n)} por día: con {n:.0f} más se cubren {_n(n * por_maq_n)}.")
        if por_maq_d:
            rec.append(f"Día: cada puesto de engaste (máquina + engastador) rinde ~{_n(por_maq_d)} por día. "
                       f"Reparar las {P['inoperativas']} inoperativas aporta ~{_n(P['inoperativas'] * por_maq_d)} por día.")
        rec.append(f"Sábados: un sábado al 30 % de asistencia aporta ~{_n(0.3 * ritmo)}; "
                   f"quedan {len([d for d in pd.date_range(hoy, c['fin_eng']) if d.dayofweek == 5])} sábados antes del cierre de engaste.")
    mx_dia = float(ultimos.engaste_mexico.fillna(0).mean())
    if c["req_mx"] and mx_dia < c["req_mx"]:
        rec.append(f"México: el ritmo es {_n(mx_dia)} por día y se necesitan {_n(c['req_mx'])}. "
                   f"Asignar OF de México a más máquinas: hoy México es {_pct(mx_dia, ritmo)} del engaste.")
    pers = g.get("agg_personal_proceso")
    if pers is not None and len(pers) and pers.cobertura.notna().any():
        cu = pers[pers.cobertura.notna()].sort_values("cobertura").iloc[0]
        if _num(cu.faltan) > 0:
            rec.append(f"Cuello de botella aguas abajo: {str(cu.concepto).replace('Personas en ', '')} cubre "
                       f"{_num(cu.cobertura) * 100:.0f} % de la meta; faltan {int(_num(cu.faltan))} personas presentes por día.")
    if c["req_pt"]:
        rec.append(f"Producto terminado: faltan {_n(c['total'] - c['hecho_pt'])}; hay que encajar {_n(c['req_pt'])} por día hábil hasta el {CIERRE_PROD:%d/%m}.")
    hoy_f = f[f.fecha == hoy]
    if len(hoy_f) and _num(hoy_f.engaste.iloc[0]) > 0:
        rec.append(f"Hoy va {_n(hoy_f.engaste.iloc[0])} (dato en curso: el día de Satélite cierra a las 06:59 de mañana).")

    return {"fecha": hoy, "fecha_ayer": a.fecha, "titulo": f"Ayer {_pct(a.engaste, a.meta_dia)} de la meta · faltan {_n(c['req_eng'])} por día",
            "mensaje": msg, "recomendaciones": "\n".join(rec),
            "engaste_ayer": a.engaste, "meta_ayer": a.meta_dia, "falta_ayer": max(0.0, a.meta_dia - a.engaste),
            "engaste_semana": s_eng, "meta_semana": s_meta, "engaste_acumulado": c["hecho_eng"], "mexico_acumulado": c["hecho_mx"],
            "pt_acumulado": c["hecho_pt"], "meta_total": c["total"], "falta_engastar": round(c["falta_eng"]),
            "falta_regulares_nov": c["falta_rn"] and round(c["falta_rn"]), "fuente_regulares": c["fuente_rn"], "meta_mexico": c["mx_total"],
            "requerido_engaste_dia": c["req_eng"] and round(c["req_eng"]), "requerido_mexico_dia": c["req_mx"] and round(c["req_mx"]),
            "requerido_pt_dia": c["req_pt"] and round(c["req_pt"]), "ritmo_engaste_5d": round(ritmo),
            "dias_habiles_engaste": c["dias_eng"], "fin_engaste": c["fin_eng"],
            "por_maquina_dia": por_maq_d and round(por_maq_d), "por_maquina_noche": por_maq_n and round(por_maq_n)}
