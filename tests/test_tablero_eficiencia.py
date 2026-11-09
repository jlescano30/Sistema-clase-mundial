"""Eficiencia del tablero = medida DAX de Power BI (Σ cantidad / Σ esperada) con datos de producción."""
import datetime as dt

from scm import tablero

D1, D2 = dt.date(2026, 11, 2), dt.date(2026, 11, 3)


def _vivo_falso(desde, hasta, g):
    return {"ok": True, "hora": "", "error": None, "ester": {}, "pt_seg": {}, "asistencia": tablero.pd.DataFrame(),
            "real": {"ENGASTE": {D1: 85_001, D2: 109_454}, "ACONDICIONADO": {D1: 28_161}},
            "pres": {("ENGASTE", D1): 30, ("ENGASTE", D2): 38, ("ACONDICIONADO", D1): 9},
            "efic": {("ENGASTE", D1): (84_802, 99_768.0), ("ENGASTE", D2): (109_454, 129_378.0)}}


def test_eficiencia_es_la_de_power_bi(monkeypatch):
    monkeypatch.setattr(tablero, "_vivo", _vivo_falso)
    monkeypatch.setattr(tablero, "_foto_pcp", lambda: {})
    monkeypatch.setattr(tablero, "_registro_pcp", lambda d, h: tablero.pd.DataFrame())
    d = tablero.datos({})
    eng = next(a for a in d["areas"] if a["id"] == "engaste")
    dia = {f["fecha"]: f for f in eng["dias"]}
    assert abs(dia[str(D1)]["eficiencia"] - 84_802 / 99_768) < 1e-9  # no depende de personas ni de octubre
    assert abs(eng["eficiencia_acum"] - (84_802 + 109_454) / (99_768 + 129_378)) < 1e-9  # Σ/Σ, no promedio de %
    assert eng["eficiencia_meta"] == 0.65 and "LC_Engaste" in eng["eficiencia_fuente"]
    aco = next(a for a in d["areas"] if a["id"] == "acondicionado")
    assert all(f["eficiencia"] is None for f in aco["dias"])  # sin estándar en Power BI: no se inventa
    assert "no tiene medida" in aco["eficiencia_fuente"]
