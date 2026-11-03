"""Versión autocontenida del monitor (sin servidor): embebe en monitor.html los datos del Gold.

Uso: python -m scm.reporte_monitor [--copia "<ruta .html>"]   ->  data/gold/monitor_diario.html
En producción no hace falta: /monitor lee /api/monitor en vivo.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import pandas as pd

from scm.store import GoldStore, registros

ROOT = Path(__file__).resolve().parents[2]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--copia")
    a = ap.parse_args()
    g = GoldStore()
    t = g.tablas()
    datos = {"dias": registros(t.get("fact_monitor_dia", pd.DataFrame())), "personal": registros(t.get("agg_personal_proceso", pd.DataFrame())),
             "pedidos": registros(t.get("fact_pedidos", pd.DataFrame())),
             "control": registros(t.get("fact_control_proceso_dia", pd.DataFrame())),
             "fuentes": registros(t.get("dim_fuentes_datos", pd.DataFrame())), "generado": g.generado()}
    html = (ROOT / "dashboard" / "monitor.html").read_text(encoding="utf-8")
    html = html.replace("/*__DATA__*/null", json.dumps(datos, ensure_ascii=False, allow_nan=False, default=str))
    out = ROOT / "data" / "gold" / "monitor_diario.html"
    out.write_text(html, encoding="utf-8")
    if a.copia:
        Path(a.copia).write_text(html, encoding="utf-8")
    print("OK", out, "| copia:", a.copia or "-")


if __name__ == "__main__":
    main()
