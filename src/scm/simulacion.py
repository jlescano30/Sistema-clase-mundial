"""Simulación diaria de engaste del 02/11/2026 al 05/01/2027 (misma lógica que el cuadro Excel de Producción).

Engaste de un turno = operarios × estándar por máquina (turno de 8 h) × horas trabajadas / 8 × eficiencia.
  · Planta 1 (Napo 450): 23 máquinas, dado redondo, 2,500 por turno (313/h).
  · Planta 2 (Napo 476): 17 máquinas, 3,500 por turno (438/h).
  · Turno noche: 12 máquinas, 2,000 por turno (250/h).
  · 3 turnos (07–15, 15–23, 23–07): el turno tarde usa las 39 operativas a la mezcla de P1 y P2 (2,910 promedio).
  Capacidad del día con todo completo = 23×2,500 + 17×3,500 + 12×2,000 = 141,000.
  Horas: L-V 8, sábado 6, domingo 5 (como el cuadro). Feriados (08/12, 09/12, 25/12, 01/01) no se trabajan salvo que se elija.
  El operario no puede pasar de las máquinas operativas del turno (39 operativas, 5 inoperativas).

Probado: cada probador prueba con biotensil, digita y sube a Satélite. 18 probadores (7 P1, 7 P2, 4 noche).
  Capacidad de probado = probadores × und por probador por turno (por defecto 6,338: Excel de evolución de probadores).
  Si el engaste supera lo que se puede probar, el excedente queda en proceso: el probado limita.

El cuadro Excel supone 100 % de eficiencia. La eficiencia real sale de Satélite: real ÷ teórico de los días L-V cerrados.

Tablas Gold:  fact_simulacion_dia (escenario × día)  y  dim_simulacion_resumen (escenario: total, fecha en que se llega,
operarios y probadores necesarios).
"""
from __future__ import annotations

import datetime as dt

import pandas as pd

INICIO, FIN_PT = dt.date(2026, 11, 2), dt.date(2027, 1, 5)
FERIADOS = {dt.date(2026, 12, 8), dt.date(2026, 12, 9), dt.date(2026, 12, 25), dt.date(2027, 1, 1)}
OPERATIVAS, INOPERATIVAS = 39, 5
GRUPOS = {  # clave: (nombre, estándar por turno de 8 h, máquinas máximas del grupo)
    "p1": ("Planta 1 · Napo 450 (día)", 2500, 23),
    "p2": ("Planta 2 · Napo 476 (día)", 3500, 17),
    "tarde": ("Turno tarde 15–23 (3 turnos)", 2910, OPERATIVAS),
    "noche": ("Turno noche", 2000, OPERATIVAS),
}
HORAS = {"lv": 8, "sab": 6, "dom": 5}
PROBADORES = {"p1": 7, "p2": 7, "noche": 4}
UND_PROBADOR = 6338

# Cada escenario: tramos desde una fecha con operarios por tipo de día (lv / sab / dom) y grupo.
ESCENARIOS = {
    "actual": {
        "nombre": "Como hoy: día P1+P2 y noche 12",
        "tramos": [{"desde": "2026-11-02", "lv": {"p1": 23, "p2": 17, "noche": 12},
                    "sab": {"p1": 15, "p2": 10, "noche": 12}, "dom": {"p1": 0, "p2": 0, "noche": 0}}],
        "probadores": dict(PROBADORES),
    },
    "plan_excel": {
        "nombre": "Plan del cuadro de Producción",
        "tramos": [
            {"desde": "2026-11-02", "lv": {"p1": 21, "p2": 15, "noche": 20}, "sab": {"p1": 15, "p2": 10, "noche": 20},
             "dom": {"p1": 10, "p2": 5, "noche": 20}},
            {"desde": "2026-11-09", "lv": {"p1": 23, "p2": 17, "noche": 18}, "sab": {"p1": 15, "p2": 10, "noche": 20},
             "dom": {"p1": 10, "p2": 5, "noche": 20}},
            {"desde": "2026-11-16", "lv": {"p1": 27, "p2": 17, "noche": 22}, "sab": {"p1": 15, "p2": 10, "noche": 20},
             "dom": {"p1": 10, "p2": 5, "noche": 20}}],
        "probadores": dict(PROBADORES),
    },
    "tres_turnos": {
        "nombre": "3 turnos 07–15 · 15–23 · 23–07 con las 39 operativas",
        "tramos": [{"desde": "2026-11-02", "lv": {"p1": 23, "p2": 16, "tarde": 39, "noche": 39},
                    "sab": {"p1": 23, "p2": 16, "tarde": 20, "noche": 0}, "dom": {}}],
        "probadores": {"p1": 7, "p2": 7, "tarde": 14, "noche": 14},
    },
}


