"""Torre de Control diaria (HTML con logo de Unilene): ¿cumplimos o no?, ciclo de vida, personas por etapa,
recomendaciones del asesor y asistente IA.

Servido:        GET /torre (datos en vivo de /api/torre; el chat usa /api/asistente con Claude)
Autocontenido:  python -m scm.reporte_torre [--copia "<ruta .html>"]  ->  data/gold/torre_control.html
                (datos y logo embebidos; el chat responde con las respuestas deterministas del asesor)
"""
from __future__ import annotations

import argparse
import base64
import json
from pathlib import Path

import pandas as pd

from scm import asesor, capacidad
from scm.store import GoldStore, registros

ROOT = Path(__file__).resolve().parents[2]
LOGO_URL = "/static/assets/logo_largo.png"


def _fechas(df: pd.DataFrame, col: str = "fecha") -> pd.DataFrame:
    df = df.copy()
    df[col] = pd.to_datetime(df[col], errors="coerce").dt.date
    return df


def historia(t: dict[str, pd.DataFrame], hoy, desde=None) -> list[dict]:
    """Un registro por día (desde octubre hasta hoy): real por etapa, meta, personal total y faltas, eficiencia y máquinas."""
    vacio = pd.DataFrame()
    cd, md = t.get("fact_ciclo_dia", vacio), t.get("fact_monitor_dia", vacio)
    if cd.empty or hoy is None:
        return []
    cd = _fechas(cd)
    desde = desde or hoy.replace(day=1, month=hoy.month - 1 if hoy.month > 1 else 12, year=hoy.year if hoy.month > 1 else hoy.year - 1)
    cd = cd[(cd.fecha >= desde) & (cd.fecha <= hoy)]
    real = cd.pivot_table(index="fecha", columns="etapa", values="real", aggfunc="sum")
    eng = cd[cd.etapa == "ENGASTE"].set_index("fecha")
    plan, fuente = eng.plan_pcp, eng.fuente_real
    out = pd.DataFrame(index=sorted(cd.fecha.unique()))
    for etapa, col in (("ENGASTE", "engaste"), ("ACONDICIONADO", "acondicionado"), ("ENCAJADO", "pt")):
        out[col] = real.get(etapa)
    out["plan_engaste"] = plan
    out["fuente_engaste"] = fuente
    out["meta"] = eng.meta
    if len(md):
        m = _fechas(md).set_index("fecha")
        out["meta"] = m.meta_dia.combine_first(out.meta)
        out["laborable"] = m.laborable
    hc = t.get("fact_headcount_proceso_turno", vacio)
    if len(hc):
        h = _fechas(hc).groupby("fecha")[["asignados", "presentes"]].sum()
        out["personal_asignado"] = h.asignados
        out["personal_presente"] = h.presentes.where(h.presentes > 0)  # 0 = foto antes de las marcaciones
        out["faltaron"] = out.personal_asignado - out.personal_presente
    # engastadores: mismo conteo que la tabla de ayer (ciclo de vida, rol operario de engaste)
    out["engaste_asignados"] = eng.asignados
    out["engaste_presentes"] = eng.presentes.where(eng.presentes > 0)
    rd = t.get("fact_real_dia", vacio)
    if len(rd):
        r = _fechas(rd).set_index("fecha")
        for c in ("eficiencia", "maquinas", "maquinas_t1", "maquinas_t2", "engastadores"):
            if c in r:
                out[f"{c}_engaste" if c == "eficiencia" else c] = r[c]
        out["engaste_hub"] = r.unidades
    rv = t.get("dim_reales_validados", vacio)
    if len(rv) and "eficiencia" in rv:
        v = _fechas(rv)
        v = v[(v.operacion == "ENGASTE") & v.eficiencia.notna()].set_index("fecha").eficiencia
        out["eficiencia_engaste"] = v.combine_first(out.get("eficiencia_engaste", pd.Series(dtype=float)))
    if len(rv):  # engastadores con producción según el real validado (1 engastador = 1 máquina en uso)
        v = _fechas(rv)
        v = v[v.operacion == "ENGASTADORES"].set_index("fecha").cantidad
        if len(v):
            out["engastadores"] = v.combine_first(out.get("engastadores", pd.Series(dtype=float)))
            out["maquinas"] = v.combine_first(out.get("maquinas", pd.Series(dtype=float)))
    out["dia_semana"] = [["lun", "mar", "mié", "jue", "vie", "sáb", "dom"][d.weekday()] for d in out.index]
    out = out.reset_index().rename(columns={"index": "fecha"})
    return registros(out)


