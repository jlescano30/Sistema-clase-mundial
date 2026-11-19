"""El asistente responde cumplimiento con los mismos números del tablero (como_vamos), con o sin clave de IA."""
from scm import agente

TABLERO = {
    "hoy": "2026-11-18", "vivo": {"hora": "19/11 08:00"},
    "meta": {"total": 9_692_912, "entregado": 1_246_983, "falta": 8_445_929},
    "como_vamos": {
        "veredicto": {"cumple": False, "pct_pt": 0.45, "mensaje": "Llegaríamos a 4,359,220 de 9,692,912 de PT (45%).",
                      "acciones": [{"tipo": "personas", "quien": "RRHH", "que": "Sumar 57 engastadores"},
                                   {"tipo": "turnos", "quien": "Planta", "que": "Llenar el turno noche"}]},
        "proyeccion": [{"id": "pt", "nombre": "PT", "meta": 9_692_912, "hecho": 1_246_983, "ritmo": 101_342}],
        "capacidad": {"engastadores_hoy": 55, "engastadores_necesarios": 112, "supuestos": "44 máquinas"},
        "semanas": [{"ini": "2026-11-16", "fin": "2026-11-22", "completa": False,
                     "etapas": {"engaste": {"prom_lv": 103_188, "var_lv": -0.056}}, "engaste": {"und_engastador": 2004}}]},
    "areas": [{"id": "engaste", "nombre": "Engaste", "meta": 7_342_912, "hecho": 1_509_455, "ritmo": 106_466,
               "dias": [{"fecha": "2026-11-18", "hicimos": 89_017, "futuro": False},
                        {"fecha": "2026-11-20", "hicimos": None, "futuro": True}]}],
}


def test_sin_ia_cumplimiento_usa_el_tablero():
    t = agente.responder_sin_llm("¿Cómo vamos hoy y cuánto nos falta?", {"_tablero": TABLERO})
    assert "NO VAMOS A CUMPLIR" in t and "1,246,983 de 9,692,912 (13%)" in t and "Sumar 57 engastadores (RRHH)" in t


def test_herramienta_como_vamos_y_area():
    r = agente.ejecutar("como_vamos", {"area": "engaste"}, {"_tablero": TABLERO})
    assert r["entregado_pt"] == 1_246_983 and r["capacidad_engaste"]["engastadores_necesarios"] == 112
    assert "supuestos" not in r["capacidad_engaste"] and r["semanas"][0]["promedio_lun_vie"]["engaste"] == 103_188
    assert [f["fecha"] for f in r["area"]["dias"]] == ["2026-11-18"]  # sin días futuros
    assert agente.HERRAMIENTAS[0]["name"] == "como_vamos"


def test_sin_tablero_no_rompe():
    assert "error" in agente.resumen_tablero(None)
    assert agente.texto_como_vamos(None) is None


def test_alerta_diaria_roja_con_mexico_y_accion():
    from scm import alertas
    d = {**TABLERO, "meta": {**TABLERO["meta"], "componentes": [
        {"id": "mexico", "meta": 5_912_912, "vamos": 442_908, "pct": 442_908 / 5_912_912}]}}
    a = alertas.alerta(d)
    assert a["nivel"] == "ROJO" and "México 442,908 de 5,912,912 (7%)" in a["texto"]
    assert "Acción prioritaria: Sumar 57 engastadores (RRHH)" in a["texto"] and a["variables"][2] == "13%"
    assert alertas.alerta(None)["nivel"] == "SIN DATOS"


def test_alerta_no_sale_con_datos_de_respaldo():
    from scm import alertas
    assert alertas.alerta({**TABLERO, "vivo": {"ok": False}})["nivel"] == "SIN DATOS"
