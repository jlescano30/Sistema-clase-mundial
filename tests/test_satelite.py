"""Satélite directo: SP + detalle -> produccion_real (sin red) y la corrida única de actualización."""
import datetime as dt

import pandas as pd

from scm import actualizar, satelite

D1 = dt.date(2026, 11, 5)


def _sp():
    return pd.DataFrame({"FechaEngaste": [D1, D1], "OrdenFabricacion": ["OF1 ", "OF2"], "NumeroDeParte": ["SDNN020", "SXPP030"],
                         "Cantidad": [500, 300], "Familia": ["Nylon", "Polipropileno"], "Calibre": ["020", "030"]})


def _det():
    return pd.DataFrame({"CodigoEngaste": [1, 2, 3], "OrdenFabricacion": ["OF1", "OF2", "OFX"], "FechaEngaste": [D1] * 3,
                         "FechaInicio": pd.to_datetime(["2026-11-05 08:00", "2026-11-06 02:00", "2026-11-05 09:00"]),
                         "FechaFin": pd.to_datetime(["2026-11-05 09:00", "2026-11-06 03:00", "2026-11-05 10:00"]),
                         "CodEngastador": [11, 12, 13], "CodMaquinaEngaste": ["PREE01", "PREE02", "PREE03"],
                         "CodProbador": [21, 22, 23], "CodMaquinaProbado": ["P1", "P2", "P3"], "Cantidad": [500, 300, 999],
                         "TipoProceso": ["P", "R", "P"]})


def test_detalle_cuadra_con_el_sp():
    pr = satelite.a_produccion_real(_sp(), _det())
    assert pr.Cantidad.sum() == 800  # OFX no está en el SP (sus INNER JOIN): queda fuera
    assert set(pr.Fecha) == {D1}  # la madrugada del 06/11 es del día de Satélite 05/11
    assert pr.loc[pr.OrdenFabricacion == "OF1", "CodSut"].iloc[0] == "SDNN020" and pr.Persona.isna().all()


def test_sin_select_usa_la_cifra_del_sp():
    pr = satelite.a_produccion_real(_sp(), None)
    assert pr.Cantidad.sum() == 800 and "HoraInicioProceso" not in pr


def test_actualizar_incluye_satelite(monkeypatch):
    monkeypatch.setattr(satelite, "configurado", lambda: True)
    monkeypatch.delenv("SCM_CLIENT_ID", raising=False)
    nombres = [n for n, *_ in actualizar.pasos(sin_sharepoint=True)]
    assert nombres[0].startswith("Ingesta") and "Gold" in nombres
    ing = actualizar.pasos(sin_sharepoint=True)[0][1]
    assert "--satelite" in ing


def test_maquina_normalizada():
    assert [satelite.maquina(x) for x in ["PREE11", "11", "023", "SN", None, "0", " PREE-03"]] ==         ["PREE-11", "PREE-11", "PREE-23", None, None, None, "PREE-03"]


def test_candado_impide_dos_corridas(tmp_path, monkeypatch):
    monkeypatch.setattr(actualizar, "CANDADO", tmp_path / ".lock")
    monkeypatch.setattr(actualizar, "ARCH_ESTADO", tmp_path / "estado.json")
    assert actualizar._tomar_candado() and not actualizar._tomar_candado()
    actualizar.ESTADO["corriendo"] = True
    actualizar._guardar_estado()
    assert actualizar.estado()["corriendo"]
    (tmp_path / ".lock").unlink()
    assert not actualizar.estado()["corriendo"]
