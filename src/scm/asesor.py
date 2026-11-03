"""Asesor de la Torre de Control: ¿cumplimos o no? y ¿qué hacemos para cumplir?

Determinista: todas las cifras salen de las tablas Gold. El agente conversacional (scm.agente) solo las explica.

Tablas Gold:
  dim_estado_general    1 fila: semáforo, titular para Gerencia, ritmo real vs requerido, días restantes
  fact_recomendaciones  acciones priorizadas y cuantificadas (und/día que aporta cada palanca)
  fact_planes_operativos calendario (L-V / L-S / L-D) x horas extra x contratación -> ¿llega a la meta?
  faq_asistente         respuestas a las preguntas típicas (sirven sin IA y en el HTML sin servidor)
"""
from __future__ import annotations

import datetime as dt
import math

import pandas as pd

from scm import mapping

HORAS_TURNO = 9.0          # T1 07-17 con 1 h de almuerzo
HORAS_EXTRA = 3.0          # 17-20
HORAS_ENGASTADOR = 9.1     # base que usa LC_Engaste para horas disponibles
MAQUINAS_ENGASTE = 45      # instaladas; PCP programa con 25 (CONFIRMAR operativas)
DIAS = {"L-V": 5, "L-S": 6, "L-D": 7}
FIN_HITO = dt.date(2027, 1, 5)


def _f(v):
    return None if v is None or (isinstance(v, float) and math.isnan(v)) else v


def _n(v) -> str:
    v = _f(v)
    return "—" if v is None else f"{v:,.0f}"


def _pct(v) -> str:
    v = _f(v)
    return "—" if v is None else f"{v * 100:.0f}%"


def _d(x):
    return pd.to_datetime(x).date()


def ritmo(cd: pd.DataFrame, etapa: str, hoy: dt.date, dias=10) -> tuple[float | None, int]:
    """Promedio de los últimos días trabajados (L-S) con dato, antes de hoy."""
    x = cd[(cd.etapa == etapa) & cd.real.notna() & (cd.fecha < hoy) & (pd.to_datetime(cd.fecha).dt.dayofweek < 6)]
    x = x.sort_values("fecha").tail(dias)
    return (float(x.real.mean()) if len(x) else None), len(x)


def planes_operativos(pers: pd.DataFrame, requerido_dia: float, factor_he: float) -> pd.DataFrame:
    """Producción semanal de la planta (cuello de botella) en cada combinación de calendario, HE y contratación."""
    p = pers[pers.und_persona_dia.notna() & (pers.und_persona_dia > 0)].copy()
    filas = []
    for contratar in (False, True):
        asg = p[["asignados_hoy", "requeridos"]].max(axis=1) if contratar else p.asignados_hoy
        cap = asg * p.und_persona_dia
        for cal, n in DIAS.items():
            for he in (False, True):
                dia = float(cap.min()) * (factor_he if he else 1.0)
                cuello = p.loc[cap.idxmin(), "proceso_scm"]
                semana, req_sem = dia * n, requerido_dia * 7
                filas.append({"plan": f"{cal}{' + HE' if he else ''}{' + contratar faltantes' if contratar else ''}",
                              "calendario": cal, "horas_extra": he, "contratar": contratar,
                              "personas_a_contratar": int((asg - p.asignados_hoy).clip(lower=0).sum()),
                              "produccion_dia": round(dia), "produccion_semana": round(semana), "requerido_semana": round(req_sem),
                              "cobertura": semana / req_sem if req_sem else None, "cumple": semana >= req_sem, "cuello_botella": cuello})
    df = pd.DataFrame(filas)
    df["orden_costo"] = df.contratar * 100 + df.calendario.map({"L-V": 0, "L-S": 1, "L-D": 3}) + df.horas_extra * 2
    return df.sort_values("orden_costo").drop(columns="orden_costo").reset_index(drop=True)


