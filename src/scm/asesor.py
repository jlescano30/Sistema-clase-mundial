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


def ritmo(cd: pd.DataFrame, etapa: str, hoy: dt.date, dias=10, dias_semana: int = 6) -> tuple[float | None, int]:
    """Promedio de los últimos días trabajados (L-S, o L-V si dias_semana=5) con dato, antes de hoy."""
    x = cd[(cd.etapa == etapa) & cd.real.notna() & (cd.fecha < hoy) & (pd.to_datetime(cd.fecha).dt.dayofweek < min(dias_semana, 6))]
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
    # meta L-V (calendario de noviembre en adelante) o L-D (plan antiguo): el ritmo se compara en la misma base
    lv = not md[md.laborable & (pd.to_datetime(md.fecha).dt.dayofweek >= 5)].shape[0]
    ritmo_pt, n_pt = ritmo(cd, "ENCAJADO", hoy, dias_semana=5 if lv else 6)
    ritmo_eng, n_eng = ritmo(cd, "ENGASTE", hoy, dias_semana=5 if lv else 6)
    ok = pers.capacidad_hoy.notna()
    cap_planta = float(pers[ok].capacidad_hoy.min()) if ok.any() else None
    cuello = pers[ok].sort_values("cobertura").iloc[0] if ok.any() else None
    # ritmo real por día laborable L-S -> por día calendario del plan L-D
    k = 1.0 if lv else 6 / 7
    ritmo_cal = ritmo_pt * k if ritmo_pt else None
    base = ritmo_cal if ritmo_cal else (cap_planta * k if cap_planta else None)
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
    estado["share_t1_cuello"] = share_t1
    estado["falta_producir"] = round(max(0.0, meta_total - real_acum))

    # --- MVP Gerencia: por qué no se cumplió ayer, meses, pedidos, simulaciones, eficiencia ---------------------------
    t_ayer, txt_ayer = porque_ayer(cd, pers, estado.fecha_ayer.iloc[0])
    pm = plan_mensual(md, cd, hoy, base)
    ped = g.get("fact_pedidos", pd.DataFrame())
    lic = ped[ped.licitacion_mexico.astype(bool)] if len(ped) else ped
    reg = ped[~ped.licitacion_mexico.astype(bool)] if len(ped) else ped
    pedidos = {"meta_licitacion": round(float(md.meta_licitacion.sum())), "meta_regulares": round(float(md.meta_regulares.sum())),
               "pedidos_licitacion": int(len(lic)), "pedida_licitacion": float(lic.cant_pedida.sum()) if len(lic) else 0.0,
               "pendiente_licitacion": float(lic.cant_pendiente.sum()) if len(lic) else 0.0,
               "pedidos_regulares": int(len(reg)), "pedida_regulares": float(reg.cant_pedida.sum()) if len(reg) else 0.0,
               "pendiente_regulares": float(reg.cant_pendiente.sum()) if len(reg) else 0.0}
    sims = {}
    if ok.any():
        falta = float(estado.falta_producir.iloc[0])

        def sim(**kw):
            return simular(pers, md, hoy, falta, share_t1, **kw)
        sims = {"lv": sim(calendario="L-V"), "base": sim(calendario="L-S"), "ld": sim(calendario="L-D", feriados=True),
                "he": sim(calendario="L-S", horas_extra=HORAS_EXTRA),
                "max": sim(calendario="L-D", feriados=True, horas_extra=HORAS_EXTRA)}
        sims["minimo"] = sims["he"]
        sims["t1"] = sim(calendario="L-S", horas_extra=HORAS_EXTRA, turnos=1)
        sims["t3"] = sim(calendario="L-D", feriados=True, turnos=3)
    ef = eficiencia_engaste(g, hoy)
    if ef and ef["ganancia_und_dia"] > 0:
        rec.append({"orden": len(rec) + 1, "nivel": "MEDIA", "tema": "eficiencia",
                    "titulo": f"Subir la eficiencia de engaste: {ef['bajo_70']} de {ef['personas']} engastadores bajo 70%",
                    "detalle": f"Eficiencia últimos {ef['dias']} días {_pct(ef['eficiencia_global'])}, mediana {_pct(ef['mediana'])}. "
                               f"Llevar a la mediana a quienes están debajo suma ≈{_n(ef['ganancia_und_dia'])} und/día sin contratar.",
                    "accion": "Entrenamiento uno a uno con los mejores engastadores, registrar causas de paro y asignar OF por dominio.",
                    "impacto_und_dia": round(ef["ganancia_und_dia"])})
    aus = t_ayer.set_index("etapa").pct_ausentismo.get("ENGASTE") if len(t_ayer) else None
    estado["porque_ayer"] = txt_ayer
    extra = {"porque_ayer": txt_ayer, "plan_mensual": pm, "pedidos": pedidos, "sims": sims, "eficiencia": ef, "ausentismo_engaste": aus}
    recs = pd.DataFrame(rec)
    return {"dim_estado_general": estado, "fact_recomendaciones": recs, "fact_planes_operativos": planes,
            "fact_ayer_etapa": t_ayer, "agg_plan_mensual": pm,
            "dim_pedidos_resumen": pd.DataFrame([pedidos]),
            "faq_asistente": faq(estado.iloc[0], recs, per, pers, planes, faltan, extra)}