def tipo_dia(d: dt.date) -> str:
    return "feriado" if d in FERIADOS else "sab" if d.weekday() == 5 else "dom" if d.weekday() == 6 else "lv"


def _tramo(esc: dict, d: dt.date) -> dict:
    t = esc["tramos"][0]
    for x in esc["tramos"]:
        if dt.date.fromisoformat(x["desde"]) <= d:
            t = x
    return t


def teorico_dia(ops: dict, horas: float, ef: float = 1.0) -> float:
    """Engaste del día con esos operarios por grupo."""
    return sum(min(n, GRUPOS[g][2]) * GRUPOS[g][1] for g, n in ops.items() if g in GRUPOS) * horas / 8 * ef


def eficiencia_real(real: dict, desde: dt.date, hasta: dt.date) -> float | None:
    """Real de Satélite ÷ teórico del escenario «actual» en los días L-V cerrados con dato."""
    esc, num, den = ESCENARIOS["actual"], 0.0, 0.0
    for d in pd.date_range(desde, hasta - dt.timedelta(days=1)):
        d = d.date()
        teo = teorico_dia(_tramo(esc, d)["lv"], HORAS["lv"])
        if tipo_dia(d) == "lv" and real.get(d) and real[d] >= 0.3 * teo:  # días incompletos (sin digitar) no cuentan
            num += real[d]
            den += teo
    return round(num / den, 3) if den else None


def simular(clave: str, hoy: dt.date, real: dict | None = None, ef: float = 1.0, necesario: float | None = None,
            trabaja_feriados: bool = False, und_probador: float = UND_PROBADOR, esc: dict | None = None) -> pd.DataFrame:
    """Un escenario día por día. Hasta ayer usa el real de Satélite; desde hoy, lo simulado.
    necesario = engaste total que hay que tener al cierre (hecho desde el 02/11 + lo que falta)."""
    esc = esc or ESCENARIOS[clave]
    real = real or {}
    filas, acum = [], 0.0
    dias = [d.date() for d in pd.date_range(INICIO, FIN_PT)]
    lv = [d for d in dias if tipo_dia(d) == "lv"]
    for d in dias:
        td = tipo_dia(d)
        base = "lv" if td == "feriado" and trabaja_feriados else td
        ops = {} if td == "feriado" and not trabaja_feriados else dict(_tramo(esc, d).get(base, {}))
        horas = HORAS.get(base, 0)
        teo = teorico_dia(ops, horas)
        sim = teo * ef
        prob = sum(esc["probadores"].get(g, 0) for g, n in ops.items() if n) * und_probador * horas / 8
        sim_lim = min(sim, prob) if prob else sim
        r = real.get(d) if d < hoy else None
        usado = r if r is not None else (sim_lim if d >= hoy else 0.0)
        acum += usado or 0.0
        filas.append({"escenario": clave, "fecha": d, "tipo": td, "horas": horas,
                      **{f"op_{g}": ops.get(g, 0) for g in GRUPOS}, "operarios": sum(ops.values()),
                      "teorico": round(teo), "simulado": round(sim), "capacidad_probado": round(prob),
                      "limita_probado": bool(prob and sim > prob), "real": r, "usado": round(usado or 0),
                      "acumulado": round(acum), "es_real": r is not None})
    f = pd.DataFrame(filas)
    if necesario:
        f["necesario_acum"] = [round(necesario * (sum(1 for x in lv if x <= d) / len(lv))) for d in f.fecha]
        f["brecha_acum"] = f.necesario_acum - f.acumulado
    return f


def resumen(f: pd.DataFrame, necesario: float | None, hoy: dt.date) -> dict:
    llega = f[f.acumulado >= necesario].fecha.min() if necesario else None
    fut = f[(f.fecha >= hoy) & (f.tipo == "lv")]
    return {"escenario": f.escenario.iloc[0], "total_al_cierre": int(f.acumulado.iloc[-1]), "necesario": necesario and round(necesario),
            "cumple": bool(necesario and f.acumulado.iloc[-1] >= necesario),
            "fecha_llega": None if llega is None or pd.isna(llega) else llega,
            "promedio_lv_desde_hoy": round(fut.simulado.mean()) if len(fut) else None,
            "dias_limita_probado": int(fut.limita_probado.sum()) if len(fut) else 0,
            "operarios_lv_max": int(fut.operarios.max()) if len(fut) else 0}


