"""Genera el HTML para Gerencia: distribución de la licitación (hoja 'Diseño vista general') + plan diario de PT al 5/1.

Uso:
    python -m scm.reporte_gerencia --cuadro "<cuadro_margenes_mexico ok.xlsx>" [--copia "<ruta extra .html>"]

Salida: data/gold/plan_gerencia.html (autocontenido; abre con doble clic). Los datos van embebidos: NO se versiona.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
from pathlib import Path

import pandas as pd

from scm import cuadro

ROOT = Path(__file__).resolve().parents[2]
TEMPLATE = ROOT / "dashboard" / "gerencia_template.html"
OUT = ROOT / "data" / "gold" / "plan_gerencia.html"
INPUTS = ROOT / "data" / "input" / "inputs_scm.xlsx"


def leer_cuadro(path) -> dict:
    return cuadro.leer(path)


def contexto_operativo(inputs: Path) -> dict:
    """Lead time engaste->encajado (lotes PCP), ritmo real de PT (ingresos ERP) y velocidades estándar."""
    out = {"lead_p50": 3, "lead_p90": 4, "pt_real_dia": None, "pt_real_desde": None, "pt_real_hasta": None, "tasas": [], "feriados": []}
    if not inputs.exists():
        return out
    t = pd.read_excel(inputs, sheet_name=None)
    if "lotes_pcp" in t:
        lt = t["lotes_pcp"]
        e, n = pd.to_datetime(lt.fecha_engaste, errors="coerce"), pd.to_datetime(lt.fecha_encajado, errors="coerce")
        d = (n - e).dt.days
        d = d[(d >= 0) & (d < 60) & (e >= "2026-06-01")]
        if len(d):
            out["lead_p50"], out["lead_p90"], out["lead_n"] = int(d.median()), int(d.quantile(0.9)), int(len(d))
    if "real_operacion_dia" in t:
        r = t["real_operacion_dia"]
        r = r[r.operacion == "PT"].groupby("fecha").cantidad.sum()
        r.index = pd.to_datetime(r.index)
        r = r[r.index >= r.index.max() - pd.Timedelta(days=27)]
        if len(r):
            out.update(pt_real_dia=float(r.sum() / 24), pt_real_desde=str(r.index.min().date()), pt_real_hasta=str(r.index.max().date()))
    if "tasa_engaste" in t:
        out["tasas"] = t["tasa_engaste"].astype(object).where(pd.notna(t["tasa_engaste"]), None).to_dict("records")
    if "cal_feriados" in t:
        out["feriados"] = [str(pd.to_datetime(x).date()) for x in t["cal_feriados"].fecha]
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cuadro", required=True)
    ap.add_argument("--inputs", default=str(INPUTS))
    ap.add_argument("--copia")
    a = ap.parse_args()
    data = {"cuadro": leer_cuadro(a.cuadro), "operacion": contexto_operativo(Path(a.inputs)),
            "generado": dt.datetime.now().strftime("%Y-%m-%d %H:%M"), "fuente_cuadro": Path(a.cuadro).name}
    html = TEMPLATE.read_text(encoding="utf-8").replace("/*__DATA__*/null", json.dumps(data, ensure_ascii=False, default=str, allow_nan=False))
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(html, encoding="utf-8")
    if a.copia:
        Path(a.copia).write_text(html, encoding="utf-8")
    print("OK", OUT, "| copia:", a.copia or "-")


if __name__ == "__main__":
    main()