def faq(e, recs: pd.DataFrame, per: pd.DataFrame, pers: pd.DataFrame, planes: pd.DataFrame, faltan: pd.DataFrame,
        extra: dict | None = None) -> pd.DataFrame:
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
    out += faq_mvp(e, pers, extra or {})
    if len(faltan):
        out.append(("¿Qué datos faltan?", "; ".join(f"{r.dataset}: {r.estado}" for r in faltan.itertuples())))
    return pd.DataFrame(out, columns=["pregunta", "respuesta"])


def _sim_txt(s: dict) -> str:
    plan = [s["calendario"]]
    if s.get("turnos", 2) != 2:
        plan.append(f"{s['turnos']} turno{'s' if s['turnos'] > 1 else ''}")
    if s["feriados"]:
        plan.append("feriados")
    if s["horas_extra"]:
        plan.append(f"{s['horas_extra']:g} h extra")
    if s["contratar"]:
        plan.append(f"{s['contratar']} contratados")
    if s["mejora_eficiencia"]:
        plan.append(f"+{s['mejora_eficiencia']:.0%} eficiencia")
    return (f"{' + '.join(plan)}: {_n(s['produccion_dia'])} und/día × {s['dias_trabajo']} días = {_n(s['producible_al_hito'])} "
            f"de {_n(s['falta_producir'])} ({_pct(s['cobertura'])}, {'cumple' if s['cumple'] else 'no cumple'})")


