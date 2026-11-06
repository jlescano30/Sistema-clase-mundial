"""Pruebas de la torre de control: plan PCP por etapa, ciclo, asesor y agente (datos sintéticos, sin llamar a la API)."""
import datetime as dt
import types

import pandas as pd

from scm import agente, asesor, ciclo, monitor, pcp

HOY = dt.date(2026, 11, 10)


def _of():
    return pd.DataFrame({
        "orden_fabricacion": ["A", "B"], "cant_pedida": [1000, 2000], "s_und_std": [18.0, 9.0], "licitacion_mexico": [True, False],
        "cant_engaste": [1000, 2000], "fecha_engaste": [HOY, HOY], "cant_acond": [1000, 2000],
        "fecha_acond": [HOY + dt.timedelta(days=1)] * 2, "cant_encajado": [1000, None], "fecha_encajado": [HOY + dt.timedelta(days=2)] * 2})


def test_plan_etapa_dia_suma_pendiente_y_horas():
    p = pcp.plan_etapa_dia(_of()).set_index(["fecha", "etapa"])
    eng = p.loc[(HOY, "ENGASTE")]
    assert eng.cantidad == 3000 and eng.licitacion == 1000
    assert round(eng.horas_std, 2) == round((1000 * 18 + 2000 * 9) / 3600, 2)
    assert p.loc[(HOY + dt.timedelta(days=2), "ENCAJADO")].cantidad == 1000  # la OF sin pendiente no cuenta


def _gold(real_pt: float):
    dias = pd.date_range("2026-10-26", HOY - dt.timedelta(days=1))
    real = pd.DataFrame([(d.date(), op, real_pt if op == "PT" else 50_000.0) for d in dias if d.dayofweek < 6 for op in ("ENGASTE", "PT")],
                        columns=["fecha", "operacion", "cantidad"])
    hc = pd.DataFrame([(HOY, p, "T1", "OPERADOR", 10, 8) for p in ("ENGASTE", "ENCAJADO")],
                      columns=["fecha", "proceso_scm", "turno", "rol", "asignados", "presentes"])
    t = {"real_operacion_dia": real, "headcount_dia": hc, "plan_pcp_of": _of()}
    meta = monitor.meta_diaria()
    g = {"fact_monitor_dia": meta.assign(personas_requeridas=0)}
    g.update(ciclo.construir(t, HOY))
    prod = pd.DataFrame({"proceso_scm": ["ENGASTE", "ENCAJADO"], "und_persona_dia": [5_000.0, 20_000.0]})
    g["agg_personal_proceso"] = monitor.personal_proceso(hc, prod.assign(fuente=""), 260_000)  # ≈ requerido con la meta 9,064,608 L-V.dropna(subset=["und_persona_dia"])
    g["fact_headcount_proceso_turno"] = hc
    g["plan_pcp_of"] = _of()
    return g


def test_asesor_rojo_cuando_el_ritmo_no_alcanza():
    out = asesor.evaluar(_gold(real_pt=40_000), HOY)
    e = out["dim_estado_general"].iloc[0]
    assert e.semaforo == "ROJO" and "no llegamos" in e.titular
    temas = set(out["fact_recomendaciones"].tema)
    assert {"ritmo", "personal", "pcp"} <= temas
    planes = out["fact_planes_operativos"]
    assert planes[planes.contratar].cumple.any() and not planes[~planes.contratar & (planes.calendario == "L-V")].cumple.any()


def test_asesor_verde_cuando_el_ritmo_alcanza():
    e = asesor.evaluar(_gold(real_pt=300_000), HOY)["dim_estado_general"].iloc[0]
    assert e.semaforo == "VERDE" and "vamos bien" in e.titular.lower()


