"""Ciclo de vida E2E (pedido → loteo → PCP → dispensado → … → PT) con datos sintéticos, sin red."""
import datetime as dt

import pandas as pd

from scm import ciclo_e2e, ops, wilson

HOY = dt.date(2026, 11, 24)


def _ciclo():
    base = {"tipo_venta": "EXP", "fecha_pedido": "2026-11-03", "fecha_requerida": "2026-11-15", "lineas_of": 1}
    filas = [
        # México: 2 líneas loteadas (una en PT completo, otra engastada a medias) y una sin lote
        dict(base, proyecto="MEX", pedido="PE1", linea=1, item="IT1", codsut="S1", pedida=1000, of_="PE0001-26", loteado=1000,
             programado=1000, disp_filas=5, engaste=1000, acondicionado=990, ensachetado=300, esterilizado=990, secado=0, cc=990, pt=985),
        dict(base, proyecto="MEX", pedido="PE1", linea=2, item="IT2", codsut="S2", pedida=2000, of_="PE0002-26", loteado=2000,
             programado=None, disp_filas=3, engaste=500, acondicionado=None, ensachetado=None, esterilizado=None, secado=None, cc=None, pt=None),
        dict(base, proyecto="MEX", pedido="PE2", linea=1, item="IT3", codsut="S3", pedida=500, of_=None),
        # Exportación: una OF loteada sin dispensar
        dict(base, proyecto="EXP", pedido="PE3", linea=1, item="IT4", codsut="S4", pedida=400, of_="PE0003-26", loteado=400),
        # Nacional: una OF dispensada y una línea sin lote
        dict(base, proyecto="NAC", tipo_venta="NOR", pedido="PE4", linea=1, item="IT5", codsut="S5", pedida=300, of_="21000001",
             loteado=300, disp_filas=2),
        dict(base, proyecto="NAC", tipo_venta="NOR", pedido="PE4", linea=2, item="IT6", codsut="S6", pedida=100, of_=None,
             fecha_requerida="2026-12-30"),
    ]
    return pd.DataFrame(filas)


def _claves():
    return pd.DataFrame([
        {"clave": "060.841.0001", "item": "IT1", "codsut": "S1", "descripcion": "x", "bloque": 1, "requerido": 1000, "pedido": 1000,
         "pedidos": 1, "lineas": 1, "loteado": 1000, "lotes": 1, "lineas_sin_lote": 0, "lineas_falta_mp": 0, "lineas_mp_completa": 0,
         "componentes_faltan": 0, "sim_solicitada": None, "sim_loteable": None, "sim_pendiente": None, "sim_estado": None,
         "sim_carga": None, "carga_rptmex": pd.Timestamp("2026-11-24 06:10")},
        {"clave": "060.841.0002", "item": "IT2", "codsut": "S2", "descripcion": "y", "bloque": 1, "requerido": 5000, "pedido": 2000,
         "pedidos": 1, "lineas": 1, "loteado": 2000, "lotes": 1, "lineas_sin_lote": 0, "lineas_falta_mp": 0, "lineas_mp_completa": 0,
         "componentes_faltan": 0, "sim_solicitada": 3000, "sim_loteable": 1000, "sim_pendiente": 2000, "sim_estado": "PARCIAL",
         "sim_carga": pd.Timestamp("2026-11-20 16:47"), "carga_rptmex": pd.Timestamp("2026-11-24 06:10")},
        {"clave": "060.841.0003", "item": "IT3", "codsut": "S3", "descripcion": "z", "bloque": 2, "requerido": 500, "pedido": 500,
         "pedidos": 1, "lineas": 1, "loteado": 0, "lotes": 0, "lineas_sin_lote": 1, "lineas_falta_mp": 1, "lineas_mp_completa": 0,
         "componentes_faltan": 1, "sim_solicitada": None, "sim_loteable": None, "sim_pendiente": None, "sim_estado": None,
         "sim_carga": None, "carga_rptmex": pd.Timestamp("2026-11-24 06:10")},
    ])


def _faltantes():
    return pd.DataFrame([
        {"origen": "PEDIDO", "referencia": "PE2", "linea": "1", "item": "IT3", "clave": "060.841.0003", "componente": "AG1",
         "componente_desc": "AGUJA X", "familia": "SUTURAS", "necesario": 900, "stock": 100, "deficit": 800, "diagnostico": "",
         "cantidad_pendiente": None, "stock_alterno": 0, "alterno": None, "oc_pendiente": 5000,
         "oc_llegada": pd.Timestamp("2026-12-10"), "oc_numero": "FOR1", "oc_vencida": 0},
        {"origen": "PEDIDO", "referencia": "PE2", "linea": "1", "item": "IT3", "clave": "060.841.0003", "componente": "CJ1",
         "componente_desc": "CAJA Y", "familia": "ENVASES", "necesario": 50, "stock": 0, "deficit": 50, "diagnostico": "",
         "cantidad_pendiente": None, "stock_alterno": 80, "alterno": "CJ2", "oc_pendiente": 0, "oc_llegada": None,
         "oc_numero": None, "oc_vencida": None},
    ])