def faq_mvp(e, pers: pd.DataFrame, x: dict) -> list[tuple[str, str]]:
    """Preguntas de Gerencia sobre el porqué de ayer, el mes, los pedidos, horas extra, sábados/feriados, personas y eficiencia."""
    out = []
    if x.get("porque_ayer"):
        out.append(("¿Por qué no cumplimos ayer?", x["porque_ayer"]))
    pm = x.get("plan_mensual")
    if pm is not None and len(pm):
        txt = []
        for r in pm.itertuples():
            txt.append(f"{r.mes}: meta {_n(r.meta_total)} (licitación {_n(r.meta_licitacion)} + regulares {_n(r.meta_regulares)}); "
                       f"PT real {_n(r.real_pt)} ({_pct(r.avance)}); al ritmo actual cerraría en {_n(r.proyeccion_cierre)} "
                       f"({_pct(r.cumplimiento_proyectado)})" + (f"; hay que hacer {_n(r.requerido_dia_resto)} por día laborable"
                                                                if r.estado != "cerrado" and _f(r.requerido_dia_resto) else ""))
        out.append(("¿Cómo vamos en noviembre y diciembre?", ". ".join(txt) + "."))
    pd_ = x.get("pedidos")
    if pd_:
        out.append(("¿Cuánto falta de la licitación y de los pedidos regulares?",
                    f"Meta al 05/01: licitación {_n(pd_['meta_licitacion'])} + regulares {_n(pd_['meta_regulares'])} (nov 1.6 M, dic 1.7 M). "
                    f"En el ERP hay {pd_['pedidos_licitacion']} pedidos de la licitación con {_n(pd_['pendiente_licitacion'])} und pendientes y "
                    f"{pd_['pedidos_regulares']} pedidos regulares con {_n(pd_['pendiente_regulares'])} pendientes. "
                    f"Falta cargar en el ERP/PCP ~{_n(max(0, pd_['meta_licitacion'] - pd_['pedida_licitacion']))} und de la 1.ª entrega."))
    S = x.get("sims", {})
    if S:
        b = S.get("base")
        if b:
            out.append(("¿Si hacemos horas extra llegamos?",
                        f"Con el personal de hoy: {_sim_txt(S['he'])}. Sin horas extra: {_sim_txt(b)}. "
                        "Las horas extra solas no alcanzan si el cuello de botella no tiene gente: hay que sumar personas."
                        if not S["he"]["cumple"] else f"Sí: {_sim_txt(S['he'])}."))
            out.append(("¿Si trabajamos sábados, domingos y feriados llegamos?",
                        f"{_sim_txt(S['lv'])}. {_sim_txt(b)}. {_sim_txt(S['ld'])}. Cada día extra trabajado suma ≈{_n(b['produccion_dia'])} und."))
        m = S.get("minimo")
        if m:
            out.append(("¿Cuántas personas necesito para cumplir?",
                        f"Con L-S + 3 h extra hay que tener {m['faltan_personas_total']} personas más: "
                        + ", ".join(f"{k} +{v}" for k, v in m["faltan_personas_para_cumplir"].items())
                        + f". Con L-D + feriados + 3 h extra: {S['max']['faltan_personas_total']} más."
                        + (f" Engaste necesitaría {m['engastadores_necesarios']} engastadores y hay {m['puestos_engaste_2_turnos']} puestos "
                           "(45 máquinas × 2 turnos): hay que comprar máquinas o abrir 3.er turno." if m["faltan_maquinas"] else
                           f" Engaste: {m['engastadores_necesarios']} engastadores caben en {m['puestos_engaste_2_turnos']} puestos (45 máquinas × 2 turnos)"
                           ": no hace falta comprar máquinas, hace falta completar el turno noche.")))
        if S.get("t1") and S.get("t3"):
            t1, t2, t3 = S["t1"], S["he"], S["t3"]
            out.append(("¿Si trabajamos en 2 o 3 turnos cumplimos la meta?",
                        "Los turnos por sí solos no producen más: reparten a la misma gente. Lo que cambian es cuántas personas "
                        f"pueden engastar a la vez (45 máquinas × turnos). 1 turno (L-S + 3 h extra): {_sim_txt(t1)}; tope {t1['puestos_engaste']} "
                        f"engastadores. 2 turnos (L-S + 3 h extra en T1): {_sim_txt(t2)}; tope {t2['puestos_engaste']}. "
                        f"3 turnos L-D (sin horas extra): {_sim_txt(t3)}; tope {t3['puestos_engaste']}. Para cumplir hay que contratar: "
                        f"con 2 turnos faltan {t2['faltan_personas_total']} personas y con 3 turnos L-D {t3['faltan_personas_total']}. "
                        f"Engaste necesita {t2['engastadores_necesarios']} engastadores: con 1 turno no caben (45 puestos)"
                        + (", con 2 turnos sí." if not t2["faltan_maquinas"] else "; con 2 turnos tampoco: abrir 3.er turno o comprar máquinas.")))
    ef = x.get("eficiencia")
    if ef:
        out.append(("¿Cómo mejoramos la eficiencia de los trabajadores?",
                    f"Eficiencia de engaste últimos {ef['dias']} días: {_pct(ef['eficiencia_global'])} (mediana por persona {_pct(ef['mediana'])}); "
                    f"{ef['bajo_70']} de {ef['personas']} engastadores están bajo 70%. Si quienes están bajo la mediana llegan a la mediana se ganan "
                    f"≈{_n(ef['ganancia_und_dia'])} und/día sin contratar. Acciones: 1) entrenamiento uno a uno con los engastadores de mejor "
                    "eficiencia; 2) bajar paros por agujas/MP y máquina (registrar causa en el Control diario); 3) bajar el ausentismo: "
                    + (f"ayer faltó el {_pct(x['ausentismo_engaste'])} en engaste; " if _f(x.get("ausentismo_engaste")) else "")
                    + "4) asignar las OF de calibre/familia que cada persona domina."))
    return out