def test_agente_sin_api_key_usa_reglas(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("ANTHROPIC_AUTH_TOKEN", raising=False)
    g = asesor.evaluar(_gold(real_pt=40_000), HOY)
    r = agente.responder("¿Necesitamos comprar más máquinas engastadoras?", g=g)
    assert r["modo"] == "reglas" and "máquinas" in r["respuesta"]


def test_agente_bucle_de_herramientas(monkeypatch):
    """El modelo pide estado_general, recibe el resultado del Gold y responde: sin red, con un cliente falso."""
    import anthropic
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test")
    g = asesor.evaluar(_gold(real_pt=40_000), HOY)
    llamadas = []

    def create(**kw):
        llamadas.append(kw)
        if len(llamadas) == 1:
            return types.SimpleNamespace(stop_reason="tool_use", content=[types.SimpleNamespace(type="tool_use", id="t1", name="estado_general", input={})])
        assert kw["messages"][-1]["content"][0]["type"] == "tool_result"
        return types.SimpleNamespace(stop_reason="end_turn", content=[types.SimpleNamespace(type="text", text="No llegamos; contratar.")])

    fake = types.SimpleNamespace(beta=types.SimpleNamespace(messages=types.SimpleNamespace(create=create)))
    monkeypatch.setattr(anthropic, "Anthropic", lambda: fake)
    r = agente.responder("¿Vamos a cumplir?", g=g)
    assert r == {"respuesta": "No llegamos; contratar.", "modo": "ia", "herramientas": ["estado_general"]}
    assert llamadas[0]["model"] == agente.MODELO and llamadas[0]["fallbacks"] == "default"


def test_simulador_mas_dias_y_personas_suben_la_produccion():
    g = _gold(real_pt=40_000)
    pers, md = g["agg_personal_proceso"], g["fact_monitor_dia"]
    base = asesor.simular(pers, md, HOY, 8_000_000, calendario="L-S")
    ld = asesor.simular(pers, md, HOY, 8_000_000, calendario="L-D", feriados=True)
    he = asesor.simular(pers, md, HOY, 8_000_000, calendario="L-S", horas_extra=3)
    con = asesor.simular(pers, md, HOY, 8_000_000, calendario="L-S", contratar=50)
    assert ld["dias_trabajo"] > base["dias_trabajo"] and ld["producible_al_hito"] > base["producible_al_hito"]
    assert he["produccion_dia"] > base["produccion_dia"] and con["produccion_dia"] > base["produccion_dia"]
    assert con["faltan_personas_total"] < base["faltan_personas_total"]
    assert sum(con["contratados_por_proceso"].values()) == 50


def test_simulador_turnos_y_tope_de_maquinas():
    g = _gold(real_pt=40_000)
    pers, md = g["agg_personal_proceso"], g["fact_monitor_dia"]
    t1 = asesor.simular(pers, md, HOY, 8_000_000, horas_extra=3, contratar=400, turnos=1, maquinas=10)
    t2 = asesor.simular(pers, md, HOY, 8_000_000, horas_extra=3, contratar=400, turnos=2, maquinas=10)
    t3 = asesor.simular(pers, md, HOY, 8_000_000, horas_extra=3, turnos=3)
    assert t1["puestos_engaste"] == 10 and t2["puestos_engaste"] == 20
    assert t1["contratados_sin_uso"] > 0 and t1["produccion_dia"] <= t2["produccion_dia"]
    assert t3["horas_extra"] == 0 and t3["turnos"] == 3


def test_plan_mensual_y_porque_ayer():
    out = asesor.evaluar(_gold(real_pt=40_000), HOY)
    pm = out["agg_plan_mensual"]
    assert list(pm.mes) == ["2026-11", "2026-12", "2027-01"]
    assert round(pm.meta_regulares.iloc[0]) == 1_600_000 and pm.real_pt.iloc[0] > 0
    e = out["dim_estado_general"].iloc[0]
    assert "NO se cumplió" in e.porque_ayer
    preguntas = set(out["faq_asistente"].pregunta)
    assert {"¿Por qué no cumplimos ayer?", "¿Cuántas personas necesito para cumplir?", "¿Cómo vamos en noviembre y diciembre?",
            "¿Si trabajamos en 2 o 3 turnos cumplimos la meta?"} <= preguntas