def evaluar(g: dict, hoy: dt.date | None = None) -> dict[str, pd.DataFrame]:
    hoy = hoy or dt.date.today()
    cd = g["fact_ciclo_dia"].copy()
    cd["fecha"] = pd.to_datetime(cd.fecha).dt.date
    pers = g["agg_personal_proceso"].copy()
    md = g["fact_monitor_dia"].copy()
    md["fecha"] = pd.to_datetime(md.fecha).dt.date
    per = g.get("agg_periodos", pd.DataFrame())
    esc = g.get("agg_escenarios", pd.DataFrame())
    of = g.get("plan_pcp_of", pd.DataFrame())
    hc = g.get("fact_headcount_proceso_turno", pd.DataFrame())

    # --- ¿cumplimos? ------------------------------------------------------------------
    inicio = md.fecha.min()
    meta_total = float(md.meta_dia.sum())
    pt = cd[(cd.etapa == "ENCAJADO") & (cd.fecha >= inicio) & (cd.fecha < hoy)]
    real_acum = float(pt.real.sum())
    meta_acum = float(md[md.fecha < hoy].meta_dia.sum())
    rest = md[(md.fecha >= hoy) & md.laborable]
    dias_rest = len(rest)
    requerido = (meta_total - real_acum) / dias_rest if dias_rest else 0.0
    meta_hoy = float(md[md.fecha == hoy].meta_dia.sum()) or (float(rest.meta_dia.iloc[0]) if len(rest) else 0.0)
    ritmo_pt, n_pt = ritmo(cd, "ENCAJADO", hoy)
    ritmo_eng, n_eng = ritmo(cd, "ENGASTE", hoy)
    ok = pers.capacidad_hoy.notna()
    cap_planta = float(pers[ok].capacidad_hoy.min()) if ok.any() else None
    cuello = pers[ok].sort_values("cobertura").iloc[0] if ok.any() else None
    # ritmo real por día laborable L-S -> por día calendario del plan L-D
    ritmo_cal = ritmo_pt * 6 / 7 if ritmo_pt else None
    base = ritmo_cal if ritmo_cal else (cap_planta * 6 / 7 if cap_planta else None)
    ratio = (base / requerido) if base and requerido else None
    semaforo = "SIN_DATO" if ratio is None else "VERDE" if ratio >= 1 else "AMARILLO" if ratio >= 0.85 else "ROJO"
    gap_dia = max(0.0, requerido - (base or 0)) if base else None

    # turno: participación de T1 en el cuello de botella (HE solo aplica a T1)
    share_t1 = 0.7
    if len(hc) and cuello is not None:
        h = hc.copy()
        h["fecha"] = pd.to_datetime(h.fecha).dt.date
        h = h[(h.fecha == h.fecha.max()) & (h.proceso_scm == cuello.proceso_scm) & (h.rol == "OPERADOR")]
        if h.asignados.sum():
            share_t1 = float(h[h.turno == "T1"].asignados.sum() / h.asignados.sum())
    factor_he = 1 + share_t1 * HORAS_EXTRA / HORAS_TURNO
    planes = planes_operativos(pers, requerido, factor_he) if ok.any() else pd.DataFrame()

    # --- recomendaciones -----------------------------------------------------------------
    rec = []

    def add(nivel, tema, titulo, detalle, accion, impacto=None):
        rec.append({"orden": len(rec) + 1, "nivel": nivel, "tema": tema, "titulo": titulo, "detalle": detalle, "accion": accion,
                    "impacto_und_dia": round(impacto) if impacto else None})

    plan_ok = planes[planes.cumple].head(1) if len(planes) else pd.DataFrame()
    if semaforo == "VERDE":
        add("OK", "ritmo", "Vamos a cumplir al ritmo actual",
            f"Ritmo real de PT {_n(ritmo_pt)} und por día trabajado (≈{_n(ritmo_cal)} por día calendario) vs {_n(requerido)} requeridos.",
            "Mantener dotación y calendario; vigilar asistencia del cuello de botella.")
    elif semaforo in ("AMARILLO", "ROJO"):
        add("ALTA" if semaforo == "ROJO" else "MEDIA", "ritmo", f"Al ritmo actual NO llegamos: faltan ~{_n(gap_dia)} und de PT por día",
            f"Necesitamos {_n(requerido)} und/día calendario hasta el {FIN_HITO:%d/%m}; el ritmo real es ≈{_n(base)} ({_pct(ratio)}). "
            f"Acumulado desde el {inicio:%d/%m}: real {_n(real_acum)} vs meta {_n(meta_acum)}.",
            "Aplicar el plan operativo recomendado abajo desde esta semana.", gap_dia)
    if len(plan_ok):
        pr = plan_ok.iloc[0]
        add("ALTA" if semaforo != "VERDE" else "INFO", "plan", f"Plan operativo mínimo que cumple: {pr.plan}",
            f"Producción ≈{_n(pr.produccion_semana)} und/semana vs {_n(pr.requerido_semana)} requeridas ({_pct(pr.cobertura)}). "
            f"Cuello de botella: {mapping.ETIQUETAS.get(pr.cuello_botella, pr.cuello_botella).replace('Personas en ', '')}."
            + (f" Implica contratar {pr.personas_a_contratar} personas." if pr.contratar else ""),
            "Comunicar el calendario a RRHH y supervisores; programar turnos y horas extra en SatelliteCore.")
    elif len(planes):
        mejor = planes.sort_values("cobertura").iloc[-1]
        add("ALTA", "plan", "Ninguna combinación de calendario y horas extra llega sin contratar más",
            f"El mejor plan ({mejor.plan}) cubre {_pct(mejor.cobertura)} de lo requerido.",
            "Contratar y capacitar ya (curva de aprendizaje de 3-4 semanas en engaste).")
    if cuello is not None and _f(cuello.faltan) and cuello.faltan > 0:
        add("ALTA", "personal", f"Cuello de botella hoy: {cuello.concepto.replace('Personas en ', '')}",
            f"{int(cuello.asignados_hoy)} asignados, se necesitan {int(cuello.requeridos)} para la meta ({_pct(cuello.cobertura)} de cobertura).",
            f"Reasignar o contratar {int(cuello.faltan)} personas en este proceso antes que en los demás.",
            cuello.faltan * cuello.und_persona_dia)
    he = (factor_he - 1) * (cap_planta or 0)
    if cap_planta and semaforo != "VERDE":
        add("MEDIA", "horas_extra", "Horas extra 17:00-20:00 en el cuello de botella",
            f"3 h extra al {_pct(share_t1)} del personal (T1) suben la capacidad ≈{_pct(factor_he - 1)}.",
            "Autorizar HE de lunes a sábado en el proceso cuello de botella.", he)
        add("MEDIA", "calendario", "Trabajar domingos y feriados",
            f"Pasar de L-S a L-D suma 1 día por semana (≈{_n(cap_planta)} und).",
            "Programar domingos con descanso rotativo (1 día libre por persona a la semana).", cap_planta / 7)
    req_eng = pers.set_index("proceso_scm").requeridos.get("ENGASTE")
    if _f(req_eng):
        turnos = 2
        if req_eng > MAQUINAS_ENGASTE * turnos:
            add("ALTA", "maquinas", "Faltan máquinas de engaste aun con 2 turnos completos",
                f"Se requieren {int(req_eng)} engastadores y hay {MAQUINAS_ENGASTE} máquinas × 2 turnos = {MAQUINAS_ENGASTE * 2} puestos.",
                f"Evaluar compra/alquiler de {math.ceil(req_eng / turnos) - MAQUINAS_ENGASTE} máquinas o un 3.er turno.")
        else:
            t2 = 0
            if len(hc):
                h = hc.copy()
                h["fecha"] = pd.to_datetime(h.fecha).dt.date
                h = h[(h.fecha == h.fecha.max()) & (h.proceso_scm == "ENGASTE") & (h.rol == "OPERADOR")]
                t2 = int(h[h.turno == "T2"].asignados.sum())
            add("MEDIA", "maquinas", "No hace falta comprar máquinas de engaste: hace falta gente en el turno noche",
                f"Se requieren {int(req_eng)} engastadores; con {MAQUINAS_ENGASTE} máquinas × 2 turnos alcanzan. "
                f"Hoy el T2 (19:00-05:00) tiene {t2} engastadores para {MAQUINAS_ENGASTE} máquinas.",
                f"Completar el T2 con hasta {MAQUINAS_ENGASTE - t2} engastadores. CONFIRMAR máquinas operativas (PCP programa con 25).")

    # plan PCP de hoy vs horas disponibles en engaste
    eng_hoy = cd[(cd.fecha == hoy) & (cd.etapa == "ENGASTE")]
    if len(eng_hoy) and _f(eng_hoy.horas_std_plan.iloc[0]):
        horas_std = float(eng_hoy.horas_std_plan.iloc[0])
        pe = pers.set_index("proceso_scm")
        gente = _f(pe.presentes_hoy.get("ENGASTE")) or _f(pe.asignados_hoy.get("ENGASTE")) or 0
        disp = gente * HORAS_ENGASTADOR
        add("ALTA" if disp < horas_std * 0.85 else "INFO", "pcp", "Programa de engaste de hoy vs horas disponibles",
            f"PCP programó {_n(eng_hoy.plan_pcp.iloc[0])} und = {_n(horas_std)} h estándar; con {int(gente)} engastadores hay ≈{_n(disp)} h "
            f"({_pct(disp / horas_std)}).",
            "Priorizar en engaste las OF de la licitación y de entrega más próxima; reprogramar el resto." if disp < horas_std else "Programa alcanzable.")

    # licitación México programada en el PCP
    if len(of):
        mx = of[of.licitacion_mexico.astype(bool)]
        prog = float(mx.cant_engaste.fillna(0).sum() + 0)
        add("ALTA", "pcp", "La licitación México casi no está cargada en el programa del PCP",
            f"En la hoja PCP hay {len(mx)} OF de Impoexpo; pendientes de engaste {_n(prog)} und vs 5,500,000 de la 1.ª entrega.",
            "Pedir a PCP lotear y programar la 1.ª entrega completa (por semana) para poder medir cumplimiento contra plan.")

    # paros de engaste en los últimos 21 días
    e = cd[(cd.etapa == "ENGASTE") & cd.real.notna() & (cd.fecha < hoy) & (cd.fecha >= hoy - dt.timedelta(days=21))
           & (pd.to_datetime(cd.fecha).dt.dayofweek < 5)]
    if len(e) >= 5:
        bajos = e[e.real < 0.3 * e.real.median()]
        if len(bajos):
            add("MEDIA", "paros", f"Engaste casi parado {len(bajos)} día(s) hábil(es) en las últimas 3 semanas",
                "Fechas: " + ", ".join(f"{d:%d/%m}" for d in bajos.fecha) + f" (mediana {_n(e.real.median())} und/día).",
                "Registrar la causa del paro (MP/agujas, máquina, personal) en el Control diario.")

    fuentes = g.get("dim_fuentes_datos", pd.DataFrame())
    faltan = fuentes[fuentes.estado.astype(str).str.contains("FALTA|preliminar", case=False)] if len(fuentes) else fuentes
    if len(faltan):
        add("INFO", "datos", f"{len(faltan)} datos faltan o están incompletos",
            "; ".join(f"{r.dataset}: {r.estado}" for r in faltan.itertuples()),
            "Pedir a Producción (Eduardo) el registro diario por turno en Control_Diario_Produccion.xlsx.")

    # --- titular para Gerencia --------------------------------------------------------------
    ayer = per[(per.periodo == "ayer") & (per.etapa == "ENCAJADO")] if len(per) else pd.DataFrame()
    eng_ayer = per[(per.periodo == "ayer") & (per.etapa == "ENGASTE")] if len(per) else pd.DataFrame()
    if semaforo == "VERDE":
        titular = (f"Tranquilo: vamos bien. Al ritmo real ({_n(base)} und/día) cumplimos la meta del {FIN_HITO:%d/%m}. "
                   "Mantener dotación y vigilar asistencia.")
    elif semaforo in ("AMARILLO", "ROJO"):
        accion = plan_ok.iloc[0].plan if len(plan_ok) else "contratar y abrir turno noche completo"
        titular = (f"{'Atención' if semaforo == 'AMARILLO' else 'Alerta'}: al ritmo actual no llegamos. Faltan ~{_n(gap_dia)} und de PT por día. "
                   f"Para cumplir: {accion}"
                   + (f"; reforzar {cuello.concepto.replace('Personas en ', '')} (+{int(cuello.faltan)} personas)." if cuello is not None and _f(cuello.faltan) else "."))
    else:
        titular = "Sin datos suficientes para evaluar el ritmo."

    estado = pd.DataFrame([{
        "fecha": hoy, "semaforo": semaforo, "titular": titular, "meta_total_hito": round(meta_total), "real_acumulado": round(real_acum),
        "meta_acumulada": round(meta_acum), "brecha_acumulada": round(meta_acum - real_acum), "dias_laborables_restantes": dias_rest,
        "requerido_dia": round(requerido), "meta_hoy": round(meta_hoy), "ritmo_pt_dia_trabajado": _f(ritmo_pt) and round(ritmo_pt),
        "ritmo_pt_dia_calendario": _f(ritmo_cal) and round(ritmo_cal), "dias_ritmo": n_pt, "ritmo_engaste": _f(ritmo_eng) and round(ritmo_eng),
        "capacidad_planta_hoy": _f(cap_planta) and round(cap_planta), "cobertura_ritmo": ratio,
        "cuello_botella": cuello.proceso_scm if cuello is not None else None,
        "pt_ayer": _f(ayer.real.iloc[0]) if len(ayer) else None, "meta_ayer": _f(ayer.meta.iloc[0]) if len(ayer) else None,
        "engaste_ayer": _f(eng_ayer.real.iloc[0]) if len(eng_ayer) else None,
        "fecha_ayer": ayer.desde.iloc[0] if len(ayer) else None,
        "escenario_motor": (esc[esc.recomendado.astype(bool)].nombre.iloc[0] if len(esc) and esc.recomendado.astype(bool).any() else None),
    }])
    recs = pd.DataFrame(rec)
    return {"dim_estado_general": estado, "fact_recomendaciones": recs, "fact_planes_operativos": planes,
            "faq_asistente": faq(estado.iloc[0], recs, per, pers, planes, faltan)}