# --- simulador "¿qué hago para cumplir?" (misma fórmula que el simulador del HTML) -------------------------------------
def dias_trabajo(md: pd.DataFrame, hoy: dt.date, calendario: str = "L-S", feriados: bool = False, hasta: dt.date = FIN_HITO) -> int:
    """Días que se trabajan desde hoy hasta el hito con ese calendario (feriados = días no laborables del plan)."""
    m = md.copy()
    m["fecha"] = pd.to_datetime(m.fecha).dt.date
    m = m[(m.fecha >= hoy) & (m.fecha <= hasta)]
    n = DIAS.get(calendario, 6)
    return int(sum(1 for r in m.itertuples() if r.fecha.weekday() < n and (feriados or r.laborable)))


TURNOS = {1: "1 turno: T1 07:00-17:00 + horas extra 17:00-20:00",
          2: "2 turnos: T1 07:00-17:00 (+HE 17:00-20:00) y T2 21:00-05:00",
          3: "3 turnos de 8 h: 06:00-14:00, 14:00-22:00, 22:00-06:00 (sin horas extra)"}


def simular(pers: pd.DataFrame, md: pd.DataFrame, hoy: dt.date, falta: float, share_t1: float = 0.7, calendario: str = "L-S",
            horas_extra: float = 0.0, feriados: bool = False, contratar: int = 0, mejora_eficiencia: float = 0.0,
            turnos: int = 2, maquinas: int = MAQUINAS_ENGASTE) -> dict:
    """Producción de la planta al hito con un calendario, turnos, horas extra, contratación y mejora de eficiencia.

    Capacidad del proceso = personas x und/persona·día real (octubre) x (1 + mejora) x factor HE x factor turno.
    - Turnos: 1 = todos en T1 (todos pueden hacer HE); 2 = T1 + T2 (HE solo la parte de T1); 3 = 3 x 8 h (sin HE, x 8/9).
    - Engaste no puede tener más personas trabajando que puestos = máquinas x turnos.
    La planta produce lo que permite el proceso más lento (flujo en serie). Cada contratado va al proceso que en ese
    momento es el cuello de botella; si el cuello es engaste y ya no hay puestos, contratar más no sirve (faltan máquinas o turnos).
    """
    p = pers[pers.und_persona_dia.notna() & (pers.und_persona_dia > 0)].copy()
    if p.empty:
        return {"error": "sin productividad por proceso"}
    turnos = min(3, max(1, int(turnos or 2)))
    share = 1.0 if turnos == 1 else 0.0 if turnos == 3 else float(share_t1)
    he = 0.0 if turnos == 3 else float(horas_extra)
    f_turno = 8 / HORAS_TURNO if turnos == 3 else 1.0
    f_he = 1 + share * he / HORAS_TURNO
    upd = p.set_index("proceso_scm").und_persona_dia * (1 + float(mejora_eficiencia)) * f_he * f_turno
    gente = p.set_index("proceso_scm").asignados_hoy.astype(float)
    puestos = int(maquinas) * turnos

    def capacidad(g):
        efectivos = g.copy()
        if "ENGASTE" in efectivos:
            efectivos["ENGASTE"] = min(efectivos["ENGASTE"], puestos)
        return efectivos * upd

    extra = pd.Series(0, index=gente.index)
    sin_uso = 0
    for i in range(max(0, int(contratar))):
        c = capacidad(gente).idxmin()
        if c == "ENGASTE" and gente[c] >= puestos:
            sin_uso = int(contratar) - i
            break
        gente[c] += 1
        extra[c] += 1
    cap = capacidad(gente)
    dias = dias_trabajo(md, hoy, calendario, feriados)
    dia = float(cap.min())
    producible = dia * dias
    req_dia = falta / dias if dias else None
    necesarias = (req_dia / upd).apply(math.ceil) if dias else gente
    falt = (necesarias - gente).clip(lower=0).astype(int)
    eng_total = int(max(gente.get("ENGASTE", 0), necesarias.get("ENGASTE", 0)))
    etq = p.set_index("proceso_scm").concepto.str.replace("Personas en ", "", regex=False)
    return {
        "calendario": calendario, "turnos": turnos, "horario": TURNOS[turnos], "horas_extra": he, "feriados": feriados,
        "contratar": int(contratar), "contratados_sin_uso": sin_uso,
        "mejora_eficiencia": mejora_eficiencia, "dias_trabajo": dias, "produccion_dia": round(dia),
        "cuello_botella": str(cap.idxmin()), "producible_al_hito": round(producible), "falta_producir": round(falta),
        "requerido_por_dia_trabajado": round(req_dia) if req_dia else None,
        "cobertura": producible / falta if falta else None, "cumple": bool(producible >= falta),
        "contratados_por_proceso": {etq[k]: int(v) for k, v in extra.items() if v},
        "faltan_personas_para_cumplir": {etq[k]: int(v) for k, v in falt.items() if v},
        "faltan_personas_total": int(falt.sum()), "engastadores_necesarios": eng_total,
        "puestos_engaste": puestos, "puestos_engaste_2_turnos": int(maquinas) * 2,
        "maquinas_necesarias": math.ceil(eng_total / turnos), "faltan_maquinas": eng_total > puestos,
    }


