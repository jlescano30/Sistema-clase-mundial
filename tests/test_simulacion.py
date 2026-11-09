"""Simulación diaria 02/11–05/01: reglas del cuadro de Producción, probado como tope y 3 turnos."""
import datetime as dt

from scm import simulacion as s

HOY = dt.date(2026, 11, 9)


def test_capacidad_dia_completo_141000():
    assert s.teorico_dia({"p1": 23, "p2": 17, "noche": 12}, 8) == 141_000


def test_cuadro_excel_sabado_6h_y_domingo_5h():
    # 6/11 del cuadro: 21 / 15 / 20 operarios -> 52,500 + 52,500 + 40,000
    assert s.teorico_dia({"p1": 21, "p2": 15, "noche": 20}, 8) == 145_000
    assert s.teorico_dia({"p1": 15, "p2": 10, "noche": 20}, 6) == 84_375
    assert round(s.teorico_dia({"p1": 10, "p2": 5, "noche": 20}, 5)) == 51_562


def test_feriados_no_se_trabajan_salvo_que_se_elija():
    f = s.simular("actual", HOY, necesario=8_000_000)
    assert f[f.fecha == dt.date(2026, 12, 8)].usado.iloc[0] == 0
    g = s.simular("actual", HOY, necesario=8_000_000, trabaja_feriados=True)
    assert g[g.fecha == dt.date(2026, 12, 8)].usado.iloc[0] > 0


def test_probado_limita_y_real_manda_hasta_ayer():
    f = s.simular("actual", HOY, real={dt.date(2026, 11, 2): 90_000}, ef=1.0)
    assert f[f.fecha == dt.date(2026, 11, 2)].usado.iloc[0] == 90_000
    lv = f[(f.fecha >= HOY) & (f.tipo == "lv")].iloc[0]
    assert lv.limita_probado and lv.usado == lv.capacidad_probado == 18 * s.UND_PROBADOR


def test_tres_turnos_supera_a_dos_turnos():
    a = s.simular("actual", HOY, ef=0.72, necesario=8_000_000)
    t = s.simular("tres_turnos", HOY, ef=0.72, necesario=8_000_000)
    assert t.acumulado.iloc[-1] > a.acumulado.iloc[-1]
    assert s.resumen(t, 8_000_000, HOY)["cumple"]


def test_eficiencia_real_ignora_dias_incompletos():
    real = {dt.date(2026, 11, 2): 100_000, dt.date(2026, 11, 3): 3_000}
    assert s.eficiencia_real(real, dt.date(2026, 11, 2), HOY) == round(100_000 / 141_000, 3)