def faq(e, recs: pd.DataFrame, per: pd.DataFrame, pers: pd.DataFrame, planes: pd.DataFrame, faltan: pd.DataFrame) -> pd.DataFrame:
    """Respuestas listas (sin IA) a las preguntas típicas de Gerencia."""
    def p(periodo, etapa):
        x = per[(per.periodo == periodo) & (per.etapa == etapa)] if len(per) else pd.DataFrame()
        return x.iloc[0] if len(x) else None

    out = [("¿Vamos a cumplir la meta?", e.titular)]
    a, ae = p("ayer", "ENCAJADO"), p("ayer", "ENGASTE")
    if a is not None:
        out.append(("¿Cuánto producimos ayer?",
                    f"El {a.desde:%d/%m}: producto terminado {_n(a.real)} und vs meta {_n(a.meta)} ({_pct(a.cumplimiento_meta)}); "
                    f"engaste {_n(ae.real if ae is not None else None)} und. "
                    "Ojo: el PT se registra al cerrar el lote, así que por día es irregular; mire la semana."))
    s = [p("semana_pasada", et) for et in ("ENGASTE", "ACONDICIONADO", "ENCAJADO")]
    if s[2] is not None:
        out.append(("¿Cuánto producimos la semana pasada?",
                    f"Del {s[2].desde:%d/%m} al {s[2].hasta:%d/%m}: engaste {_n(s[0].real)}, acondicionado {_n(s[1].real)}, "
                    f"producto terminado {_n(s[2].real)} und vs {_n(s[2].meta)} a ritmo de meta ({_pct(s[2].cumplimiento_meta)})."))
    h = p("hoy", "ENGASTE")
    if h is not None:
        out.append(("¿Cuánto llevamos hoy?",
                    f"Engaste registrado hoy: {_n(h.real)} und (los digitadores cargan las tarjetas con retraso). "
                    f"PCP programó {_n(h.plan_pcp)} und de engaste para hoy."))
    if len(recs):
        top = recs[recs.nivel.isin(["ALTA", "MEDIA"])].head(4)
        out.append(("¿Qué hacemos para cumplir?", " ".join(f"{i + 1}) {r.titulo}: {r.accion}" for i, r in enumerate(top.itertuples()))))
    tot = int(pers.faltan.clip(lower=0).sum()) if "faltan" in pers else 0
    out.append(("¿Cuántas personas faltan?",
                f"Faltan {tot} operadores para la meta diaria: "
                + ", ".join(f"{r.concepto.replace('Personas en ', '')} +{int(r.faltan)}" for r in pers.itertuples() if _f(r.faltan) and r.faltan > 0) + "."))
    m = recs[recs.tema == "maquinas"] if len(recs) else recs
    if len(m):
        out.append(("¿Necesitamos comprar más máquinas engastadoras?", f"{m.iloc[0].titulo}. {m.iloc[0].detalle} {m.iloc[0].accion}"))
    if len(planes):
        out.append(("¿Si trabajamos de lunes a viernes llegamos?",
                    " ".join(f"{r.plan}: {_pct(r.cobertura)} ({'sí' if r.cumple else 'no'})." for r in planes[~planes.contratar].itertuples())))
    if len(faltan):
        out.append(("¿Qué datos faltan?", "; ".join(f"{r.dataset}: {r.estado}" for r in faltan.itertuples())))
    return pd.DataFrame(out, columns=["pregunta", "respuesta"])
