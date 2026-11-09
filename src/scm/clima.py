"""Pronóstico del clima de Lima (Open-Meteo, sin API key) y recomendación de bienestar por calor.

Lo usan el asistente del tablero (scm.agente, herramienta clima_lima) y el servidor MCP (scm.mcp_torre).
Solo librería estándar (urllib) para que funcione en cualquier laptop. Timeout de 10 s; si no hay red devuelve un error
legible en vez de romper la conversación.

Uso:  python -m scm.clima
"""
from __future__ import annotations

import datetime as dt
import json
import os
import sys
import urllib.parse
import urllib.request

URL = "https://api.open-meteo.com/v1/forecast"
LAT = float(os.getenv("SCM_CLIMA_LAT", "-12.0464"))    # Lima (configurable con SCM_CLIMA_LAT / SCM_CLIMA_LON)
LON = float(os.getenv("SCM_CLIMA_LON", "-77.0428"))
UMBRAL_CALOR = 27.0      # °C de máxima desde el que se activa el protocolo de hidratación
UMBRAL_CALOR_ALTO = 30.0
TIMEOUT = 10
DIAS_SEMANA = ["lun", "mar", "mié", "jue", "vie", "sáb", "dom"]


def _get(url: str, timeout: float = TIMEOUT) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": "scm-torre/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as r:  # noqa: S310 (URL fija https)
        return json.loads(r.read().decode("utf-8"))


def recomendacion_dia(tmax: float | None, uv: float | None = None) -> str:
    """Texto corto de bienestar para un día según la máxima (y el UV)."""
    if tmax is None:
        return "Sin pronóstico."
    if tmax >= UMBRAL_CALOR_ALTO:
        txt = (f"Calor alto ({tmax:.0f} °C): agua fresca al alcance de cada puesto, 1 vaso (~250 ml) cada 20 min, pausa activa de "
               "5 min cada hora en las horas de más calor (12:00–16:00), rotar cada 2 h los puestos más calientes (sellado, "
               "esterilizado) y ventilación encendida.")
    elif tmax >= UMBRAL_CALOR:
        txt = (f"Calor ({tmax:.0f} °C): recordar hidratación (1 vaso cada 20–30 min), pausa activa de 5 min cada 2 h y "
               "rotación en sellado/esterilizado.")
    else:
        txt = f"Templado ({tmax:.0f} °C): hidratación normal y pausas activas habituales."
    if uv is not None and uv >= 8:
        txt += f" UV {uv:.0f}: evitar exposición al sol en traslados y refrigerio."
    return txt


def pronostico_lima(dias: int = 7, getter=None) -> dict:
    """Pronóstico diario de Lima: máx/mín, sensación térmica máx, UV y recomendación de hidratación si máx ≥ 27 °C.

    getter: función (url) -> dict para pruebas sin red.
    """
    q = urllib.parse.urlencode({
        "latitude": LAT, "longitude": LON, "timezone": "America/Lima", "forecast_days": max(1, min(16, int(dias))),
        "daily": "temperature_2m_max,temperature_2m_min,apparent_temperature_max,uv_index_max,precipitation_probability_max",
    })
    try:
        data = (getter or _get)(f"{URL}?{q}")
    except Exception as ex:  # sin red, timeout, respuesta inválida
        return {"error": f"No se pudo consultar Open-Meteo: {ex}", "fuente": "Open-Meteo", "dias": []}
    d = data.get("daily") or {}
    fechas = d.get("time") or []

    def col(nombre, i):
        v = (d.get(nombre) or [None] * len(fechas))
        return v[i] if i < len(v) else None

    filas = []
    for i, f in enumerate(fechas):
        tmax, uv = col("temperature_2m_max", i), col("uv_index_max", i)
        filas.append({"fecha": f, "dia": DIAS_SEMANA[dt.date.fromisoformat(f).weekday()],
                      "max_c": tmax, "min_c": col("temperature_2m_min", i), "sensacion_max_c": col("apparent_temperature_max", i),
                      "uv_max": uv, "prob_lluvia_pct": col("precipitation_probability_max", i),
                      "calor": bool(tmax is not None and tmax >= UMBRAL_CALOR), "recomendacion": recomendacion_dia(tmax, uv)})
    calurosos = [x for x in filas if x["calor"]]
    if calurosos:
        resumen = (f"{len(calurosos)} de {len(filas)} días con máxima ≥ {UMBRAL_CALOR:.0f} °C "
                   f"({', '.join(x['dia'] + ' ' + x['fecha'][8:10] for x in calurosos)}): activar protocolo de hidratación, pausas "
                   "activas y rotación en sellado/esterilizado esos días.")
    else:
        resumen = f"Sin días con máxima ≥ {UMBRAL_CALOR:.0f} °C en el pronóstico: hidratación y pausas habituales."
    return {"fuente": "Open-Meteo (api.open-meteo.com, sin API key)", "lugar": "Lima", "lat": LAT, "lon": LON,
            "umbral_calor_c": UMBRAL_CALOR, "dias": filas, "dias_calor": len(calurosos), "resumen": resumen}


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    print(json.dumps(pronostico_lima(), ensure_ascii=False, indent=2))
