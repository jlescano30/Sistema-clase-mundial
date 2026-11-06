"""Capacidad de engaste por turno: clasificación día/noche y agregado por turno (sin red)."""
import datetime as dt

import pandas as pd

from scm import capacidad

D1 = dt.date(2026, 11, 3)


def test_turno_por_hora():
    h = pd.Series(["2026-11-03 07:10", "2026-11-03 17:40", "2026-11-03 19:00", "2026-11-03 02:30", None])
    assert capacidad.turno(h).tolist() == ["DIA", "DIA", "NOCHE", "NOCHE", "SIN_HORA"]


def test_construir_por_turno():
    p = pd.DataFrame({"Fecha": [D1] * 4, "OrdenFabricacion": ["MX1", "RG1", "RG1", "RG2"], "Cantidad": [100, 200, 50, 70],
                      "Maquina": ["M1", "M2", "M2", "M3"], "CodPersona": ["a", "b", "b", "c"], "CantidadEsperada": [1, 1, 1, 1],
                      "HoraInicioProceso": ["2026-11-03 08:00", "2026-11-03 09:00", "2026-11-03 20:00", "2026-11-03 01:00"]})  # 01:00 = turno noche (día de Satélite 07:00–06:59)
    t = {"produccion_real": p, "plan_pcp_of": pd.DataFrame({"orden_fabricacion": ["MX1"], "canal": ["Exportación"],
                                                              "licitacion_mexico": [True]})}
    r = capacidad.construir(t, D1)["fact_engaste_turno_dia"]
    g = r.groupby("turno").agg(c=("cantidad", "sum"), m=("maquinas", "first"))
    assert g.loc["DIA", "c"] == 300 and g.loc["DIA", "m"] == 2 and g.loc["NOCHE", "c"] == 120 and g.loc["NOCHE", "m"] == 2
    assert r[r.segmento == "LICITACION_MX"].cantidad.sum() == 100
