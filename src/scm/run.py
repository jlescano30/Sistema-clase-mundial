"""Lee data/input/inputs_scm.xlsx -> calcula escenarios -> escribe data/gold/gold_scm.xlsx (lo que lee el dashboard).

Uso: python -m scm.run [--inputs ruta] [--out ruta]
"""
from __future__ import annotations

import argparse
import datetime as dt
import warnings
from pathlib import Path

import pandas as pd

from scm import engine
from scm.excel import read_tables, write_tables

ROOT = Path(__file__).resolve().parents[2]
warnings.filterwarnings("ignore", category=FutureWarning)


def avance_real(prod: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Produccion real (columnas del BD de Power BI / DS_Engaste) -> persona-dia y dia."""
    cols = ["fecha", "cod_persona", "persona", "actividad", "unidades", "merma", "esperada", "horas", "eficiencia"]
    if prod is None or prod.empty:
        return pd.DataFrame(columns=cols), pd.DataFrame(columns=["fecha", "unidades", "merma", "eficiencia"])
    p = prod.copy()
    p["fecha"] = pd.to_datetime(p.Fecha).dt.date
    g = p.groupby(["fecha", "CodPersona", "Persona", "Actividad"]).agg(
        unidades=("Cantidad", "sum"), merma=("Merma", "sum"), esperada=("CantidadEsperada", "sum"),
        segundos=("TiempoSegundos", "sum")).reset_index()
    g["horas"] = g.segundos / 3600
    g["eficiencia"] = (g.unidades / g.esperada).round(3)
    g = g.rename(columns={"CodPersona": "cod_persona", "Persona": "persona", "Actividad": "actividad"})[cols]
    dia = g.groupby("fecha").agg(unidades=("unidades", "sum"), merma=("merma", "sum"), esperada=("esperada", "sum")).reset_index()
    dia["eficiencia"] = (dia.unidades / dia.esperada).round(3)
    return g, dia.drop(columns="esperada")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--inputs", default=str(ROOT / "data" / "input" / "inputs_scm.xlsx"))
    ap.add_argument("--out", default=str(ROOT / "data" / "gold" / "gold_scm.xlsx"))
    a = ap.parse_args()

    t = read_tables(Path(a.inputs))
    inp = engine.Inputs.from_tables(t)
    ev = engine.evaluar(inp)
    res, rec = ev["agg_escenarios"], ev["recomendado"]
    hito = engine._d(inp.p["fecha_hito_1"])

    # detalle persona-dia del escenario recomendado y del plan propuesto (E6)
    detalles = []
    for eid in dict.fromkeys([rec, "E6"]):
        if eid is None or eid not in set(res.escenario_id):
            continue
        esc = inp.escenarios.set_index("escenario_id").loc[eid]
        esc["escenario_id"] = eid
        n = int(res.set_index("escenario_id").loc[eid, "nuevos_a_contratar"])
        _, det = engine.simular(inp, esc, n, hito, detalle_persona=True)
        detalles.append(det)
    persona_dia = pd.concat(detalles, ignore_index=True)

    n_rec = int(res.set_index("escenario_id").loc[rec, "nuevos_a_contratar"]) if rec else 0
    esc_rec = inp.escenarios.set_index("escenario_id").loc[rec] if rec else None
    dim_persona = engine.plantilla(inp, n_rec, esc_rec)
    otros = inp.personal[inp.personal.proceso != "ENGASTE"]
    dim_persona = pd.concat([dim_persona, otros], ignore_index=True)

    demanda = engine.demanda_horas_std(inp)
    real_pd, real_dia = avance_real(t.get("produccion_real"))
    meta = pd.DataFrame([("meta_hito1", 8_800_000), ("fecha_hito1", str(hito)), ("generado", dt.datetime.now().strftime("%Y-%m-%d %H:%M")),
                         ("escenario_recomendado", rec or "NINGUNO"), ("maquinas_engaste", inp.p["maquinas_engaste"]),
                         ("fecha_inicio", str(engine._d(inp.p["fecha_inicio"])))], columns=["clave", "valor"])

    out = Path(a.out)
    write_tables(out, {
        "meta": meta, "agg_escenarios": res, "recomendaciones": engine.recomendaciones(inp, res, rec),
        "fact_sim_escenario_dia": ev["fact_sim_escenario_dia"], "fact_sim_persona_dia": persona_dia,
        "dim_persona": dim_persona,
        "fact_demanda": demanda, "fact_real_persona_dia": real_pd, "fact_real_dia": real_dia,
        "dim_tasa_engaste": inp.tasas,
    })
    print(f"OK {out}")
    print(res[["escenario_id", "nombre", "nuevos_a_contratar", "producido_al_hito1", "cumple", "fecha_fin_8_8M",
               "costo_hora_por_millon", "asignados_necesarios_2027", "recomendado"]].to_string(index=False))


if __name__ == "__main__":
    main()