def construir(g: dict, hoy: dt.date) -> dict[str, pd.DataFrame]:
    p = g.get("fact_parte_diario")
    h = g.get("dim_parte_hoy")
    real = {}
    if p is not None and len(p):
        real = {pd.to_datetime(r.fecha).date(): float(r.engaste) for r in p.itertuples() if pd.notna(r.engaste) and r.estado == "CERRADO"}
    hecho = sum(v for d, v in real.items() if d >= INICIO)
    falta = float(h.falta_engastar.iloc[0]) if h is not None and len(h) and "falta_engastar" in h else None
    necesario = hecho + falta if falta is not None else None
    ef = eficiencia_real(real, INICIO, hoy) or 1.0
    sims, res = [], []
    for k in ESCENARIOS:
        for e, etq in ((1.0, "teórico 100 %"), (ef, f"eficiencia real {ef:.0%}")):
            f = simular(k, hoy, real, ef=e, necesario=necesario).assign(eficiencia=e, variante=etq)
            sims.append(f)
            res.append({**resumen(f, necesario, hoy), "eficiencia": e, "variante": etq, "nombre": ESCENARIOS[k]["nombre"]})
    return {"fact_simulacion_dia": pd.concat(sims, ignore_index=True), "dim_simulacion_resumen": pd.DataFrame(res)}


def parametros_json() -> dict:
    return {"inicio": str(INICIO), "fin": str(FIN_PT), "feriados": sorted(str(d) for d in FERIADOS),
            "grupos": {k: {"nombre": v[0], "estandar": v[1], "max": v[2]} for k, v in GRUPOS.items()},
            "horas": HORAS, "probadores": PROBADORES, "und_probador": UND_PROBADOR,
            "operativas": OPERATIVAS, "inoperativas": INOPERATIVAS, "escenarios": ESCENARIOS}



def simular_parametros(hoy: dt.date, real: dict | None = None, necesario: float | None = None, calendario: str = "L-V",
                       turnos: int = 2, maquinas_p1: int = 23, maquinas_p2: int = 17, maquinas_noche: int = 12,
                       asistencia_pct: float | None = None, feriados_trabajados: bool | None = None, bono_pct: float = 0.0,
                       eficiencia: float | None = None, probadores: int | None = None) -> dict:
    """«¿Qué pasa si…?» por parámetros (MCP y asistente). Mismo motor que el tablero.
    Bono: +2.5 % de productividad por cada 10 % de bono (tope +8 %): supuesto a validar con RRHH."""
    a = (asistencia_pct if asistencia_pct is not None else 100) / 100
    a = a / 100 if a > 1.5 else a  # admite 0.9 o 90
    n = lambda x: int(round(x * a))
    lv = {"p1": n(maquinas_p1), "p2": n(maquinas_p2), "noche": n(maquinas_noche)}
    prob = dict(PROBADORES)
    if int(turnos) >= 3:
        dia = maquinas_p1 + maquinas_p2
        lv = {"p1": n(maquinas_p1), "p2": n(maquinas_p2), "tarde": n(dia), "noche": n(dia)}
        prob = {"p1": 7, "p2": 7, "tarde": 14, "noche": 14}
    if probadores:  # reparte el total en proporción
        tot = sum(prob.values())
        prob = {k: round(v * probadores / tot) for k, v in prob.items()}
    cal = str(calendario).upper()
    esc = {"nombre": f"{cal} · {turnos} turnos", "probadores": prob,
           "tramos": [{"desde": str(INICIO), "lv": lv, "sab": lv if cal in ("L-S", "L-D") else {}, "dom": lv if cal == "L-D" else {}}]}
    ef = eficiencia if eficiencia is not None else (eficiencia_real(real or {}, INICIO, hoy) or 1.0)
    ef = ef * (1 + min(0.08, 0.025 * (bono_pct or 0) / 10))
    # el tramo aplica desde hoy: hasta ayer manda el real de Satélite
    esc["tramos"][0]["desde"] = str(INICIO)
    f = simular("parametros", hoy, real, ef=ef, necesario=necesario, trabaja_feriados=bool(feriados_trabajados), esc=esc)
    r = resumen(f, necesario, hoy)
    fut = f[(f.fecha >= hoy) & (f.tipo == "lv")]
    return {**r, "escenario": esc["nombre"], "eficiencia_usada": round(ef, 3), "operarios_lv": lv, "probadores": prob,
            "engaste_dia_lv": round(fut.usado.mean()) if len(fut) else None,
            "falta_al_cierre": max(0, round((necesario or 0) - f.acumulado.iloc[-1])) if necesario else None,
            "supuestos": "operarios × estándar × horas/8 × eficiencia; tope = probadores × 6,338; L-V 8 h, sáb 6 h, dom 5 h"}
