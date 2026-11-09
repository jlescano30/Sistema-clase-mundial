"""Servidor MCP de la Torre (scm.mcp_torre) con datos sintéticos y sin red."""
import datetime as dt
import sys
import urllib.error

import pandas as pd
import pytest

import scm
from scm import agente, mcp_torre as m


def _gold() -> dict:
    fechas = pd.date_range("2026-11-02", "2026-11-06")
    ciclo = pd.concat([pd.DataFrame({"fecha": fechas, "etapa": e, "meta": 200_000.0, "plan_pcp": 150_000.0,
                                     "real": [100_000.0, 120_000.0, None, 90_000.0, 110_000.0], "presentes": 40.0,
                                     "dia_semana": ["lun", "mar", "mié", "jue", "vie"]})
                       for e in ("ENGASTE", "ACONDICIONADO", "ESTERILIZADO", "ENCAJADO")])
    return {
        "dim_parte_hoy": pd.DataFrame([{
            "fecha": "2026-11-06", "fecha_ayer": "2026-11-05", "titulo": "Ayer 45 %", "recomendaciones": "Subir noche\nReparar 5",
            "engaste_ayer": 90_000, "meta_ayer": 200_000, "falta_ayer": 110_000, "engaste_acumulado": 400_000,
            "mexico_acumulado": 100_000, "pt_acumulado": 150_000, "meta_total": 9_064_608, "meta_mexico": 5_764_608,
            "falta_engastar": 8_000_000, "falta_regulares_nov": 535_392, "fuente_regulares": "PCP", "requerido_engaste_dia": 240_000,
            "requerido_mexico_dia": 170_000, "requerido_pt_dia": 230_000, "ritmo_engaste_5d": 70_500, "dias_habiles_engaste": 33,
            "fin_engaste": "2026-12-27"}]),
        "dim_estado_general": pd.DataFrame([{"fecha": "2026-11-06", "semaforo": "ROJO", "titular": "No llegamos",
                                             "cuello_botella": "ESTERILIZADO"}]),
        "fact_ciclo_dia": ciclo,
        "fact_parte_diario": pd.DataFrame({"fecha": fechas, "engaste": [1.0, 2, 3, 4, 5]}),
        "agg_personal_proceso": pd.DataFrame([{"proceso_scm": "ENGASTE", "asignados_hoy": 46, "presentes_hoy": 37, "nota": "x",
                                               "nombre": "NO DEBE SALIR"}]),
        "fact_recomendaciones": pd.DataFrame([{"orden": 1, "titulo": "Subir engaste", "impacto_und_dia": 1000}]),
        "plan_pcp_of": pd.DataFrame({"orden_fabricacion": ["A", "B", "C"], "condicion": ["EN PROD", "STAND BY", "SIN MP"],
                                     "cant_programada": [1000, 500, 200], "codsut": ["X1", "X2", "X3"],
                                     "licitacion_mexico": [True, False, True]}),
        "dim_persona": pd.DataFrame([{"cod_persona": "1", "nombre": "Secreto"}]),
    }


@pytest.fixture
def torre():
    return m.Torre(tablas=_gold())


def test_estado_meta_vamos_y_falta(torre):
    r = m.estado_meta(torre)
    assert r["engaste"]["vamos"] == 400_000 and r["engaste"]["falta"] == 8_000_000
    assert r["mexico"]["falta_engaste"] == 5_764_608 - 100_000
    assert r["regulares"]["meta"] == 3_300_000 and r["regulares"]["vamos_engaste"] == 300_000
    assert r["regulares"]["falta_engaste"] == 8_000_000 - (5_764_608 - 100_000)
    assert r["producto_terminado"]["falta"] == 9_064_608 - 150_000
    assert r["semaforo"] == "ROJO" and r["requerido_por_dia_habil"]["engaste"] == 240_000
    assert r["fuente_datos"] == "tablas de prueba"


def test_estado_meta_sin_parte():
    assert "error" in m.estado_meta(m.Torre(tablas={}))