def plan_mensual(md: pd.DataFrame, cd: pd.DataFrame, hoy: dt.date, ritmo_cal: float | None) -> pd.DataFrame:
    """Noviembre, diciembre y enero: meta licitación + regulares, real de PT y engaste, proyección al cierre al ritmo actual."""
    m = md.copy()
    m["fecha"] = pd.to_datetime(m.fecha).dt.date
    c = cd.copy()
    c["fecha"] = pd.to_datetime(c.fecha).dt.date
    out = []
    for mes, x in m.groupby("mes", sort=True):
        ini, fin = x.fecha.min().replace(day=1), x.fecha.max()
        rng = (c.fecha >= ini) & (c.fecha <= fin) & (c.fecha < hoy)
        real_pt = float(c[rng & (c.etapa == "ENCAJADO")].real.sum())
        real_eng = float(c[rng & (c.etapa == "ENGASTE")].real.sum())
        meta = float(x.meta_dia.sum())
        resto = x[x.fecha >= hoy]
        dias_rest = int(resto.laborable.sum())
        proy = real_pt + (ritmo_cal or 0) * len(resto)
        out.append({"mes": mes, "desde": ini, "hasta": fin, "meta_licitacion": round(x.meta_licitacion.sum()),
                    "meta_regulares": round(x.meta_regulares.sum()), "meta_total": round(meta),
                    "meta_a_la_fecha": round(float(x[x.fecha < hoy].meta_dia.sum())),
                    "real_pt": round(real_pt), "real_engaste": round(real_eng), "avance": real_pt / meta if meta else None,
                    "dias_laborables_restantes": dias_rest,
                    "requerido_dia_resto": round(max(0.0, meta - real_pt) / dias_rest) if dias_rest else None,
                    "proyeccion_cierre": round(proy), "cumplimiento_proyectado": proy / meta if meta else None,
                    "estado": "cerrado" if fin < hoy else "en curso" if ini <= hoy else "por venir"})
    return pd.DataFrame(out)