def eficiencia_personas(t: dict[str, pd.DataFrame], hoy, dias: int = 14) -> list[dict]:
    """Engastadores de los últimos N días: unidades, eficiencia (cantidad / esperada) y und por día trabajado."""
    p = t.get("fact_real_persona_dia", pd.DataFrame())
    if p.empty or hoy is None:
        return []
    p = _fechas(p)
    p = p[(p.fecha >= hoy - pd.Timedelta(days=dias)) & (p.actividad.astype(str).str.upper() == "ENGASTE")]
    g = p.groupby("persona").agg(dias=("fecha", "nunique"), unidades=("unidades", "sum"), esperada=("esperada", "sum")).reset_index()
    g = g[g.esperada > 0]
    g["eficiencia"] = g.unidades / g.esperada
    g["und_dia"] = g.unidades / g.dias
    return registros(g.sort_values("eficiencia")[["persona", "dias", "unidades", "und_dia", "eficiencia"]])


def regulares_clientes(ped: pd.DataFrame, n: int = 15) -> list[dict]:
    """Pedidos regulares (no licitación) agrupados por cliente: pendiente y entrega más próxima."""
    if ped.empty or "licitacion_mexico" not in ped:
        return []
    r = ped[~ped.licitacion_mexico.astype(bool)]
    g = r.groupby("cliente").agg(pedidos=("pedido", "nunique"), pedida=("cant_pedida", "sum"), pendiente=("cant_pendiente", "sum"),
                                 entrega=("fecha_entrega", "min")).reset_index()
    return registros(g.sort_values("pendiente", ascending=False).head(n))


def _semana(t: dict, hoy) -> dict:
    from scm import semana
    try:
        return semana.resumen_json(t.get("fact_semana_dia"), t.get("dim_fuente_engaste_dia"), hoy) if hoy else {}
    except Exception as ex:  # la pestaña Semana no debe romper el reporte
        return {"error": str(ex)}


