"""Directorio en vivo (tablero._directorio) y consulta 24 (engaste por planta y turno), sin red."""
import datetime as dt

import pandas as pd

from scm import ops, parte, tablero

HOY = parte.INICIO + dt.timedelta(days=2)
D0, D1 = parte.INICIO, parte.INICIO + dt.timedelta(days=1)


def test_consulta_24_registrada_y_sin_nombres():
    assert ops.CONSULTAS["engaste_planta_turno"] == "24_engaste_planta_turno.sql"
    cuerpo = ops.sql("engaste_planta_turno").split("*/", 1)[1].upper()
    assert "NOMBRECOMPLETO" not in cuerpo and "CLIENTENOMBRE" not in cuerpo
    assert "ESTERILIZACION" in ops.sql("asistencia_area")


def test_grupo_personal():
    g = tablero._grupo_personal
    assert g(4, "ENGASTE - NAPO 450 - 2 PISO") == "P1_T1"
    assert g(4, "ENGASTE - NAPO 476 - 2 PISO") == "P2_T1"
    assert g(4, "ENGASTE - NAPO 450 NOCHE") == "T2"
    assert g(4, "PROBADO NAPO 450 NOCHE") == "probado"
    assert g(4, "ESPECIALIDAD - TURNO 1") == "P1_T1"
    assert g(21, "MILIA") == "otros"
    assert g(23, "CENTRAL ESTERILIZACIÓN") == "T1"


def _areas():
    def dias(vals):
        return [{"fecha": str(D0 + dt.timedelta(days=i)), "hicimos": v, "debimos": 100} for i, v in enumerate(vals)]
    return [{"id": "engaste", "meta": 1000, "dias": dias([90, 120, None])},
            {"id": "pt", "meta": 2000, "dias": dias([50, 60, None])}]


def _viv():
    ep = pd.DataFrame([(D0, "P1_T1", 60, 10, 12), (D0, "T2", 30, 5, 6), (D1, "P1_T1", 70, 11, 13), (D1, "P2_T1", 50, 8, 9)],
                      columns=["fecha", "grupo", "cantidad", "engastadores", "maquinas"])
    et = pd.DataFrame({"f": [D0, D0, D1], "cantidad": [60, 30, 120]})
    asi = pd.DataFrame([(D0, 4, "ENGASTE - NAPO 450 - 2 PISO", 12, 11), (D0, 4, "PROBADO NAPO 450 - 2 PISO", 5, 4),
                        (D0, 4, "ENGASTE - NAPO 450 NOCHE", 6, 5), (D0, 7, "SUTURAS - ENCAJADO NAPO 476-4 PISO", 9, 8)],
                       columns=["f", "id_centro_proceso", "area", "programados", "asistio"])
    return {"engaste_pt": ep, "engaste_turno": et, "asistencia": asi, "esteril": pd.DataFrame(), "secado_df": pd.DataFrame()}


def test_directorio_cuadra_y_reparte(monkeypatch):
    from scm import metas, proceso_productivo
    monkeypatch.setattr(proceso_productivo, "obtener", lambda hoy=None: {"archivos": []})
    monkeypatch.setattr(metas, "plan_diario", lambda c: {"procesos": [], "fuente": "x"})
    comp = [{"id": "mexico", "vamos": 110}, {"id": "imprevistos", "vamos": 0}]
    r = tablero._directorio(_areas(), _viv(), HOY, comp)
    c = {x["control"].split(":")[0]: x for x in r["cuadre"]}
    assert c["Engaste"]["ok"] and c["Engaste"]["satelite"] == 210
    assert c["PT"]["ok"] and c["PT"]["satelite"] == 110
    d0 = r["dias"][0]
    assert d0["engaste"]["P1_T1"] == {"cantidad": 60.0, "engastadores": 10, "maquinas": 12, "asistieron": 11}
    assert d0["engaste"]["probadores"] == 4
    assert d0["etapas"]["engaste"]["personas"] == 16          # sin probadores
    assert d0["etapas"]["pt"]["grupos"] == {"P2_T1": 8}
    assert d0["maquinas"]["T1"]["usadas"] == 12 and d0["maquinas"]["T2"]["usadas"] == 6
    assert d0["etapas"]["engaste"]["pct"] == 0.9               # sin simulador: plan = debimos de la Torre
    assert r["dias"][-1]["en_curso"] and len(r["dias"]) == 3
    t = {x["id"]: x for x in r["totales"]}
    assert t["engaste"]["hecho"] == 210 and t["engaste"]["plan"] == 200


def test_directorio_seguro_no_rompe(monkeypatch):
    from scm import metas, proceso_productivo as pp
    monkeypatch.setattr(pp, "obtener", lambda *a, **k: {"archivos": []})      # sin SharePoint ni Excel reales (tardaba 2+ min)
    monkeypatch.setattr(pp, "carpeta", lambda *a, **k: None)
    monkeypatch.setattr(metas, "plan_diario", lambda *a, **k: {"procesos": [], "fuente": "sintético"})
    r = tablero._directorio_seguro([], {}, HOY, [])
    assert "dias" in r


def test_xl_serie_elige_columna():
    arch = [{"orden": "07", "series": [], "columnas": {
        "Dias|numero de trabadores enrollado/ dia": {D0: 97.0},
        "Dias|trabadores enrollado noche": {D0: 9.0}}}]
    assert tablero._xl_serie(arch, "07", "dias", ["trabadores enrollado/"], []) == {D0: 97.0}
    assert tablero._xl_serie(arch, "07", "dias", ["trabadores enrollado noche"], []) == {D0: 9.0}
    assert tablero._xl_serie(arch, "99", "dias", ["x"], []) == {}


def test_grafana_misma_regla_que_la_torre():
    from pathlib import Path
    s = (Path(__file__).resolve().parents[1] / "sql" / "grafana" / "engaste_por_personal.sql").read_text(encoding="utf-8")
    cuerpo = s.split("*/", 1)[1]
    assert "FechaEngaste" not in cuerpo and "<> 'E'" not in cuerpo and "!='E'" not in cuerpo
    assert cuerpo.count("DATEADD(HOUR, -7, GETDATE())") >= 5 and "TipoProceso = 'P'" in cuerpo
    assert "und_h IS NOT NULL THEN Cantidad" in cuerpo   # eficiencia: solo unidades con estándar
