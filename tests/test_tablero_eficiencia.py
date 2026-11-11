"""Eficiencia del tablero = medida DAX de Power BI (Σ cantidad / Σ esperada) con datos de producción."""
import datetime as dt

from scm import tablero

D1, D2 = dt.date(2026, 11, 2), dt.date(2026, 11, 3)


def _vivo_falso(desde, hasta, g):
    return {"ok": True, "hora": "", "error": None, "pt_seg": {}, "asistencia": tablero.pd.DataFrame(),
            "sub": {"ACONDICIONADO": {"Sellado (Satélite)": {D1: 54_289}, "Power BI": {D1: 28_161}}},
            "colas": {"SECADO": {"cantidad": 11_770, "contenedores": 39, "detalle": []}},
            "anomalias": ["Sellado 02/11: 1 registro(s) con merma de sobre mayor que su cantidad"],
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
    est = next(a for a in d["areas"] if a["id"] == "esterilizado")
    assert all(f["eficiencia"] is None for f in est["dias"])  # sin estándar en Power BI: no se inventa
    assert "no tiene medida" in est["eficiencia_fuente"]
    assert "LC_Acondicionado" in next(a for a in d["areas"] if a["id"] == "acondicionado")["eficiencia_fuente"]


def test_flujo_y_subprocesos(monkeypatch):
    monkeypatch.setattr(tablero, "_vivo", _vivo_falso)
    monkeypatch.setattr(tablero, "_foto_pcp", lambda: {})
    monkeypatch.setattr(tablero, "_registro_pcp", lambda d, h: tablero.pd.DataFrame())
    d = tablero.datos({})
    assert [a["id"] for a in d["areas"]] == ["engaste", "acondicionado", "esterilizado", "secado", "pt"]  # FlujoFabricacionSutura
    aco = next(a for a in d["areas"] if a["id"] == "acondicionado")
    dia = next(f for f in aco["dias"] if f["fecha"] == str(D1))
    assert dia["sub"] == {"Sellado (Satélite)": 54_289, "Power BI": 28_161}
    assert next(a for a in d["areas"] if a["id"] == "secado")["cola"]["contenedores"] == 39
    assert d["anomalias"]
