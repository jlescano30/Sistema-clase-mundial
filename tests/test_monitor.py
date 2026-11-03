"""Pruebas de mapeo de procesos, monitor y API (datos sintéticos)."""
import datetime as dt

import pandas as pd

from scm import mapping, monitor


def test_clasificar_centros():
    assert mapping.clasificar("SUTURAS - ENGASTE", "ENGASTE - TURNO 2") == ("ENGASTE", "OPERADOR")
    assert mapping.clasificar("SUTURAS - ENGASTE", "PROBADO TURNO 1") == ("ENGASTE", "PROBADOR")
    assert mapping.clasificar("SUTURAS - SECADO", "SECADO/SELLADO PGA") == ("SELLADO_SINT_ABS", "OPERADOR")
    assert mapping.clasificar("PLANTA - ROTULADO", "ROTULADO") == ("ETIQUETADO", "OPERADOR")
    assert mapping.turno("ENGASTE - TURNO 2") == "T2" and mapping.turno("ROTULADO", "18:00-23:59") == "T2"


def test_meta_diaria_respeta_no_laborables():
    cfg = pd.DataFrame([("2026-12", "2026-12-01", "2026-12-31", 3_000_000, 0, 0.68, "2026-12-25")],
                       columns=["mes", "desde", "hasta", "licitacion", "regulares", "eficiencia_plan", "no_laborables"])
    m = monitor.meta_diaria(cfg)
    assert m.laborable.sum() == 30 and m.meta_dia.sum() == 3_000_000
    assert m.loc[m.fecha == dt.date(2026, 12, 25), "meta_dia"].iloc[0] == 0


def test_requeridos_por_productividad():
    real = pd.DataFrame({"fecha": pd.date_range("2026-10-05", periods=6), "operacion": "ENGASTE", "cantidad": 10_000.0})
    hc = pd.DataFrame({"fecha": ["2026-10-07"], "proceso_scm": ["ENGASTE"], "turno": ["T1"], "rol": ["OPERADOR"],
                       "asignados": [10], "presentes": [None]})
    prod = monitor.productividad(real, hc)
    eng = prod.set_index("proceso_scm").loc["ENGASTE"]
    assert eng.und_persona_dia == 1000
    p = monitor.personal_proceso(hc, prod, meta_dia=25_000).set_index("proceso_scm").loc["ENGASTE"]
    assert p.requeridos == 25 and p.faltan == 15


def test_api_captura_valida(tmp_path, monkeypatch):
    monkeypatch.setenv("SCM_PRD_URL", f"sqlite:///{(tmp_path / 'prd.db').as_posix()}")
    from fastapi.testclient import TestClient
    import scm.api as api
    api._captura = None
    c = TestClient(api.app)
    ok = c.post("/api/captura/produccion", json={"fecha": "2026-11-03", "turno": "T1", "proceso": "ENCAJADO", "unidades_buenas": 100})
    assert ok.status_code == 201
    assert c.post("/api/captura/produccion", json={"fecha": "2026-11-03", "turno": "T3", "proceso": "X", "unidades_buenas": 1}).status_code == 422
    assert len(c.get("/api/captura/produccion", params={"fecha": "2026-11-03"}).json()) == 1
