"""Torre única: semáforo, serie diaria por proyecto, /api/resumen liviano, redirecciones, «anular» del programa PCP
y el enlace de Wilson a la caja. Todo con datos sintéticos (sin red ni Excel reales)."""
import datetime as dt

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from scm import api, pcp_db, tablero, wilson

D = dt.date


def test_semaforo_unico():
    assert tablero.SEMAFORO == {"verde": 1.0, "ambar": 0.9}
    assert tablero.semaforo(100, 100) == "verde"
    assert tablero.semaforo(95, 100) == "ambar"
    assert tablero.semaforo(89, 100) == "rojo"
    assert tablero.semaforo(None, 100) == "gris" and tablero.semaforo(50, 0) == "gris"


def test_flujo_serie_diaria_por_proyecto(monkeypatch):
    monkeypatch.setattr(tablero, "FLUJO_DESDE", D(2026, 11, 1))
    fl = pd.DataFrame([
        {"fecha": "2026-11-01", "etapa": "ENGASTE", "proyecto": "MEX", "cantidad": 100, "personas": 3},
        {"fecha": "2026-11-01", "etapa": "ENGASTE", "proyecto": "TOT", "cantidad": 150, "personas": 5},
        {"fecha": "2026-11-03", "etapa": "ENGASTE", "proyecto": "TOT", "cantidad": 90, "personas": 4},
    ])
    areas = [{"id": "engaste", "segmentos": {"total": {"meta": 1000, "hoy_debe": 120, "dias": [
        {"fecha": "2026-11-01", "debimos": 100}, {"fecha": "2026-11-02", "debimos": 0}, {"fecha": "2026-11-03", "debimos": 100}]}}}]
    out = tablero._flujo(areas, {"flujo": fl}, D(2026, 11, 3))
    e = next(x for x in out["etapas"] if x["id"] == "ENGASTE")
    assert out["semaforo"] == tablero.SEMAFORO
    assert e["proyectos"]["TOT"]["dias"] == [["2026-11-01", 150, 100, 5], ["2026-11-02", None, None, None],
                                             ["2026-11-03", 90, 100, 4]]           # [fecha, real, meta, personas]
    assert e["proyectos"]["MEX"]["dias"][0] == ["2026-11-01", 100, None, 3]   # sin meta de México en el sintético
    assert e["proyectos"]["TOT"]["real_acum"] == 240                           # misma serie que el acumulado


def test_resumen_quita_el_detalle_y_conserva_los_numeros():
    d = {"hoy": "2026-11-24", "meta": {"total": 10}, "areas": [1] * 50, "ciclo": {"x": 1}, "engaste_hora": {"dias": {}},
         "directorio": {"flujo": {"etapas": [{"id": "ENGASTE"}]}, "dias": [1, 2], "simulador": {},
                        "ciclo_e2e": {"ok": True, "ofs": [1] * 99, "pedidos": [1], "proyectos": [{"id": "TOT"}],
                                      "mexico": {"claves": 54, "lista": [1] * 54}}}}
    r = api.resumen(d)
    assert r["resumen"] is True and r["meta"] == d["meta"] and "areas" not in r and "engaste_hora" not in r
    assert r["directorio"]["flujo"] == d["directorio"]["flujo"] and "dias" not in r["directorio"]
    ce = r["directorio"]["ciclo_e2e"]
    assert "ofs" not in ce and ce["proyectos"] and ce["mexico"] == {"claves": 54}
    assert len(d["directorio"]["ciclo_e2e"]["ofs"]) == 99                      # no modifica el original


def test_paginas_anteriores_redirigen_a_la_torre(monkeypatch):
    c = TestClient(api.app)
    for viejo, nuevo in (("/torre", "/"), ("/menu", "/"), ("/detalle", "/"), ("/directorio", "/#/directorio"),
                         ("/directorio/plan", "/#/directorio")):
        r = c.get(viejo, follow_redirects=False)
        assert r.status_code == 307 and r.headers["location"] == nuevo, viejo
    assert c.get("/legado/menu").status_code == 200 and c.get("/legado/nada").status_code == 404
    html = c.get("/").text
    assert "Pregúntale a Wilson" in html and "Vista Directorio" in html and "Pregúntale a la Torre" not in html


@pytest.fixture
def eng(tmp_path):
    return pcp_db.init_db(f"sqlite:///{(tmp_path / 'pcp.db').as_posix()}", snapshot=False)


