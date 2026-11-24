"""Caché del tablero (abre al instante, comparte entre workers vía disco) y de la lectura de los Excel de Proceso productivo."""
import datetime as dt
import os
import time

from scm import api, proceso_productivo as pp, tablero


def _aislar(tmp_path, monkeypatch, calculos):
    monkeypatch.setattr(api, "CACHE_TABLERO", tmp_path / "tablero_vivo.json")
    monkeypatch.setattr(api, "CANDADO_TABLERO", tmp_path / ".tablero.lock")
    monkeypatch.setattr(api, "_TABLERO", {})
    monkeypatch.setattr(api.gold, "tablas", lambda: {})
    monkeypatch.setattr(api.gold, "generado", lambda: "")

    def datos(g, gen):
        calculos.append(1)
        if len(calculos) > 1:
            time.sleep(0.3)  # un cálculo real tarda; la respuesta no debe esperarlo
        return {"hoy": dt.date(2026, 11, 24), "n": len(calculos)}
    monkeypatch.setattr(tablero, "datos", datos)


def test_tablero_abre_desde_cache_y_nuevo_recalcula(tmp_path, monkeypatch):
    calc = []
    _aislar(tmp_path, monkeypatch, calc)
    d = api.api_tablero()                       # sin caché: calcula una vez y la guarda en disco
    assert d == {"hoy": "2026-11-24", "n": 1} and api.CACHE_TABLERO.exists()
    assert api.api_tablero()["n"] == 1 and len(calc) == 1          # al instante, sin recalcular
    monkeypatch.setattr(api, "_TABLERO", {})    # otro worker / reinicio: lee el disco
    assert api.api_tablero()["n"] == 1 and len(calc) == 1
    assert api.api_tablero(nuevo=True)["n"] == 2                   # botón Actualizar
    assert not api.CANDADO_TABLERO.exists()


def test_tablero_viejo_se_refresca_en_fondo(tmp_path, monkeypatch):
    calc = []
    _aislar(tmp_path, monkeypatch, calc)
    api.api_tablero()
    viejo = time.time() - 3600
    os.utime(api.CACHE_TABLERO, (viejo, viejo))
    api._TABLERO["t"] = viejo
    assert api.api_tablero()["n"] == 1          # responde con lo que hay, sin esperar
    for _ in range(50):
        if len(calc) == 2 and not api.CANDADO_TABLERO.exists():
            break
        time.sleep(0.1)
    assert len(calc) == 2 and api.api_tablero()["n"] == 2


def test_lectura_excel_cacheada_por_archivo(tmp_path, monkeypatch):
    monkeypatch.setattr(pp, "CACHE_LECTURA", tmp_path / "cache.pkl")
    leidos = []
    monkeypatch.setattr(pp, "leer_archivo", lambda p, hoy: leidos.append(p.name) or {"archivo": p.name, "aviso": None})
    d = tmp_path / "pp"
    d.mkdir()
    (d / "05.Engaste.xlsx").write_bytes(b"x")
    (d / "07.Enrollado.xlsx").write_bytes(b"y")
    hoy = dt.date(2026, 11, 24)
    assert [a["archivo"] for a in pp.leer(d, hoy)] == ["05.Engaste.xlsx", "07.Enrollado.xlsx"] and len(leidos) == 2
    pp.leer(d, hoy)
    assert len(leidos) == 2                     # nada cambió: no se abre ningún Excel
    (d / "07.Enrollado.xlsx").write_bytes(b"yy")
    pp.leer(d, hoy)
    assert leidos[-1] == "07.Enrollado.xlsx" and len(leidos) == 3   # solo el que cambió
    pp.leer(d, hoy + dt.timedelta(days=1))
    assert len(leidos) == 5                     # otro día: la regla «tecleado hasta ayer» cambia, se relee


def test_sin_nan_para_json(tmp_path, monkeypatch):
    import json
    import math
    import numpy as np
    import pandas as pd
    d = {"a": float("nan"), "b": [1.0, np.float64("nan"), math.inf], "c": {"d": pd.NaT, "e": "x", "f": 2}}
    assert tablero.sin_nan(d) == {"a": None, "b": [1.0, None, None], "c": {"d": None, "e": "x", "f": 2}}
    monkeypatch.setattr(api, "CACHE_TABLERO", tmp_path / "t.json")
    monkeypatch.setattr(api, "_TABLERO", {})
    json.dumps(api.guardar_tablero(d), allow_nan=False)          # lo que exige la respuesta de FastAPI
    assert "NaN" not in tablero.html({"x": float("nan")}).split("/*__DATA__*/")[-1][:50]


def test_portada_torre_y_pregunta_sin_clave(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    calc = []
    _aislar(tmp_path, monkeypatch, calc)
    c = TestClient(api.app)
    r = c.get("/")
    assert r.status_code == 200 and "Torre de Control" in r.text and "Flujo E2E" in r.text
    assert c.get("/menu").status_code == 200
    r = c.post("/api/pregunta", json={"pregunta": "menu"})
    assert r.status_code == 200 and r.json()["respuesta"]


def test_no_reemplaza_dato_bueno_por_sin_conexion(tmp_path, monkeypatch):
    calc = []
    _aislar(tmp_path, monkeypatch, calc)
    api.guardar_tablero({"hoy": "2026-11-24", "n": 1, "vivo": {"ok": True, "hora": "24/11 10:00"}})
    d = api.guardar_tablero({"hoy": "2026-11-24", "n": 2, "vivo": {"ok": False, "error": "timeout"}})
    assert d["n"] == 1 and "falló" in d["vivo"]["aviso"] and api.api_tablero()["n"] == 1
    d = api.guardar_tablero({"hoy": "2026-11-24", "n": 3, "vivo": {"ok": True, "hora": "24/11 10:10"}})
    assert d["n"] == 3 and "aviso" not in d["vivo"]