def _c():
    return ciclo_e2e.construir(_ciclo(), _claves(), _faltantes(), HOY, dt.date(2026, 10, 1))


def test_consultas_registradas():
    for n in ("ciclo_pedido_of", "mexico_claves", "mexico_faltantes"):
        assert n in ops.CONSULTAS and "SET NOCOUNT ON" in ops.sql(n)


def test_embudo_por_proyecto():
    c = _c()
    assert c["ok"]
    pr = {p["id"]: {e["id"]: e for e in p["etapas"]} for p in c["proyectos"]}
    mx = pr["MEX"]
    assert mx["REQUERIDO"]["uds"] == 6500                      # requerido de las claves (RptMex_ClaveFinal)
    assert mx["PEDIDO"]["uds"] == 3500 and mx["PEDIDO"]["falta"] == 3000
    assert mx["LOTEADO"]["uds"] == 3000 and mx["LOTEADO"]["falta"] == 500 and mx["LOTEADO"]["ofs"] == 2
    # programado: la OF 2 no tiene programación en Satélite pero ya engastó → cuenta como programada
    assert mx["PROGRAMADO"]["uds"] == 3000 and mx["DISPENSADO"]["uds"] == 3000
    assert mx["ENGASTE"]["uds"] == 1500 and mx["ENGASTE"]["falta"] == 1500
    assert mx["PT"]["uds"] == 985 and mx["ENSACHETADO"]["falta"] is None
    assert "REQUERIDO" not in pr["TOT"] and pr["TOT"]["PEDIDO"]["uds"] == 4300
    assert pr["EXP"]["DISPENSADO"]["uds"] == 0 and pr["NAC"]["DISPENSADO"]["uds"] == 300


def test_donde_estan_las_of():
    c = _c()
    d = {p["id"]: {x["id"]: x["ofs"] for x in p["donde"]} for p in c["proyectos"]}
    assert d["MEX"]["PT"] == 1 and d["MEX"]["ENGASTE"] == 1      # 985 de 1000 = completo (≥ 98 %)
    assert d["EXP"]["LOTEADO"] == 1 and d["NAC"]["DISPENSADO"] == 1


def test_mexico_por_clave_y_causa():
    m = _c()["mexico"]
    assert m["requerido"] == 6500 and m["pendiente_lotear"] == 3500 and m["sin_pedido"] == 3000
    assert m["estados"] == {"Lote total": 1, "Lote parcial": 1, "Sin lote": 1}
    cl = {x["clave"]: x for x in m["lista"]}
    assert cl["060.841.0003"]["estado"] == "Sin lote" and cl["060.841.0003"]["alerta"] == "CRITICO"
    assert "AGUJA X" in cl["060.841.0003"]["causa"] and "FOR1" in cl["060.841.0003"]["causa"]
    assert "Falta cargar pedido de 3,000" in cl["060.841.0002"]["causa"] and "1,000 loteables" in cl["060.841.0002"]["causa"]
    assert cl["060.841.0001"]["pt"] == 985 and cl["060.841.0001"]["falta_pt"] == 15
    assert m["lista"][0]["clave"] == "060.841.0003"              # lo crítico primero


def test_situacion_de_faltantes_y_sin_lote():
    c = _c()
    s = {f["componente"]: f["situacion"] for f in c["faltantes"]}
    assert s["AG1"].startswith("Espera OC FOR1") and "10/12/2026" in s["AG1"]
    assert s["CJ1"].startswith("Cubrible con alterno CJ2")
    sl = {(x["pedido"], x["linea"]): x for x in c["sin_lote"]}
    assert "AGUJA X" in sl[("PE2", 1)]["causa"] and sl[("PE2", 1)]["vencida"]
    assert "Sin análisis de MP" in sl[("PE4", 2)]["causa"] and not sl[("PE4", 2)]["vencida"]


def test_excel_y_seguro():
    assert _c() and ciclo_e2e.excel(_c())[:2] == b"PK"          # .xlsx (zip)
    assert ciclo_e2e.construir_seguro(None)["ok"] is False


def test_wilson_ciclo_loteo_clave():
    d = {"hoy": "2026-11-24", "directorio": {"ciclo_e2e": _c()}}
    it = wilson.intencion
    assert it("clave 060.841.0003") == ("clave", "060.841.0003")
    assert it("¿cuánto falta lotear de México y por qué?") == ("loteo", "MEX")
    assert it("qué materia prima falta") == ("loteo", "MEX")
    assert it("ciclo de exportación") == ("ciclo", "EXP")
    assert it("resumen del flujo")[0] == "flujo"                 # el flujo diario sigue igual
    t, _, _ = wilson.responder("clave 0003", d)
    assert "060.841.0003" in t and "Sin lote" in t and "AGUJA X" in t
    t, _, _ = wilson.responder("cuanto falta lotear de mexico", d)
    assert "*3,500*" in t and "AGUJA X" in t and "1 parcial" in t
    t, _, _ = wilson.responder("ciclo de mexico", d)
    assert "Engastado: *1,500*" in t and "Almacén de PT: *985*" in t
    t, _, _ = wilson.responder("ciclo de mexico", {"hoy": "2026-11-24", "directorio": {}})
    assert "No tengo el ciclo" in t


