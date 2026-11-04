"""Conector Grafana: sin red (HTTP simulado)."""
from datetime import date

import pandas as pd
import pytest

from scm import grafana

CFG = {"url": "http://grafana.test", "auth": "Bearer x"}

DASH = {"dashboard": {"title": "Engaste por Personal", "templating": {"list": [
    {"name": "DS", "type": "datasource", "current": {"value": "mssql-uid"}}]},
    "panels": [
        {"type": "stat", "title": "Engastes Hoy", "datasource": {"uid": "mssql-uid", "type": "mssql"},
         "targets": [{"refId": "A", "rawSql": "SELECT SUM(Cantidad) FROM TBMEngasteDigitador"}]},
        {"type": "stat", "title": "Eficiencia Ayer", "options": {"reduceOptions": {"calcs": ["mean"]}},
         "targets": [{"refId": "A", "datasource": {"uid": "${DS}"}, "rawSql": "SELECT 1"}]},
        {"type": "row", "title": "Fila", "panels": [
            {"type": "stat", "title": "Engastes Ayer", "datasource": "mssql-uid", "targets": [{"refId": "A", "rawSql": "SELECT 2"}]}]},
        {"type": "table", "title": "Analisis de engastador", "targets": [{"refId": "A", "rawSql": "SELECT 3"}]},
    ]}}


def frame(*cols, tipos=None):
    tipos = tipos or ["number"] * len(cols)
    return {"results": {"A": {"frames": [{"schema": {"fields": [{"type": t} for t in tipos]},
                                          "data": {"values": [list(c) for c in cols]}}]}}}


def test_recorrer_paneles_incluye_filas():
    titulos = [p["title"] for p in grafana.recorrer_paneles(DASH["dashboard"]["panels"])]
    assert titulos == ["Engastes Hoy", "Eficiencia Ayer", "Engastes Ayer", "Analisis de engastador"]


@pytest.mark.parametrize("titulo,dash,esperado", [
    ("Engastes Hoy", "engaste-por-personal", ("unidades", "ENGASTE", "hoy")),
    ("Eficiencia Mes", "engaste-por-personal", ("eficiencia", "ENGASTE", "mes")),
    ("Acondicionados ayer", "acondicionado", ("unidades", "ACONDICIONADO", "ayer")),
    ("Eficiencia Enrollado Hoy", "acondicionado-detalle", ("eficiencia", "ENROLLADO", "hoy")),
    ("Enrollado AYER", "acondicionado-detalle", ("unidades", "ENROLLADO", "ayer")),
    ("Etiquetado HOY", "acondicionado-detalle", ("unidades", "ETIQUETADO", "hoy")),
])
def test_clasificar(titulo, dash, esperado):
    c = grafana.clasificar(titulo, dash)
    assert (c["metrica"], c["operacion"], c["dia"]) == esperado


def test_clasificar_ignora_otros():
    assert grafana.clasificar("Avance acondicionado hoy", "acondicionado") is None
    assert grafana.clasificar("Analisis de engastador", "engaste-por-personal") is None
    assert grafana.clasificar("Eficiencia Mes", "acondicionado-detalle") is None


def test_extraer_valor():
    assert grafana.extraer_valor(frame([1, 2, 19223])) == 19223
    assert grafana.extraer_valor(frame([1700000000000, 1700000060000], [5, 7], tipos=["time", "number"])) == 7
    assert grafana.extraer_valor(frame([1, 2, 3]), ["sum"]) == 6
    assert grafana.extraer_valor(frame([None, 4.5, None])) == 4.5
    assert grafana.extraer_valor({"results": {"A": {"frames": []}}}) is None


def test_leer_kpis_con_http_simulado(monkeypatch):
    llamadas = []

    def falso(cfg, method, path, body=None, auth=True, timeout=30):
        grafana._validar(method, path)
        llamadas.append((method, path))
        if path.startswith("/api/dashboards/uid/"):
            return DASH if path.endswith("cpjdjt5") else {"dashboard": {"panels": []}}
        sql = body["queries"][0]["rawSql"]
        assert body["queries"][0]["datasource"]["uid"] == "mssql-uid"
        return frame([{"SELECT 1": 0.817, "SELECT 2": 85224}.get(sql, 19223)])

    monkeypatch.setattr(grafana, "_request", falso)
    kpis = grafana.leer_kpis(CFG)
    por = {(k["metrica"], k["dia"]): k["valor"] for k in kpis}
    assert por == {("unidades", "hoy"): 19223, ("eficiencia", "ayer"): 0.817, ("unidades", "ayer"): 85224}
    assert all(m in ("GET", "POST") for m, _ in llamadas)