def porque_ayer(cd: pd.DataFrame, pers: pd.DataFrame, fecha) -> tuple[pd.DataFrame, str]:
    """Ayer por etapa (real vs meta, personas, faltas) y la explicación de por qué no se cumplió."""
    if fecha is None or (isinstance(fecha, float) and math.isnan(fecha)):
        return pd.DataFrame(), ""
    fecha = _d(fecha)
    c = cd.copy()
    c["fecha"] = pd.to_datetime(c.fecha).dt.date
    ref = _f(pers.set_index("proceso_scm").und_persona_dia.get("ENGASTE")) if len(pers) else None
    filas = []
    for r in c[c.fecha == fecha].itertuples():
        asg, pres, real = _f(r.asignados), _f(r.presentes), _f(r.real)
        faltaron = (asg - pres) if asg is not None and pres is not None else None
        filas.append({"fecha": fecha, "etapa": r.etapa, "real": real, "meta": _f(r.meta), "plan_pcp": _f(r.plan_pcp),
                      "cumplimiento_meta": _f(r.cumplimiento_meta), "cumplimiento_plan": _f(r.cumplimiento_plan),
                      "asignados": asg, "presentes": pres, "faltaron": faltaron,
                      "pct_ausentismo": (faltaron / asg) if faltaron is not None and asg else None,
                      "und_por_presente": (real / pres) if real and pres else None,
                      "und_por_asignado": (real / asg) if real and asg else None,
                      "und_por_asignado_ref": ref if r.etapa == "ENGASTE" else None,
                      "fuente_real": getattr(r, "fuente_real", None)})
    t = pd.DataFrame(filas)
    if t.empty:
        return t, ""
    e = t.set_index("etapa")
    partes = [f"{nom} {_n(e.real[et])} de {_n(e.meta[et])} ({_pct(e.cumplimiento_meta[et])})"
              for et, nom in (("ENGASTE", "engaste"), ("ACONDICIONADO", "acondicionado"), ("ENCAJADO", "producto terminado"))
              if et in e.index and _f(e.real.get(et)) is not None]
    cumple = bool(len(e.cumplimiento_meta.dropna())) and all(v >= 1 for v in e.cumplimiento_meta.dropna())
    texto = f"El {fecha:%d/%m} {'SÍ' if cumple else 'NO'} se cumplió la meta del día ({_n(e.meta.dropna().max())} und): " + "; ".join(partes) + "."
    causas = []
    if "ENGASTE" in e.index:
        g = e.loc["ENGASTE"]
        if _f(g.plan_pcp) and _f(g.real):
            causas.append(f"engaste hizo el {_pct(g.cumplimiento_plan)} de lo que PCP programó ({_n(g.plan_pcp)})")
        if _f(g.faltaron):
            causas.append(f"faltaron {int(g.faltaron)} de {int(g.asignados)} engastadores ({_pct(g.pct_ausentismo)})")
        if _f(g.und_por_presente) and _f(g.asignados) and _f(g.meta) and g.und_por_presente * g.asignados < g.meta:
            causas.append(f"aun con los {int(g.asignados)} presentes se habría llegado a ~{_n(g.und_por_presente * g.asignados)}: la dotación "
                          f"no alcanza (a ese ritmo se necesitan ~{_n(math.ceil(g.meta / g.und_por_presente))} engastadores)")
        if _f(g.und_por_asignado) and _f(g.und_por_asignado_ref):
            causas.append(f"la productividad {'no fue el problema' if g.und_por_asignado >= g.und_por_asignado_ref else 'también bajó'}: "
                          f"{_n(g.und_por_asignado)} und por asignado vs {_n(g.und_por_asignado_ref)} promedio de octubre")
    if "ACONDICIONADO" in e.index and _f(e.faltaron.get("ACONDICIONADO")):
        a = e.loc["ACONDICIONADO"]
        causas.append(f"en acondicionado faltaron {int(a.faltaron)} de {int(a.asignados)} ({_pct(a.pct_ausentismo)})")
    if "ENCAJADO" in e.index and _f(e.real.get("ENCAJADO")):
        causas.append("el producto terminado se registra al cerrar cada lote: un día bajo no siempre es un día malo, mire la semana")
    if causas and not cumple:
        texto += " Por qué: " + "; ".join(causas) + "."
    return t, texto


def eficiencia_engaste(g: dict, hoy: dt.date, dias: int = 14) -> dict | None:
    """Eficiencia por engastador (cantidad / esperada) y lo que se gana si quienes están bajo la mediana suben a la mediana."""
    r = g.get("fact_real_persona_dia")
    if r is None or r.empty or "esperada" not in r:
        return None
    r = r.copy()
    r["fecha"] = pd.to_datetime(r.fecha).dt.date
    r = r[(r.fecha < hoy) & (r.fecha >= hoy - dt.timedelta(days=dias)) & (r.esperada > 0)]
    p = r.groupby("cod_persona").agg(u=("unidades", "sum"), e=("esperada", "sum"), d=("fecha", "nunique"))
    p = p[p.d >= 2]
    if len(p) < 5:
        return None
    p["ef"] = p.u / p.e
    med = float(p.ef.median())
    bajo = p[p.ef < med]
    return {"personas": int(len(p)), "eficiencia_global": float(p.u.sum() / p.e.sum()), "mediana": med,
            "bajo_70": int((p.ef < 0.7).sum()), "ganancia_und_dia": float(((med - bajo.ef) * bajo.e / bajo.d).sum()), "dias": dias}
