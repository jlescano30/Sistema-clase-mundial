"""Torre de Control diaria (HTML con logo de Unilene): ¿cumplimos o no?, ciclo de vida, personas por etapa,
recomendaciones del asesor y asistente IA.

Servido:        GET /torre (datos en vivo de /api/torre; el chat usa /api/asistente con Claude)
Autocontenido:  python -m scm.reporte_torre [--copia "<ruta .html>"]  ->  data/gold/torre_control.html
                (datos y logo embebidos; el chat responde con las respuestas deterministas del asesor)
"""
from __future__ import annotations

import argparse
import base64
import json
from pathlib import Path

import pandas as pd

from scm.store import GoldStore, registros

ROOT = Path(__file__).resolve().parents[2]
LOGO_URL = "/static/assets/logo_largo.png"


def datos_torre(t: dict[str, pd.DataFrame], generado: str = "") -> dict:
    vacio = pd.DataFrame()
    est = t.get("dim_estado_general", vacio)
    ped = t.get("fact_pedidos", vacio)
    mx = ped[ped.licitacion_mexico.astype(bool)] if len(ped) and "licitacion_mexico" in ped else vacio
    esc = t.get("agg_escenarios", vacio)
    cols = [c for c in ("escenario_id", "nombre", "nuevos_a_contratar", "cumplimiento_hito1", "cumple", "fecha_fin_8_8M", "recomendado")
            if c in esc]
    ciclo = t.get("fact_ciclo_dia", vacio)
    return {
        "generado": generado,
        "estado": registros(est)[0] if len(est) else None,
        "recomendaciones": registros(t.get("fact_recomendaciones", vacio)),
        "planes": registros(t.get("fact_planes_operativos", vacio)),
        "escenarios": registros(esc[cols]) if len(esc) else [],
        "periodos": registros(t.get("agg_periodos", vacio)),
        "ciclo": registros(ciclo.drop(columns=["etiqueta"], errors="ignore")),
        "personal": registros(t.get("agg_personal_proceso", vacio)),
        "faq": registros(t.get("faq_asistente", vacio)),
        "fuentes": registros(t.get("dim_fuentes_datos", vacio)),
        "pedidos_mx": registros(mx.sort_values("cant_pendiente", ascending=False).head(25)) if len(mx) else [],
        "pedidos_mx_total": {"pedidos": int(len(mx)), "pedida": float(mx.cant_pedida.sum()) if len(mx) else 0,
                             "pendiente": float(mx.cant_pendiente.sum()) if len(mx) else 0},
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--copia")
    a = ap.parse_args()
    g = GoldStore()
    datos = datos_torre(g.tablas(), g.generado())
    html = (ROOT / "dashboard" / "torre.html").read_text(encoding="utf-8")
    logo = base64.b64encode((ROOT / "dashboard" / "assets" / "logo_largo.png").read_bytes()).decode()
    html = html.replace(LOGO_URL, f"data:image/png;base64,{logo}")
    html = html.replace("/*__DATA__*/null", json.dumps(datos, ensure_ascii=False, allow_nan=False, default=str))
    out = ROOT / "data" / "gold" / "torre_control.html"
    out.write_text(html, encoding="utf-8")
    if a.copia:
        Path(a.copia).write_text(html, encoding="utf-8")
    print("OK", out, "| copia:", a.copia or "-")


if __name__ == "__main__":
    main()