def test_mp_v2_oc_pedidos_y_ofs():
    """Causa del sin lote para cualquier proyecto (query V2), OC que llegan por clave, pedidos y OF por etapa."""
    mp = {"ok": True, "lineas": {("PE4", 2): {"item": "IT6", "falta": 1}},
          "detalle": [{"pedido": "PE4", "linea": 2, "item": "IT6", "componente": "AG9", "componente_desc": "AGUJA Z",
                       "familia": "SUTURAS", "necesario": 100, "stock": 10}],
          "alternos": {}, "oc": {"AG9": [{"alterno": "AG9", "oc": "FOR9", "proveedor": "P", "pendiente": 500,
                                          "llegada": "2026-12-15"}]}, "archivos": [], "carga": "24/11 13:22"}
    oc = {"archivo": "x.xlsx", "por_clave": {"060.841.0003": [{"oc": "FOR7", "proveedor": "MANI", "mp": "AG1", "receta": "AG1",
                                                              "eta": "2026-12-12", "cantidad_mp": 900, "primera_mp": 900,
                                                              "habilita": 450}]}, "resumen": []}
    c = ciclo_e2e.construir(_ciclo(), _claves(), _faltantes(), HOY, dt.date(2026, 10, 1), torre={"mp": mp, "oc": oc})
    sl = {(x["pedido"], x["linea"]): x for x in c["sin_lote"]}
    assert sl[("PE4", 2)]["mp"] == "falta" and "Espera OC FOR9" in sl[("PE4", 2)]["causa"]
    lo = {x["id"]: x for x in c["loteo"]}
    assert lo["NAC"]["lineas_falta"] == 1 and lo["TOT"]["lineas_sin_lote"] == 2
    cl = {x["clave"]: x for x in c["mexico"]["lista"]}
    assert "OC FOR7" in cl["060.841.0003"]["causa"] and cl["060.841.0003"]["proxima_oc"] == "2026-12-12"
    pe = {x["pedido"]: x for x in c["pedidos"]}
    assert pe["PE1"]["lineas"] == 2 and pe["PE1"]["pt"] == 985 and pe["PE1"]["atrasado"]
    of = {x["of"]: x for x in c["ofs"]}
    assert of["PE0001-26"]["et"] == "PT" and of["PE0002-26"]["et"] == "ENGASTE" and of["PE0003-26"]["et"] == "LOTEADO"


def test_mp_desde_tablas_del_job(monkeypatch):
    """La Torre lee la última carga del job RptTorre_MP (consulta 29) con la misma forma que los Excel V2."""
    from scm import datos_torre
    assert "mp_torre" in ops.CONSULTAS
    filas = pd.DataFrame([
        {"tipo": "lineas", "fecha_carga": pd.Timestamp("2026-11-24 15:00"), "referenciaorigen": "PE4", "lineaorigen": 2,
         "itemorigen": "IT6", "falta": 1},
        {"tipo": "detalle", "fecha_carga": pd.Timestamp("2026-11-24 15:00"), "referenciaorigen": "PE4", "lineaorigen": 2,
         "itemorigen": "IT6", "itemcomponente": "AG9", "nombreitemcomponente": "AGUJA Z", "familiaitemcomponente": "SUTURAS",
         "cantidadnecesario": 100, "stockdisponible": 10, "tienemp": "N"},
        {"tipo": "oc", "fecha_carga": pd.Timestamp("2026-11-24 15:00"), "itemcomponente": "AG9", "itemalterno": "AG9",
         "numeroorden": "FOR9", "proveedor": "P", "pendienteoc": 500, "fechallegada": pd.Timestamp("2026-12-15")}])
    monkeypatch.setattr(ops, "configurado", lambda: True)
    monkeypatch.setattr(ops, "consultar", lambda nombre, d, h, *a, **k: filas)
    mp = datos_torre.mp_sql()
    assert mp["ok"] and mp["lineas"][("PE4", 2)]["falta"] == 1 and mp["oc"]["AG9"][0]["llegada"] == "2026-12-15"
    assert datos_torre.situacion_mp("AG9", 90, mp, HOY).startswith("Espera OC FOR9")
    monkeypatch.setattr(ops, "consultar", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("Invalid object name RptTorre_MP_Carga")))
    assert datos_torre.mp_sql()["ok"] is False                   # sin tablas: se usan los Excel
