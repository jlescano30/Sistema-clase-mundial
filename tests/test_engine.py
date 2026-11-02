"""Pruebas del motor con datos sinteticos (sin datos reales ni personales)."""
import datetime as dt

import pandas as pd
import pytest

from scm import engine


def inputs(n_engaste=10, maquinas=45):
    p = pd.DataFrame([
        ("fecha_inicio", "2026-11-03"), ("fecha_hito_1", "2026-11-09"), ("maquinas_engaste", maquinas),
        ("asistencia_esperada", 1.0), ("eficiencia_base", 1.0), ("und_hora_std_normal", 400),
        ("normal_mensual_2027", 0), ("normal_mensual_2028", 0), ("fecha_ingreso_nuevos", "2026-11-03"),
        ("pct_t1_horas_extra", 0.0), ("recargo_he", 0.25), ("recargo_domingo", 1.0), ("recargo_feriado", 1.0),
        ("horas_induccion_nuevo", 0), ("max_nuevos", 50), ("tolerancia_costo", 0.03), ("descanso_rotativo", 0),
    ], columns=["parametro", "valor"])
    turnos = pd.DataFrame([("T1", 9), ("HE", 3), ("T2", 9)], columns=["turno", "horas_efectivas"])
    esc = pd.DataFrame([("X", "test", "L-D", 1, 0, 1.0, 1.0, 1, 1)],
                       columns=["escenario_id", "nombre", "dias", "trabaja_feriados", "horas_extra", "eficiencia", "asistencia", "contratar", "activo"])
    mix = pd.DataFrame([("1A_2027-01-05", "M", "Nylon", "3-0", 100.0)], columns=["entrega", "marca", "familia", "calibre", "unidades"])
    tasas = pd.DataFrame([("Nylon", "3-0", 9.0)], columns=["familia", "calibre", "seg_por_unidad"])
    personal = pd.DataFrame({"cod_persona": [str(i) for i in range(n_engaste)], "nombre": "x", "proceso": "ENGASTE",
                             "turno": ["T1", "T2"] * (n_engaste // 2), "tipo": "ACTUAL", "fecha_ingreso": None,
                             "hace_horas_extra": 0, "eficiencia_hist": None})
    return engine.Inputs.from_tables({
        "cfg_parametros": p, "cfg_turnos": turnos, "cfg_escenarios": esc,
        "cal_feriados": pd.DataFrame({"fecha": ["2026-11-05"]}), "meta_entregas": pd.DataFrame(columns=["fecha_limite", "tipo", "entrega", "unidades"]),
        "mix_licitacion": mix, "tasa_engaste": tasas, "personal": personal,
        "curva_aprendizaje": pd.DataFrame({"semana": [1], "pct_de_eficiencia": [1.0]}),
    })


def test_hh_std_por_unidad():
    assert engine.hh_std_por_unidad(inputs(), "1A_2027-01-05") == pytest.approx(9 / 3600)


def test_laborable_respeta_dias_y_feriados():
    inp = inputs()
    esc = inp.escenarios.iloc[0].copy()
    dom = dt.date(2026, 11, 8)
    esc["dias"] = "L-S"
    assert not engine.laborable(dom, esc, inp.feriados)
    esc["dias"], esc["trabaja_feriados"] = "L-D", 0
    assert not engine.laborable(dt.date(2026, 11, 5), esc, inp.feriados)
    assert engine.laborable(dom, esc, inp.feriados)


def test_produccion_lineal_en_personas():
    inp = inputs(n_engaste=10)
    esc = inp.escenarios.iloc[0]
    s, _ = engine.simular(inp, esc, 0, dt.date(2026, 11, 3))
    # tasa fase 1 mezcla 5.5M licitacion (400 und/h) y 3.3M normal (400 und/h) -> 400 und/h; 10 personas x 9 h
    assert s.unidades.iloc[0] == pytest.approx(10 * 9 * 400, rel=1e-3)


def test_tope_de_maquinas():
    inp = inputs(n_engaste=20, maquinas=5)
    s, _ = engine.simular(inp, inp.escenarios.iloc[0], 0, dt.date(2026, 11, 3))
    assert s.unidades.iloc[0] == pytest.approx(10 * 9 * 400, rel=1e-3)  # solo 5 maquinas x 2 turnos producen


def test_descanso_rotativo_quita_un_septimo():
    inp = inputs(n_engaste=14)
    esc = inp.escenarios.iloc[0]
    sin, _ = engine.simular(inp, esc, 0, dt.date(2026, 11, 9))
    inp.p["descanso_rotativo"] = 1
    con, _ = engine.simular(inp, esc, 0, dt.date(2026, 11, 9))
    assert con.unidades.sum() == pytest.approx(sin.unidades.sum() * 6 / 7, rel=1e-6)


def test_resolver_encuentra_minimo():
    inp = inputs(n_engaste=2)
    esc = inp.escenarios.iloc[0]
    n, serie, ok = engine.resolver_escenario(inp, esc, meta=7 * 10 * 9 * 400)
    assert ok and serie.acumulado.iloc[-1] >= 7 * 10 * 9 * 400
    n_menos, s2, _ = engine.resolver_escenario(inp, esc, meta=7 * 10 * 9 * 400 - 1)
    assert n_menos <= n
