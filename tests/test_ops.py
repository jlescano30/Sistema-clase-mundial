"""ops en vivo: reglas puras y armado del SQL (sin red, sin credenciales)."""
import datetime as dt
import re

import pandas as pd
import pytest

from scm import ops


def test_cada_consulta_tiene_su_sql_con_parametros():
    for nombre, archivo in ops.CONSULTAS.items():
        assert (ops.DIR_SQL / archivo).exists(), archivo
        q = ops.sql(nombre)
        assert q.startswith("SET NOCOUNT ON;")
        assert "DECLARE @desde date = ?, @hasta date = ?;" in q
        assert q.count("?") == 2, f"{archivo}: solo deben quedar los 2 marcadores de @desde/@hasta"
        assert "2026-11-02" not in q.split("*/", 1)[-1].split("DECLARE", 1)[0]  # el ejemplo del bloque se reemplaza
        assert "@desde" in q and "@hasta" in q


def test_sql_es_solo_lectura():
    prohibido = re.compile(r"\b(INSERT|UPDATE|DELETE|MERGE|DROP|ALTER|TRUNCATE|CREATE|EXEC|GRANT)\b", re.I)
    for nombre in ops.CONSULTAS:
        cuerpo = re.sub(r"/\*.*?\*/|--[^\n]*", "", ops.sql(nombre), flags=re.S)  # sin comentarios
        assert not prohibido.search(cuerpo), f"{nombre} tiene una instrucción que no es de lectura"


def test_consultas_no_piden_nombres_de_personas():
    for nombre in ops.CONSULTAS:
        cuerpo = re.sub(r"/\*.*?\*/|--[^\n]*", "", ops.sql(nombre), flags=re.S)
        assert "NombreCompleto" not in cuerpo and "CLIENTENOMBRE" not in cuerpo.upper().replace(" ", ""), nombre


def test_consulta_desconocida():
    with pytest.raises(KeyError):
        ops.sql("no_existe")


@pytest.mark.parametrize("hora,esperado", [
    ("2026-11-05 07:00", "DIA"), ("2026-11-05 18:59", "DIA"), ("2026-11-05 19:00", "NOCHE"),
    ("2026-11-06 00:30", "NOCHE"), ("2026-11-06 06:59", "NOCHE"), ("2026-11-05 06:59", "NOCHE")])
def test_turno(hora, esperado):
    assert ops.turno(pd.Timestamp(hora)) == esperado


def test_dia_satelite_madrugada_es_del_dia_anterior():
    assert ops.dia_satelite(pd.Timestamp("2026-11-06 02:00")) == dt.date(2026, 11, 5)
    assert ops.dia_satelite(pd.Timestamp("2026-11-06 06:59")) == dt.date(2026, 11, 5)
    assert ops.dia_satelite(pd.Timestamp("2026-11-06 07:00")) == dt.date(2026, 11, 6)


@pytest.mark.parametrize("cod,esperado", [
    ("PREE11", "PREE-11"), ("11", "PREE-11"), ("023", "PREE-23"), ("PRE-3", "PREE-03"), ("pree-07", "PREE-07"),
    ("SN", None), ("PREP-01", None), ("PORT1", None), ("PORT02", None), ("", None), (None, None),
    ("PGEN-15", "PGEN-15"), ("24205", None), ("0", None)])
def test_maquina_normalizada(cod, esperado):
    assert ops.maquina(cod) == esperado


def test_sin_nombres_quita_columnas_de_nombres_y_deja_codigos():
    df = pd.DataFrame({"fecha": [1], "cod_engastador": ["11"], "nombre": ["X"], "nombre_engastador": ["Y"],
                       "Persona": ["Z"], "Engastador": ["W"], "engastadores": [3], "personas": [2]})
    out = ops.sin_nombres(df)
    assert list(out.columns) == ["fecha", "cod_engastador", "engastadores", "personas"]


def test_por_defecto_no_salen_nombres(monkeypatch):
    """consultar() con un cursor falso: aunque el SQL devolviera nombres, no salen por defecto."""
    filas = [(dt.date(2026, 11, 5), "DIA", "11", 500, 500, 625.0, "JUAN PEREZ")]

    class Cur:
        description = [("fecha",), ("turno",), ("cod_engastador",), ("cantidad",), ("cantidad_con_estandar",),
                       ("cantidad_esperada",), ("nombre",)]

        def execute(self, q, *p):
            assert p == (dt.date(2026, 11, 5), dt.date(2026, 11, 6))
            self.q = q

        def nextset(self):
            return False

        def fetchall(self):
            return filas

        def close(self):
            pass

    class Con:
        def cursor(self):
            return Cur()

    ops.limpiar_cache()
    df = ops.consultar("engaste_operarios", dt.date(2026, 11, 6), dt.date(2026, 11, 5), con=Con())  # rango invertido
    assert "nombre" not in df.columns and df.cod_engastador.tolist() == ["11"]
    assert not any("nombre" in c for c in ops.engaste_operarios(dt.date(2026, 11, 5), dt.date(2026, 11, 6), con=Con()).columns)