def test_debimos_hicimos_area_y_totales(torre):
    r = m.debimos_hicimos("enrollado", "2026-11-02", "2026-11-06", torre)
    assert r["etapa_gold"] == "ACONDICIONADO" and "ACONDICIONADO" in r["nota_area"]
    # el 06/11 es «hoy» (EN CURSO) y no cuenta
    assert r["debimos"] == 800_000 and r["hicimos"] == 310_000 and r["falta"] == 490_000
    assert r["dias_sin_dato"] == 1 and r["dias"][-1]["estado"] == "EN CURSO"
    assert m.debimos_hicimos("Producto terminado", t=torre)["etapa_gold"] == "ENCAJADO"
    assert "error" in m.debimos_hicimos("cafetería", t=torre)


def test_nunca_salen_nombres(torre):
    with pytest.raises(PermissionError):
        torre.tabla("dim_persona")
    r = m.personas_hoy(torre)
    assert "nombre" not in r["por_proceso"][0] and "nota" not in r["por_proceso"][0]
    assert m._limpio({"a": [{"nombre_completo": "x", "cod": 1}]}) == {"a": [{"cod": 1}]}


def test_parte_y_recomendaciones_reutilizan_agente(torre):
    p = m.parte_diario("2026-11-03", "2026-11-04", t=torre)
    assert p["parte"]["titulo"] == "Ayer 45 %" and len(p["dias"]) == 2
    r = m.recomendaciones(torre)
    assert r["recomendaciones_asesor"][0]["titulo"] == "Subir engaste" and r["recomendaciones_parte"] == ["Subir noche", "Reparar 5"]


def test_simulacion_simple_estandares():
    r = m.simular_engaste(eficiencia=1.0, hoy=dt.date(2026, 12, 7), fin=dt.date(2026, 12, 11), falta=500_000)
    assert r["capacidad_estandar_dia"] == 141_000 == m.CAPACIDAD_ESTANDAR
    assert r["dias_trabajo"]["habiles"] == 3 and r["dias_trabajo"]["feriados_no_trabajados"] == 2
    assert r["producible"] == 423_000 and r["cumple"] is False and r["brecha"] == 77_000
    r2 = m.simular_engaste(eficiencia=1.0, hoy=dt.date(2026, 12, 7), fin=dt.date(2026, 12, 11), falta=500_000,
                           feriados_trabajados=["2026-12-08", "2026-12-09"])
    assert r2["dias_trabajo"]["total"] == 5 and r2["cumple"] is True
    r3 = m.simular_engaste(turnos=3, maquinas_noche=20, eficiencia=1.0, calendario="L-S", hoy=dt.date(2026, 11, 9),
                           fin=dt.date(2026, 11, 14), falta=1)
    assert r3["capacidad_estandar_dia"] == 117_000 + 2 * 40_000 and r3["dias_trabajo"]["sabados"] == 1
    r4 = m.simular_engaste(maquinas_p1=30, bono_pct=10, asistencia_pct=90, eficiencia=1.0, hoy=dt.date(2026, 11, 9),
                           fin=dt.date(2026, 11, 9), falta=1)
    assert r4["efecto_bono_productividad"] == 0.025 and r4["asistencia"] == 0.9 and r4["alertas"]


def test_simular_usa_eficiencia_observada_y_respaldo(torre, monkeypatch):
    monkeypatch.setitem(sys.modules, "scm.simulacion", None)   # simulacion.py no existe -> respaldo
    monkeypatch.delattr(scm, "simulacion", raising=False)
    r = m.simular(t=torre)
    assert r["motor"].startswith("simulación simple") and r["eficiencia"] == round(70_500 / 141_000, 3)
    assert r["falta_engastar"] == 8_000_000 and r["hasta_fin_engaste"] == "2026-12-27"


def test_simular_usa_el_motor_unico_scm_simulacion(torre):
    """El MCP usa el mismo motor que el tablero (scm.simulacion.simular_parametros)."""
    dos = m.simular(calendario="L-V", turnos=2, eficiencia=0.72, t=torre)
    tres = m.simular(calendario="L-S", turnos=3, eficiencia=0.72, t=torre)
    assert dos["motor"] == tres["motor"] == "scm.simulacion"
    assert tres["total_al_cierre"] > dos["total_al_cierre"]
    assert tres["operarios_lv"]["tarde"] == 23 + 17 and dos["operarios_lv"] == {"p1": 23, "p2": 17, "noche": 12}


