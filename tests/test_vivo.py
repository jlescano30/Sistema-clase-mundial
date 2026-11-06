"""Producción en vivo (scm.vivo): rangos de fechas y armado desde SQL con datos sintéticos (sin conexión real)."""
import datetime as dt

import pandas as pd

from scm import vivo

HOY = dt.date(2026, 11, 4)  # miércoles


def test_rangos_de_fechas():
    assert vivo.rango("hoy", hoy=HOY)[:2] == (HOY, HOY)
    assert vivo.rango("ayer", hoy=HOY)[:2] == (dt.date(2026, 11, 3),) * 2
    assert vivo.rango("hace7", hoy=HOY)[:2] == (dt.date(2026, 10, 28),) * 2
    assert vivo.rango("semana", hoy=HOY)[:2] == (dt.date(2026, 11, 2), HOY)
    assert vivo.rango("semana_pasada", hoy=HOY)[:2] == (dt.date(2026, 10, 26), dt.date(2026, 11, 1))
    assert vivo.rango("mes_anterior", hoy=HOY)[:2] == (dt.date(2026, 10, 1), dt.date(2026, 10, 31))
    assert vivo.rango("rango", dt.date(2026, 11, 2), dt.date(2026, 10, 30), hoy=HOY)[:2] == (dt.date(2026, 10, 30), dt.date(2026, 11, 2))
    assert vivo.rango_anterior(HOY, HOY) == (dt.date(2026, 10, 28),) * 2


def test_resumen_desde_sql_sintetico(monkeypatch):
    d = dt.date(2026, 11, 3)
    reg = pd.DataFrame([
        # fecha, proceso, turno, persona, nombre, lote, cantidad, minutos, esperada, seg_est, seg_real, merma, ultimo
        [d, "ENGASTE", "T1", "1", "Persona A", "L1", 1000, 480, 1250, None, None, None, "2026-11-03 16:00"],
        [d, "ENGASTE", "T2", "2", "Persona B", "L2", 600, 480, 1000, None, None, None, "2026-11-04 04:00"],
        [d, "ENROLLADO", "T1", "3", "Persona C", "L1", 500, 400, None, 20000, 25000, None, None],
        [d, "ACONDICIONADO", None, "4", "Persona D", None, 800, None, None, None, None, 40, None],
    ], columns=["fecha", "proceso", "turno", "cod_persona", "nombre", "lote", "cantidad", "minutos", "esperada",
                "seg_estandar", "seg_reales", "merma", "ultimo"])
    hora = pd.DataFrame({"proceso": ["ENGASTE", "ENGASTE"], "hora": [8, 22], "cantidad": [1000, 600]})
    merma = pd.DataFrame({"fecha": [d], "cod_persona": ["1"], "cantidad": [990], "merma": [10]})
    monkeypatch.setattr(vivo, "sql_configurado", lambda: True)
    monkeypatch.setattr(vivo, "_leer_sql", lambda d1, d2: (reg.copy(), hora, merma))
    monkeypatch.setattr(vivo, "lotes_licitacion", lambda: ({"L1"}, {"L1", "L2"}))
    g = {"fact_monitor_dia": pd.DataFrame({"fecha": [d], "meta_dia": [2000], "meta_licitacion": [1200],
                                           "meta_regulares": [800], "laborable": [True]})}
    r = vivo.resumen(g, preset="ayer", hoy=HOY)
    assert r["fuente"] == "sql"
    p = {x["proceso"]: x for x in r["procesos"]}
    assert p["ENGASTE"]["cantidad"] == 1600 and p["ENGASTE"]["licitacion"] == 1000 and p["ENGASTE"]["regular"] == 600
    assert abs(p["ENGASTE"]["eficiencia"] - 1600 / 2250) < 1e-9          # Σcantidad / Σesperada, no promedio
    assert abs(p["ENROLLADO"]["eficiencia"] - 0.8) < 1e-9                 # Σseg_estandar / Σseg_reales
    assert abs(p["ENGASTE"]["merma_pct"] - 0.01) < 1e-9
    assert p["ENGASTE"]["cumplimiento"] == 0.8
    assert r["por_dia"][0]["engaste_licitacion"] == 1000 and r["por_dia"][0]["cumple"] is False
    assert {t["turno"] for t in r["por_turno"] if t["proceso"] == "ENGASTE"} == {"T1", "T2"}
    assert any("2 turnos" in x["titulo"] for x in r["recomendaciones"])
    assert all("cod_persona" not in x for x in r["personas"])


def test_sin_sql_usa_gold(monkeypatch):
    monkeypatch.setattr(vivo, "sql_configurado", lambda: False)
    hist = [{"fecha": "2026-11-03", "engaste": 500, "acondicionado": 400, "pt": 100, "engaste_asignados": 10}]
    r = vivo.resumen({}, hist, preset="ayer", hoy=HOY)
    assert r["fuente"] == "gold" and r["aviso"]
    assert {x["proceso"]: x["cantidad"] for x in r["procesos"]}["ENGASTE"] == 500