def test_anular_programa_es_logico_y_se_puede_reactivar(eng):
    f = D(2026, 11, 24)
    pcp_db.registrar_programa([{"fecha": f, "etapa_codigo": "ENGASTE", "canal_codigo": "CD", "cantidad": 23},
                               {"fecha": f, "etapa_codigo": "ENGASTE", "canal_codigo": "EXP", "cantidad": 23}], "pcp1", eng)
    assert len(pcp_db.programa(f, f, eng=eng)) == 2
    assert pcp_db.anular_programa(f, usuario="pcp1", eng=eng) == 2
    assert pcp_db.programa(f, f, eng=eng) == []                                # deja de contar
    todas = pcp_db.programa(f, f, eng=eng, incluir_anulados=True)               # pero sigue en la base (auditoría)
    assert len(todas) == 2 and all(x["anulado_por"] == "pcp1" and x["anulado_en"] for x in todas)
    pcp_db.registrar_programa([{"fecha": f, "etapa_codigo": "ENGASTE", "canal_codigo": "EXP", "cantidad": 0}], "pcp1", eng)
    vivas = pcp_db.programa(f, f, eng=eng)
    assert len(vivas) == 1 and vivas[0]["cantidad"] == 0 and vivas[0]["anulado_en"] is None


def test_bd_antigua_recibe_las_columnas_de_anular(tmp_path):
    import sqlite3
    db = tmp_path / "vieja.db"
    cn = sqlite3.connect(db)
    cn.execute("CREATE TABLE programa_dia (id INTEGER PRIMARY KEY, fecha DATE, etapa_codigo VARCHAR(20), canal_codigo VARCHAR(10),"
               " familia_codigo VARCHAR(20), cantidad INTEGER, horas_programadas NUMERIC, horas_instaladas NUMERIC, maquinas SMALLINT,"
               " creado_por VARCHAR(120), creado_en DATETIME, modificado_en DATETIME)")
    cn.commit()
    cn.close()
    pcp_db.motor(f"sqlite:///{db.as_posix()}")
    cols = {r[1] for r in sqlite3.connect(db).execute("PRAGMA table_info(programa_dia)")}
    assert {"anulado_por", "anulado_en"} <= cols


def test_api_anular_programa(tmp_path, monkeypatch):
    url = f"sqlite:///{(tmp_path / 'pcp.db').as_posix()}"
    monkeypatch.setenv("SCM_PCP_DB_URL", url)
    monkeypatch.delenv("SCM_API_KEY", raising=False)
    pcp_db.init_db(url, snapshot=False)
    c = TestClient(api.app)
    assert c.post("/api/pcp/programa", json=[{"fecha": "2026-11-24", "etapa_codigo": "ENGASTE", "canal_codigo": "CD",
                                              "cantidad": 23}]).status_code == 201
    r = c.post("/api/pcp/programa/anular", json={"fecha": "2026-11-24"})
    assert r.status_code == 200 and r.json()["anuladas"] == 1
    assert c.get("/api/pcp/programa", params={"fecha": "2026-11-24"}).json() == []


def test_pcp_programa_en_el_tablero(eng, monkeypatch):
    monkeypatch.setattr(pcp_db, "motor", lambda url=None: eng)
    f = D(2026, 11, 24)
    pcp_db.registrar_programa([{"fecha": f, "etapa_codigo": "ENGASTE", "canal_codigo": "CD", "cantidad": 40_000},
                               {"fecha": f, "etapa_codigo": "ENGASTE", "canal_codigo": "EXP", "cantidad": 60_000}], "pcp1", eng)
    p = tablero._pcp_programa(f)
    assert p["ok"] and p["dias"]["2026-11-24"]["ENGASTE"] == {"total": 100_000, "canales": {"CD": 40_000, "EXP": 60_000}}


def test_wilson_enlaza_la_caja(monkeypatch):
    assert wilson.enlace("¿cuánto engastamos ayer?") == "#/engaste"
    assert wilson.enlace("cuánto falta lotear de México y por qué") == "#/loteo"
    assert wilson.enlace("¿cómo vamos con la meta?") == "#/directorio"
    monkeypatch.delenv("SCM_TORRE_URL", raising=False)
    assert wilson.ver_en_torre("engaste de ayer") == ""
    monkeypatch.setenv("SCM_TORRE_URL", "http://torre:8280/")
    assert wilson.ver_en_torre("engaste de ayer") == "\n\nVer en la Torre: http://torre:8280/#/engaste"
