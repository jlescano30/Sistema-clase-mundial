"""Ingesta diaria -> actualiza las hojas operativas de data/input/inputs_scm.xlsx.

Diario (recomendado):   python -m scm.ingest --hub --pcp <UNIFICADO PCP.xlsm> --control <Control_Diario_Produccion.xlsx>
                        --hub lee los CSV del Hub de Datos (asistencia, engaste, PT); por defecto SCM_HUB_DIR
Solo archivos:          python -m scm.ingest --asignacion <ReporteAsignacion.xlsx> --pcp <UNIFICADO PCP.xlsm>
Producción (Lakehouse): python -m scm.ingest --fuente sql      (lee Gold/Silver en 60.28 y el PCP desde SharePoint)

Hojas que toca: personal, headcount_dia, plan_pcp_dia, real_operacion_dia, real_operacion_pcp, lotes_pcp,
produccion_real, captura_planta, fuentes_datos.
No toca las hojas de configuración (cfg_*, metas, mix, tasas): esas las mantiene el equipo.
"""
from __future__ import annotations

import argparse
from pathlib import Path

import pandas as pd

from scm import control, headcount, hub, pcp
from scm.excel import read_tables, write_tables

ROOT = Path(__file__).resolve().parents[2]
INPUTS = ROOT / "data" / "input" / "inputs_scm.xlsx"


def actualizar_personal(actual: pd.DataFrame, nuevo: pd.DataFrame) -> pd.DataFrame:
    """Reemplaza al personal ACTUAL por el del día; conserva NUEVOS y los campos manuales (HE, eficiencia histórica)."""
    manual = [c for c in ("hace_horas_extra", "eficiencia_hist", "fecha_ingreso") if c in actual]
    previos = actual[actual.get("tipo", "ACTUAL") == "ACTUAL"].set_index("cod_persona")[manual] if len(actual) else pd.DataFrame()
    nuevo = nuevo.copy()
    nuevo["cod_persona"] = nuevo.cod_persona.astype(str)
    for c in manual:
        if c in previos:
            m = nuevo.cod_persona.map(previos[c].to_dict())
            nuevo[c] = m.where(m.notna(), nuevo.get(c))
    contratados = actual[actual.get("tipo", "ACTUAL") == "NUEVO"] if len(actual) else actual
    return pd.concat([nuevo, contratados], ignore_index=True)


def reemplazar_fechas(hist: pd.DataFrame | None, nuevo: pd.DataFrame, col="fecha") -> pd.DataFrame:
    """Idempotente: si se reingesta un día, se reemplaza (no se duplica)."""
    if hist is None or hist.empty:
        return nuevo
    hist = hist.copy()
    hist[col] = pd.to_datetime(hist[col]).dt.date
    return pd.concat([hist[~hist[col].isin(set(nuevo[col]))], nuevo], ignore_index=True).sort_values(col)


def desde_archivos(asignacion: str | None, pcp_path: str | None) -> dict[str, pd.DataFrame]:
    out = {}
    if asignacion:
        p = headcount.leer_reporte_asignacion(asignacion)
        out["headcount_dia"] = headcount.resumen(p)
        out["personal"] = pd.DataFrame({"cod_persona": p.cod_persona, "nombre": p.nombre.astype(str).str.strip(),
                                        "proceso": p.proceso_scm, "rol": p.rol, "turno": p.turno, "tipo": "ACTUAL",
                                        "fecha_ingreso": None, "hace_horas_extra": 0})
    if pcp_path:
        t = pcp.leer_pcp(pcp_path)
        out["plan_pcp_dia"] = t["plan_engaste_dia"]
        out["real_operacion_dia"] = t["real_operacion_dia"]
        out["lotes_pcp"] = t["lotes_pcp"]
        out["plan_pcp_of"] = t["plan_pcp_of"]
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--asignacion")
    ap.add_argument("--pcp")
    ap.add_argument("--hub", nargs="?", const=str(hub.HUB_DEFECTO), help="carpeta con los CSV del Hub de Datos")
    ap.add_argument("--control", help="Control_Diario_Produccion.xlsx que llenan los supervisores")
    ap.add_argument("--fuente", choices=["archivos", "sql"], default="archivos")
    ap.add_argument("--inputs", default=str(INPUTS))
    a = ap.parse_args()

    if a.fuente == "sql":
        from scm import sources
        nuevo = sources.desde_lakehouse()
    else:
        nuevo = desde_archivos(a.asignacion, a.pcp)

    t = read_tables(Path(a.inputs))
    if "real_operacion_pcp" not in t and "real_operacion_dia" in t:
        t["real_operacion_pcp"] = t["real_operacion_dia"]  # primera vez: lo vigente es solo PCP
    if "real_operacion_dia" in nuevo:
        t["real_operacion_pcp"] = nuevo["real_operacion_dia"]  # foto del PCP; el Hub se empalma encima
    if a.hub:
        h = hub.leer_hub(a.hub, pcp_real=t.get("real_operacion_pcp", t.get("real_operacion_dia")))
        nuevo.update(h)
        t["fuentes_datos"] = hub.diagnostico(a.hub)
        t["produccion_real"] = h["produccion_real"]
        t["headcount_dia"] = h["headcount_dia"]  # el Hub trae la historia completa: reemplaza
    if a.control:
        nuevo["captura_planta"] = t["captura_planta"] = control.leer(a.control)
    if "personal" in nuevo:
        t["personal"] = actualizar_personal(t.get("personal", pd.DataFrame()), nuevo["personal"])
    if "headcount_dia" in nuevo and not a.hub:
        t["headcount_dia"] = reemplazar_fechas(t.get("headcount_dia"), nuevo["headcount_dia"])
    for k in ("plan_pcp_dia", "real_operacion_dia", "lotes_pcp", "plan_pcp_of"):
        if k in nuevo:
            t[k] = nuevo[k]  # el PCP es la foto completa vigente
    write_tables(Path(a.inputs), t)
    print("OK", a.inputs, {k: len(v) for k, v in nuevo.items()})


if __name__ == "__main__":
    main()