def datos_torre(t: dict[str, pd.DataFrame], generado: str = "") -> dict:
    vacio = pd.DataFrame()
    est = t.get("dim_estado_general", vacio)
    ped = t.get("fact_pedidos", vacio)
    mx = ped[ped.licitacion_mexico.astype(bool)] if len(ped) and "licitacion_mexico" in ped else vacio
    esc = t.get("agg_escenarios", vacio)
    cols = [c for c in ("escenario_id", "nombre", "nuevos_a_contratar", "cumplimiento_hito1", "cumple", "fecha_fin_8_8M", "recomendado")
            if c in esc]
    ciclo = t.get("fact_ciclo_dia", vacio)
    md = t.get("fact_monitor_dia", vacio)
    pers = t.get("agg_personal_proceso", vacio)
    ctrl = t.get("fact_control_proceso_dia", vacio)
    sim = {"procesos": registros(pers[["proceso_scm", "concepto", "asignados_hoy", "und_persona_dia"]]) if len(pers) else [],
           "dias": registros(md[["fecha", "laborable", "meta_dia", "meta_licitacion", "meta_regulares"]]) if len(md) else [],
           "horas_turno": asesor.HORAS_TURNO, "maquinas_engaste": asesor.MAQUINAS_ENGASTE, "fin_hito": str(asesor.FIN_HITO),
           "share_t1": float(est.share_t1_cuello.iloc[0]) if len(est) and "share_t1_cuello" in est and pd.notna(est.share_t1_cuello.iloc[0]) else 0.7,
           "falta_producir": float(est.falta_producir.iloc[0]) if len(est) and "falta_producir" in est else None,
           "turnos": {str(k): v for k, v in asesor.TURNOS.items()}}
    hoy = pd.to_datetime(est.fecha.iloc[0]).date() if len(est) else None
    return {
        "generado": generado,
        "estado": registros(est)[0] if len(est) else None,
        "recomendaciones": registros(t.get("fact_recomendaciones", vacio)),
        "planes": registros(t.get("fact_planes_operativos", vacio)),
        "escenarios": registros(esc[cols]) if len(esc) else [],
        "periodos": registros(t.get("agg_periodos", vacio)),
        "ciclo": registros(ciclo.drop(columns=["etiqueta"], errors="ignore")),
        "personal": registros(t.get("agg_personal_proceso", vacio)),
        "faq": registros(t.get("faq_asistente", vacio)),
        "ayer": registros(t.get("fact_ayer_etapa", vacio)),
        "plan_mensual": registros(t.get("agg_plan_mensual", vacio)),
        "pedidos_resumen": (registros(t.get("dim_pedidos_resumen", vacio)) or [None])[0],
        "control": registros(ctrl),
        "simulador": sim,
        "fuentes": registros(t.get("dim_fuentes_datos", vacio)),
        "pedidos_mx": registros(mx.sort_values("cant_pendiente", ascending=False).head(25)) if len(mx) else [],
        "historia": historia(t, hoy),
        "regulares_clientes": regulares_clientes(ped),
        "eficiencia_personas": eficiencia_personas(t, hoy),
        "licitacion_mix": registros(t.get("dim_licitacion_mix", vacio)),
        "reales_validados": registros(t.get("dim_reales_validados", vacio)),
        "archivos": registros(t.get("dim_archivos_entrada", vacio)),
        "semana": _semana(t, hoy),
        "capacidad": capacidad.resumen_json(t, hoy),
        "parte": {"hoy": (registros(t.get("dim_parte_hoy", vacio)) or [None])[0],
                  "dias": registros(t.get("fact_parte_diario", vacio))},
        "pedidos_mx_total": {"pedidos": int(len(mx)), "pedida": float(mx.cant_pedida.sum()) if len(mx) else 0,
                             "pendiente": float(mx.cant_pendiente.sum()) if len(mx) else 0},
    }


def vivo_presets(t: dict, datos: dict) -> dict:
    """Pestaña En vivo dentro del HTML autocontenido: cada periodo precalculado (sin API ni SQL)."""
    from scm import vivo
    est = datos.get("estado") or {}
    hoy = pd.to_datetime(est.get("fecha")).date() if est.get("fecha") else None
    if hoy is None:
        return {}
    hist = historia(t, hoy, desde=hoy.replace(day=1) - pd.Timedelta(days=62))
    out = {}
    for p in ("hoy", "ayer", "hace7", "semana", "semana_pasada", "mes", "mes_anterior"):
        try:
            out[p] = vivo.resumen(t, hist, p, hoy=hoy, solo_gold=True)
        except Exception as ex:  # un periodo sin datos no debe romper el reporte
            out[p] = {"error": str(ex)}
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--copia")
    a = ap.parse_args()
    g = GoldStore()
    datos = datos_torre(g.tablas(), g.generado())
    datos["vivo_presets"] = vivo_presets(g.tablas(), datos)
    html = (ROOT / "dashboard" / "torre.html").read_text(encoding="utf-8")
    logo = base64.b64encode((ROOT / "dashboard" / "assets" / "logo_largo.png").read_bytes()).decode()
    html = html.replace(LOGO_URL, f"data:image/png;base64,{logo}")
    html = html.replace("/*__DATA__*/null", json.dumps(datos, ensure_ascii=False, allow_nan=False, default=str))
    out = ROOT / "data" / "gold" / "torre_control.html"
    out.write_text(html, encoding="utf-8")
    if a.copia:
        Path(a.copia).write_text(html, encoding="utf-8")
    print("OK", out, "| copia:", a.copia or "-")


if __name__ == "__main__":
    main()