def test_cache_respeta_ttl(monkeypatch):
    llamadas = {"n": 0}

    def falso(cn, nombre, d1, d2):
        llamadas["n"] += 1
        return pd.DataFrame({"fecha": [d1], "cantidad": [1]})

    monkeypatch.setattr(ops, "_ejecutar", falso)
    monkeypatch.setenv("SCM_OPS_TTL", "60")
    ops.limpiar_cache()
    ops.consultar("engaste_corte_powerbi", "2026-11-05", con=object())
    ops.consultar("engaste_corte_powerbi", "2026-11-05", con=object())
    assert llamadas["n"] == 1
    monkeypatch.setenv("SCM_OPS_TTL", "0")
    ops.consultar("engaste_corte_powerbi", "2026-11-05", con=object())
    assert llamadas["n"] == 2


def test_sin_credenciales_error_claro(monkeypatch):
    monkeypatch.setattr(ops, "_cargar_env", lambda: None)
    for k in ("SCM_OPS_USER", "SCM_OPS_PASSWORD", "SCM_VIVO_USER", "SCM_VIVO_PASSWORD"):
        monkeypatch.delenv(k, raising=False)
    with pytest.raises(ops.OpsError, match="credenciales"):
        ops.conexion()


def test_resumen_tiempos_promedia_por_pedido():
    df = pd.DataFrame({"pedido": ["A", "A", "B"], "dias_pedido_activacion": [2, 4, 10],
                       "dias_activacion_loteo": [1, None, 3], "dias_loteo_entrega": [None, None, None],
                       "dias_pedido_entrega": [5, 5, 5]})
    r = ops.resumen_tiempos(df)
    assert r["dias_pedido_activacion"] == 7.0  # (máx A = 4, B = 10) / 2
    assert r["dias_loteo_entrega"] is None and r["pedidos"] == 2


def test_resumen_hoy_con_datos_sinteticos(monkeypatch):
    f = dt.date(2026, 11, 5)
    datos = {
        "engaste_dia_turno": pd.DataFrame({"fecha": [f, f], "turno": ["DIA", "NOCHE"], "cantidad": [800, 200],
                                           "engastadores": [8, 2], "cantidad_con_estandar": [800, 200],
                                           "cantidad_esperada": [1000.0, 250.0], "ultimo_registro": [pd.Timestamp("2026-11-06 05:00")] * 2}),
        "engaste_maquina": pd.DataFrame({"fecha": [f, f], "turno": ["DIA", "DIA"], "maquina": ["PREE-01", None],
                                         "cantidad": [900, 100], "minutos": [546, 60], "cantidad_con_estandar": [900, 100],
                                         "cantidad_esperada": [1000.0, 100.0]}),
        "merma_engaste": pd.DataFrame({"cantidad": [950], "merma": [50]}),
        "acondicionado_dia": pd.DataFrame({"fecha": [f], "fuente": ["RECORD_PRODUCCION"], "actividad": ["Enrollado"],
                                           "cantidad": [600], "merma": [0], "cantidad_neta": [600],
                                           "cantidad_con_estandar": [600], "cantidad_esperada": [1000.0]}),
        "asistencia_area": pd.DataFrame({"fecha": [f, f, f], "proceso_scm": ["ENGASTE", "PROBADO", "ACONDICIONADO"],
                                         "programados": [12, 3, 10], "asistio": [10, 2, 6], "injustificados": [2, 1, 3],
                                         "vacaciones": [0, 0, 1], "permisos": [0, 0, 0]}),
        "entregado_almacen": pd.DataFrame({"fecha": [f], "movimiento": ["ENTREGADA_ALMACEN"], "cantidad": [300]}),
        "pendiente_produccion": pd.DataFrame({"fecha": [f], "pendiente_al_cierre": [3_000_000]}),
    }
    monkeypatch.setattr(ops, "consultar", lambda nombre, *a, **k: datos[nombre].copy())
    r = ops.resumen_hoy(f, con=object())
    e = r["areas"]["ENGASTE"]
    assert e["hicimos"] == 1000 and e["por_turno"] == {"DIA": 800.0, "NOCHE": 200.0}
    assert e["personas_presentes"] == 12  # engaste + probado (como «Operarios en Engaste» de Capacidad PCP)
    assert e["eficiencia"] == pytest.approx(1000 / 1250)  # Σ/Σ, no promedio de turnos
    assert e["merma_pct"] == pytest.approx(0.05) and e["maquinas"] == 1
    assert e["uso_maquinas"] == pytest.approx(546 / 60 / 9.1)
    assert r["areas"]["ACONDICIONADO"]["eficiencia"] == pytest.approx(0.6)
    assert r["entregada_almacen"] == 300 and r["pendiente_produccion"] == 3_000_000
    texto = str(r)
    assert "nombre" not in texto.lower()


def test_decimales_pasan_a_float():
    from decimal import Decimal
    df = ops._decimales_a_float(pd.DataFrame({"a": [Decimal("1.5"), None], "b": ["x", "y"]}))
    assert df.a.dtype.kind == "f" and df.b.tolist() == ["x", "y"]