def test_a_reales_y_fusionar():
    kpis = [{"metrica": "unidades", "operacion": "ENGASTE", "dia": "hoy", "valor": 20100.4, "panel": "Engastes Hoy", "dashboard": "e"},
            {"metrica": "unidades", "operacion": "ENGASTE", "dia": "ayer", "valor": 85224, "panel": "Engastes Ayer", "dashboard": "e"},
            {"metrica": "unidades", "operacion": "ACONDICIONADO", "dia": "hoy", "valor": 76356, "panel": "x", "dashboard": "a"},
            {"metrica": "eficiencia", "operacion": "ENGASTE", "dia": "hoy", "valor": 0.76, "panel": "y", "dashboard": "e"},
            {"metrica": "unidades", "operacion": "ENGASTE", "dia": "mes", "valor": 104447, "panel": "z", "dashboard": "e"}]
    r = grafana.a_reales(kpis, date(2026, 11, 3))
    assert len(r) == 3
    hoy = r[(r.fecha == "2026-11-03") & (r.operacion == "ENGASTE")].iloc[0]
    assert hoy.cantidad == 20100 and "PARCIAL" in hoy.nota and hoy.fuente == "Grafana API"
    assert r[(r.fecha == "2026-11-02")].cantidad.tolist() == [85224]

    existente = pd.DataFrame([
        {"fecha": "2026-11-02", "operacion": "ENGASTE", "cantidad": "85000", "fuente": "Grafana SatelliteCore", "nota": "a mano"},
        {"fecha": "2026-11-03", "operacion": "ACONDICIONADO", "cantidad": "70000", "fuente": "Supervisor", "nota": "manual"},
        {"fecha": "2026-11-01", "operacion": "ENGASTE", "cantidad": "1000", "fuente": "Grafana SatelliteCore", "nota": "viejo"}])
    out = grafana.fusionar(existente, r)
    clave = {(f, o): (int(c), s) for f, o, c, s in zip(out.fecha, out.operacion, out.cantidad, out.fuente)}
    assert clave[("2026-11-02", "ENGASTE")] == (85224, "Grafana API")       # Grafana se reemplaza
    assert clave[("2026-11-03", "ACONDICIONADO")] == (70000, "Supervisor")  # manual se respeta
    assert clave[("2026-11-03", "ENGASTE")] == (20100, "Grafana API")       # nuevo se agrega
    assert ("2026-11-01", "ENGASTE") in clave                                # otras fechas quedan
    assert len(out) == 4


def test_actualizar_reales_csv(tmp_path):
    p = tmp_path / "Reales_Validados.csv"
    kpis = [{"metrica": "unidades", "operacion": "ENGASTE", "dia": "ayer", "valor": 1, "panel": "p", "dashboard": "d"}]
    grafana.actualizar_reales(str(p), kpis, date(2026, 11, 3))
    grafana.actualizar_reales(str(p), kpis, date(2026, 11, 3))
    assert len(pd.read_csv(p)) == 1


@pytest.mark.parametrize("method,path", [
    ("DELETE", "/api/dashboards/uid/cpjdjt5"), ("POST", "/api/dashboards/db"), ("PUT", "/api/dashboards/uid/x"),
    ("POST", "/api/datasources"), ("GET", "/api/admin/users"), ("PATCH", "/api/ds/query"),
    ("GET", "/api/dashboards/uid/../admin"),
])
def test_guarda_rechaza_escrituras(method, path):
    with pytest.raises(grafana.OperacionNoPermitida):
        grafana._request(CFG, method, path)


def test_sin_credenciales(monkeypatch):
    with pytest.raises(grafana.SinCredenciales):
        grafana._request({"url": "http://grafana.test", "auth": None}, "GET", "/api/dashboards/uid/cpjdjt5")
