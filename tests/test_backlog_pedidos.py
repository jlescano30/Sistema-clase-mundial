"""Backlog de pedidos en vivo (23_backlog_pedidos.sql -> tablero._backlog_pedidos), sin red."""
import datetime as dt

import pandas as pd

from scm import ops, tablero

HOY = dt.date(2026, 11, 20)


def _lineas():
    return pd.DataFrame([
        # pedido, estado, tipo_venta, segmento, cliente_id, fecha_pedido, fecha_requerida, item, OF, pedida, entregado_of
        ("PE1", "AP", "EXP", "EXPORTACION", 24326, "2026-11-02", "2026-11-20", "A", "OF1", 100, 150),   # México (cliente)
        ("PE2", "AP", "EXP", "EXPORTACION", 24326, "2026-11-05", "2026-11-20", "A", "OF1", 100, 150),   # misma OF: recibe 50
        ("PE3", "AP", "EXP", "EXPORTACION", 24326, "2026-11-06", "2026-11-20", "B", None, 70, 0),       # sin OF
        ("PE4", "AP", "EXP", "EXPORTACION", 999, "2026-10-01", "2026-10-15", "C", "OF4", 40, 10),       # exportación atrasada
        ("PE5", "AP", "NOR", "NACIONAL", 555, "2026-11-10", "2026-12-10", "D", "OF5", 30, 0),           # nacional diciembre
        ("PE6", "AP", "LIC", "LICITACIONES", 777, "2026-11-10", None, "E", "OF6", 20, 0),               # sin fecha
        ("PE7", "AP", "EXP", "EXPORTACION", 24326, "2026-10-14", "2026-10-21", "F", "OF7", 60, 60),     # México anterior, entregado
    ], columns=["pedido", "estado", "tipo_venta", "segmento", "cliente_id", "fecha_pedido", "fecha_requerida", "item",
                "orden_fabricacion", "pedida", "entregado_of"])


def _pt():
    return pd.DataFrame({"lote": ["OF1", "OF7", "OFX"], "cantidad": [150, 60, 25], "cliente_id": [24326, 24326, 24326],
                         "seg": ["LICITACION_MX"] * 3})


def test_consulta_registrada_y_sin_nombres():
    assert ops.CONSULTAS["backlog_pedidos"] == "23_backlog_pedidos.sql"
    assert "CLIENTENOMBRE" not in ops.sql("backlog_pedidos").split("*/", 1)[1].upper()


def test_backlog_reparte_entregado_y_clasifica():
    r = tablero._backlog_pedidos({"backlog_ped": _lineas(), "pt_lote": _pt()}, HOY, 1000)
    seg = {s["id"]: s for s in r["segmentos"]}
    # OF1 entregó 150: PE1 (más antiguo) 100, PE2 50 -> backlog México 0 + 50 + 70 (sin OF)
    assert seg["MEXICO"]["total"] == 120 and seg["MEXICO"]["sin_of"] == 70 and seg["MEXICO"]["mes"] == 120
    assert seg["EXPORTACION"]["atrasado"] == 30
    assert seg["NACIONAL"]["siguientes"] == 30
    assert seg["LICITACIONES"]["sin_fecha"] == 20
    assert seg["TOTAL"]["total"] == 120 + 30 + 30 + 20
    assert sum(p["backlog"] for p in r["pedidos"]) == seg["TOTAL"]["total"]
    assert r["pedidos"][0]["tramo"] == "atrasado"


def test_validacion_mexico():
    m = tablero._backlog_pedidos({"backlog_ped": _lineas(), "pt_lote": _pt()}, HOY, 1000)["mexico"]
    assert m["pedidos_1a"] == 3 and m["pedida_1a"] == 270 and m["entregado_1a"] == 150 and m["backlog_1a"] == 120
    assert m["falta_cargar"] == 730 and m["lineas_sin_of_1a"] == 1
    assert m["pt_torre"] == {"total": 235, "pedidos_1a": 150, "otros_pedidos": 60, "sin_pedido": 25, "of_sin_pedido": 1}
    assert [x["mes"] for x in m["por_mes"]] == ["2026-10", "2026-11"]


def test_sin_datos_no_rompe():
    assert tablero._backlog_pedidos({}, HOY)["ok"] is False
