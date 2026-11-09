"""Pronóstico de Lima (Open-Meteo) sin red: la respuesta HTTP se simula."""
from scm import agente, clima

RESPUESTA = {"daily": {
    "time": ["2026-11-09", "2026-11-10", "2026-11-11"],
    "temperature_2m_max": [26.0, 27.4, 31.0],
    "temperature_2m_min": [19.0, 20.0, 22.0],
    "apparent_temperature_max": [27.0, 29.0, 34.0],
    "uv_index_max": [7.0, 9.5, 11.0],
    "precipitation_probability_max": [0, 5, 10],
}}


def test_pronostico_marca_calor_y_recomienda_hidratacion():
    urls = []
    r = clima.pronostico_lima(getter=lambda u: urls.append(u) or RESPUESTA)
    assert "api.open-meteo.com" in urls[0] and "timezone=America%2FLima" in urls[0] and "forecast_days=7" in urls[0]
    assert [d["calor"] for d in r["dias"]] == [False, True, True]
    assert r["dias_calor"] == 2
    assert r["dias"][0]["dia"] == "lun"
    assert "hidratación" in r["dias"][1]["recomendacion"]
    assert "Calor alto" in r["dias"][2]["recomendacion"] and "UV" in r["dias"][2]["recomendacion"]
    assert "protocolo de hidratación" in r["resumen"]


def test_sin_red_devuelve_error_legible():
    def falla(_):
        raise TimeoutError("timeout")
    r = clima.pronostico_lima(getter=falla)
    assert r["dias"] == [] and "Open-Meteo" in r["error"]


def test_sin_calor():
    r = clima.pronostico_lima(getter=lambda u: {"daily": {"time": ["2026-11-09"], "temperature_2m_max": [22.0]}})
    assert r["dias_calor"] == 0 and "Sin días" in r["resumen"]
    assert r["dias"][0]["min_c"] is None


def test_recomendacion_dia_umbrales():
    assert clima.recomendacion_dia(None) == "Sin pronóstico."
    assert clima.recomendacion_dia(26.9).startswith("Templado")
    assert clima.recomendacion_dia(27).startswith("Calor (")
    assert clima.recomendacion_dia(30).startswith("Calor alto")


def test_agente_expone_clima_lima(monkeypatch):
    monkeypatch.setattr(clima, "_get", lambda url, timeout=clima.TIMEOUT: RESPUESTA)
    assert any(h["name"] == "clima_lima" for h in agente.HERRAMIENTAS)
    r = agente.ejecutar("clima_lima", {"dias": 3}, {})
    assert r["dias_calor"] == 2 and len(r["dias"]) == 3