def test_backlog_pcp(torre):
    r = m.backlog_pcp(torre)
    cond = {x["condicion"]: x["cantidad"] for x in r["ordenes_por_condicion"]}
    assert cond == {"EN PROD": 1000, "STAND BY": 500, "SIN MP": 200}
    assert [x["orden_fabricacion"] for x in r["ordenes_detenidas_top"]] == ["B", "C"]
    assert "SIN MP" in r["que_va_y_que_no"]


def test_api_de_la_torre_con_api_key():
    llamadas = []

    def getter(url):
        llamadas.append(url)
        if url.endswith("/api/health"):
            return {"ok": True}
        return [{"fecha": "2026-11-06", "titulo": "desde API", "meta_total": 9_064_608}]

    t = m.Torre(url="http://torre:8080/", api_key="k", getter=getter)
    assert t._headers()["X-Api-Key"] == "k"
    assert t.tabla("dim_parte_hoy").titulo.iloc[0] == "desde API"
    assert t.fuente == "API Torre http://torre:8080" and llamadas[-1] == "http://torre:8080/api/gold/dim_parte_hoy"


def test_sin_api_usa_gold_local():
    class Store:
        def tablas(self):
            return {"fact_recomendaciones": pd.DataFrame([{"orden": 1, "titulo": "local"}])}

    def getter(url):
        raise urllib.error.URLError("sin servidor")

    t = m.Torre(getter=getter, store=Store())
    assert m.recomendaciones(t)["recomendaciones_asesor"][0]["titulo"] == "local"
    assert t.fuente == "Gold local (gold_scm)"


def test_preguntar_asistente_api_y_local(monkeypatch):
    t = m.Torre(getter=lambda u: {"ok": True}, poster=lambda u, b: {"respuesta": f"ok {b['pregunta']}", "modo": "ia"})
    r = m.preguntar_asistente("¿llegamos?", t)
    assert r["respuesta"] == "ok ¿llegamos?" and r["via"] == "API Torre"
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("ANTHROPIC_AUTH_TOKEN", raising=False)
    r2 = m.preguntar_asistente("¿llegamos?", m.Torre(tablas=_gold()))
    assert r2["via"] == "asistente local" and r2["modo"] == "reglas"


def test_cerebro_skills_completas():
    sk = m.skills_cerebro()
    esperadas = {"torre-meta", "engaste", "probado", "enrollado-acondicionado", "sellado-esterilizado", "etiquetado-troquelado",
                 "producto-terminado", "gerencia-general", "simulacion", "personas-bienestar", "materia-prima-backlog", "datos-fuentes"}
    assert esperadas <= set(sk)
    for nombre, n, d, _ in ((x[0], *x) for x in agente.cerebro()):
        assert n == nombre and len(d) > 80, nombre


def test_agente_carga_cerebro_acotado():
    bloques = agente.sistema("¿Trabajamos los feriados 8 y 9 de diciembre? ¿bono?")
    assert bloques[0]["cache_control"] and "gerencia-general" in bloques[0]["text"]
    assert "Skill gerencia-general" in bloques[1]["text"]
    assert len(bloques[1]["text"]) <= agente.MAX_CHARS_SKILLS + 200
    assert agente.skills_relevantes("xyz") == []


def test_servidor_mcp_registra_herramientas_y_recursos(torre):
    pytest.importorskip("mcp")
    import asyncio
    srv = m.crear_servidor(torre=torre)
    nombres = {t.name for t in asyncio.run(srv.list_tools())}
    assert nombres == {"estado_meta", "parte_diario", "debimos_hicimos", "personas_hoy", "simular", "backlog_pcp",
                       "recomendaciones", "clima_lima", "preguntar_asistente"}
    uris = {str(r.uri) for r in asyncio.run(srv.list_resources())}
    assert "cerebro://readme" in uris and "cerebro://skills/engaste" in uris
