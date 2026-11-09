"""PCP en base de datos (scm.pcp_db + /api/pcp) con SQLite temporal y un Excel sintético (sin datos reales)."""
import datetime as dt

import openpyxl
import pytest

from scm import pcp_db

D = dt.date


@pytest.fixture
def eng(tmp_path):
    return pcp_db.init_db(f"sqlite:///{(tmp_path / 'pcp.db').as_posix()}", snapshot=False)


def test_catalogos_sembrados(eng):
    c = pcp_db.catalogos(eng)
    assert [x["codigo"] for x in c["canales"]] == ["CD", "EXP", "LIC", "SP", "VH"]
    assert {"ENGASTE", "PROBADO", "ENROLLADO", "ACONDICIONADO", "SELLADO", "ESTERILIZADO", "ETIQUETADO", "TROQUELADO",
            "ENCAJADO"} == {a["codigo"] for a in c["areas"]}
    assert {"DIA", "NOCHE", "T1", "T2", "T3"} <= {t["codigo"] for t in c["turnos"]}
    assert len(c["maquinas"]) == 42 and c["maquinas"][0]["codigo"] == "PREE-01"


def test_registrar_y_debimos_hicimos(eng):
    reg = pcp_db.registrar_area_dia
    reg({"fecha": D(2026, 11, 9), "turno_codigo": "DIA", "area_codigo": "ENGASTE", "debimos": 40_000, "hicimos": 36_000,
         "personas_presentes": 30, "causa_codigo": "PERSONAL"}, "lider1", eng)
    reg({"fecha": D(2026, 11, 9), "turno_codigo": "NOCHE", "area_codigo": "ENGASTE", "debimos": 20_000, "hicimos": 21_000,
         "personas_presentes": 10}, "lider2", eng)
    # consolidado del Excel del mismo día: no debe sumarse porque ya hay registro por turnos
    reg({"fecha": D(2026, 11, 9), "turno_codigo": "DIA24", "area_codigo": "ENGASTE", "debimos": 99_999, "hicimos": 1,
         "fuente": "EXCEL"}, "importacion_excel", eng)
    reg({"fecha": D(2026, 11, 9), "turno_codigo": "DIA24", "area_codigo": "ENCAJADO", "debimos": 0, "hicimos": 500,
         "fuente": "EXCEL"}, "importacion_excel", eng)

    r = {x["area_codigo"]: x for x in pcp_db.debimos_hicimos(desde=D(2026, 11, 9), hasta=D(2026, 11, 9), eng=eng)}
    e = r["ENGASTE"]
    assert (e["debimos"], e["hicimos"], e["brecha"]) == (60_000, 57_000, 3_000)
    assert e["eficiencia"] == pytest.approx(57_000 / 60_000)  # Σhicimos/Σdebimos, no promedio de eficiencias
    assert e["semaforo"] == "VERDE" and sorted(e["turnos"]) == ["DIA", "NOCHE"]
    assert e["causas"] == ["PERSONAL"] and e["und_persona"] == pytest.approx(57_000 / 40)
    assert r["ENCAJADO"]["semaforo"] == "SIN_META"
    assert len(pcp_db.debimos_hicimos("ENGASTE", eng=eng)) == 1

    # upsert: el mismo turno y área se actualiza, no se duplica
    reg({"fecha": D(2026, 11, 9), "turno_codigo": "DIA", "area_codigo": "ENGASTE", "debimos": 40_000, "hicimos": 30_000,
         "causa_codigo": "MAQUINA"}, "lider1", eng)
    filas = pcp_db.listar_registros(fecha=D(2026, 11, 9), area_codigo="ENGASTE", eng=eng)
    dia = [f for f in filas if f["turno_codigo"] == "DIA"]
    assert len(dia) == 1 and dia[0]["hicimos"] == 30_000 and dia[0]["eficiencia"] == pytest.approx(0.75)
    assert dia[0]["modificado_en"] is not None

    with pytest.raises(ValueError):  # brecha sin causa
        reg({"fecha": D(2026, 11, 10), "turno_codigo": "T1", "area_codigo": "SELLADO", "debimos": 10, "hicimos": 5}, "x", eng)


def test_debimos_sugerido_meta_y_programa(eng):
    pcp_db.registrar_meta_dia(D(2026, 11, 9), "ENGASTE", 80_000, eng=eng)
    s = pcp_db.debimos_sugerido(D(2026, 11, 9), "DIA", "ENGASTE", eng)
    assert s == {"debimos": 40_000, "fuente": "META_DIA", "base_dia": 80_000, "factor_turno": 0.5}
    assert pcp_db.debimos_sugerido(D(2026, 11, 9), "T2", "ENGASTE", eng)["debimos"] == round(80_000 / 3)
    pcp_db.registrar_programa([{"fecha": D(2026, 11, 9), "etapa_codigo": "ACONDICIONADO", "canal_codigo": "EXP", "cantidad": 6_000},
                               {"fecha": D(2026, 11, 9), "etapa_codigo": "ACONDICIONADO", "canal_codigo": "LIC", "cantidad": 3_000}],
                              eng=eng)
    s = pcp_db.debimos_sugerido(D(2026, 11, 9), "DIA24", "SELLADO", eng)  # sellado pertenece a la etapa acondicionado
    assert (s["debimos"], s["fuente"]) == (9_000, "PROGRAMA_DIA")
    assert pcp_db.debimos_sugerido(D(2026, 11, 9), "DIA", "ENCAJADO", eng)["fuente"] == "SIN_META"


def test_snapshot_0811_backlog_y_meta(tmp_path):
    eng = pcp_db.init_db(f"sqlite:///{(tmp_path / 'snap.db').as_posix()}", snapshot=True)
    b = pcp_db.backlog_ultimo(eng)
    assert b["foto"]["fecha_corte"] == "2026-11-08"
    et = {e["etapa_codigo"]: e for e in b["etapas"]}
    assert et["ENGASTE"]["suma_canales"] == et["ENGASTE"]["total_reportado"] == 558_660
    assert et["ENGASTE"]["stand_by"] == 49_032 and et["ENCAJADO"]["canales"]["VH"] == 240
    assert et["ACONDICIONADO"]["diferencia"] == 856_622 - 880_322  # queda visible para CONFIRMAR con PCP
    assert et["PT"]["total_reportado"] == 193_377
    est = {s["estado"]: s["total"] for s in b["estados"]}
    assert est["SIN_MP"] == 778_560 and est["TOTAL_PEDIDO"] == 2_907_840
    a = pcp_db.avance_meta(D(2026, 11, 1), eng)
    e = {x["etapa_codigo"]: x for x in a["etapas"]}
    assert a["meta"] == 1_650_000 and e["ENGASTE"]["producido"] == 72_942 + 97_852 + 99_591 + 103_783
    assert e["ENGASTE"]["falta_reportada_pcp"] == 187_354 and e["ENCAJADO"]["falta_reportada_pcp"] == 1_456_623
    # idempotente: volver a sembrar no duplica
    pcp_db.sembrar_snapshot_0811(eng)
    assert pcp_db.conteos(eng)["backlog_foto_detalle"] == 21


def _excel_sintetico(ruta):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "PROGRAMACIÓN"
    canales = ["Compra Directa", "Exportación", "Licitaciones", "Stock Permanente", "Venta Horizontal"]
    for col, n in zip("OPQRS", canales):
        ws[f"{col}4"] = n
    ws["J3"], ws["I4"], ws["J4"], ws["T4"], ws["U4"] = "Stand by", "ENGASTE", "Exportación", "TOTAL ENGASTE", 1_100
    ws["J5"] = 50
    for col, v in zip("OPQRS", [0, 800, 100, 200, 0]):
        ws[f"{col}5"] = v
    ws["I10"], ws["J10"], ws["T10"], ws["U10"] = "PT", 7, "INGRESO ALM. PT", 30
    for col, v in zip("OPQRS", [5, 20, 0, 5, 0]):
        ws[f"{col}10"] = v
    ws["J12"], ws["T12"], ws["U12"] = "SIN MP", "Total SIN MP", 900
    for col, v in zip("OPQRS", [100, 600, 0, 200, 0]):
        ws[f"{col}12"] = v
    # PRODUCCIÓN (fechas en X..AB) y meta de engaste
    dias = [dt.datetime(2026, 11, d) for d in (2, 3, 4)]
    for col, d in zip(["X", "Y", "Z"], dias):
        ws[f"{col}5"] = d
    ws["W6"], ws["X6"], ws["Y6"], ws["Z6"] = "ENGASTE", 900, 1_100, 0
    ws["W7"], ws["X7"], ws["Y7"] = "Num.personas", 10, 11
    ws["W9"], ws["X9"], ws["Y9"] = "ACONDICIONADO", 700, 800
    ws["W16"], ws["X16"], ws["Y16"], ws["Z16"] = "Meta engaste", 1_000, 1_000, 1_000
    ws["V19"], ws["W19"] = "Meta:", 1_650_000
    ws["V20"], ws["W20"] = "Falta engastar", 500_000
    ws["V27"], ws["W27"] = "Falta enrollar", 600_000
    # programa de engaste (fechas en O..Q, etapa en T)
    ws["T29"] = "ENGASTE"
    for col, d in zip("OPQ", dias):
        ws[f"{col}29"] = d
    filas = [("Compra Directa", [10, 0, 0]), ("Exportación", [500, 600, 700]), ("Total Programado", [510, 600, 700]),
             ("Horas programadas", [100.5, 120, 130]), ("Horas instaladas", [227.5, 227.5, 227.5]), ("Maquinas", [25, 25, 25]),
             ("ACIDOS", [200, 300, 400]), ("NO ABSORBIBLES", [310, 300, 300])]
    for i, (lbl, vals) in enumerate(filas, start=30):
        ws[f"I{i}"] = lbl
        for col, v in zip("OPQ", vals):
            ws[f"{col}{i}"] = v
    ws["W31"], ws["AE31"] = "DADO", "MÁX X DÍA"
    ws["W32"], ws["AE32"], ws["W33"], ws["AE33"] = 0.1, 640, 0.14, 1_080
    wb.save(ruta)


def test_importar_desde_excel_sintetico(eng, tmp_path):
    ruta = tmp_path / "UNIFICADO_sintetico.xlsx"
    _excel_sintetico(ruta)
    r = pcp_db.importar_desde_excel(ruta, fecha_corte="2026-11-04", eng=eng)
    assert r["meta"] == {"meta_mes": 1_650_000, "falta_engastar": 500_000, "falta_enrollar": 600_000}

    b = pcp_db.backlog_ultimo(eng)
    et = {e["etapa_codigo"]: e for e in b["etapas"]}
    assert et["ENGASTE"]["canales"] == {"CD": 0, "EXP": 800, "LIC": 100, "SP": 200, "VH": 0}
    assert et["ENGASTE"]["stand_by"] == 50 and et["ENGASTE"]["total_reportado"] == 1_100
    assert et["PT"]["suma_canales"] == 30
    assert {s["estado"]: s["total"] for s in b["estados"]} == {"SIN_MP": 900}

    dh = {(x["fecha"], x["area_codigo"]): x for x in pcp_db.debimos_hicimos(eng=eng)}
    e2 = dh[("2026-11-02", "ENGASTE")]
    assert (e2["debimos"], e2["hicimos"], e2["personas_presentes"]) == (1_000, 900, 10)  # debimos = meta engaste
    assert ("2026-11-04", "ENGASTE") not in dh  # producción 0 = no digitada, no se carga
    assert dh[("2026-11-02", "ACONDICIONADO")]["debimos"] == 0  # sin programa de acondicionado en el sintético

    p = pcp_db.programa(D(2026, 11, 2), D(2026, 11, 2), "ENGASTE", eng)
    tot = next(x for x in p if x["canal_codigo"] is None and x["familia_codigo"] is None)
    assert (tot["cantidad"], tot["horas_programadas"], tot["horas_instaladas"], tot["maquinas"]) == (510, 100.5, 227.5, 25)
    assert {x["canal_codigo"]: x["cantidad"] for x in p if x["canal_codigo"]} == {"CD": 10, "EXP": 500}
    assert {x["familia_codigo"]: x["cantidad"] for x in p if x["familia_codigo"]} == {"ACIDOS": 200, "NO_ABSORBIBLES": 310}
    dados = {d["dado"]: d["maximo_dia"] for d in pcp_db.catalogos(eng)["capacidad_dado"]}
    assert dados[0.1] == 640 and dados[0.14] == 1_080

    # reimportar no duplica
    antes = pcp_db.conteos(eng)
    pcp_db.importar_desde_excel(ruta, fecha_corte="2026-11-04", eng=eng)
    assert pcp_db.conteos(eng) == antes


def test_api_pcp(tmp_path, monkeypatch):
    monkeypatch.setenv("SCM_PCP_DB_URL", f"sqlite:///{(tmp_path / 'api.db').as_posix()}")
    monkeypatch.delenv("SCM_API_KEY", raising=False)
    from fastapi.testclient import TestClient
    import scm.api as api
    c = TestClient(api.app)
    base = {"fecha": "2026-11-07", "turno_codigo": "DIA", "area_codigo": "ENGASTE", "debimos": 100, "hicimos": 90}
    assert c.post("/api/pcp/registro", json=base).status_code == 422  # brecha sin causa
    assert c.post("/api/pcp/registro", json={**base, "area_codigo": "XX", "causa_codigo": "OTRO"}).status_code == 422
    ok = c.post("/api/pcp/registro", json={**base, "causa_codigo": "FALTA_MP"}, headers={"X-MS-CLIENT-PRINCIPAL-NAME": "lider@unilene.com"})
    assert ok.status_code == 201
    fila = c.get("/api/pcp/registro", params={"fecha": "2026-11-07"}).json()[0]
    assert fila["registrado_por"] == "lider@unilene.com" and fila["eficiencia"] == pytest.approx(0.9)
    dh = c.get("/api/pcp/debimos-hicimos", params={"desde": "2026-11-01", "hasta": "2026-11-08"}).json()
    assert dh[-1]["semaforo"] == "AMARILLO"
    assert c.post("/api/pcp/maquinas/estado", json={"fecha": "2026-11-08", "maquina_codigo": "PREE-03", "operativa": False}).status_code == 422
    assert c.post("/api/pcp/maquinas/estado", json={"fecha": "2026-11-08", "maquina_codigo": "PREE-03", "operativa": False,
                                                     "motivo": "Dado roto"}).status_code == 201
    m = {x["codigo"]: x for x in c.get("/api/pcp/maquinas", params={"fecha": "2026-11-08"}).json()}
    assert m["PREE-03"]["operativa_dia"] is False and m["PREE-03"]["registrado_hoy"]
    asi = {"fecha": "2026-11-07", "turno_codigo": "DIA", "area_codigo": "ACONDICIONADO", "asignados": 30, "asistieron": 28, "permiso": 1}
    assert c.post("/api/pcp/asistencia", json=asi).status_code == 201
    assert c.post("/api/pcp/asistencia", json={**asi, "asistieron": 31}).status_code == 422
    bk = {"fecha_corte": "2026-11-07", "detalle": [{"etapa_codigo": "ENGASTE", "canal_codigo": "EXP", "cantidad": 1000, "stand_by": 5}],
          "estados": [{"estado": "SIN_MP", "cantidad": 50}]}
    assert c.post("/api/pcp/backlog", json=bk).status_code == 201
    assert c.get("/api/pcp/backlog").json()["etapas"][0]["canales"]["EXP"] == 1000
    assert c.post("/api/pcp/programa", json=[{"fecha": "2026-11-09", "etapa_codigo": "ENGASTE", "canal_codigo": "EXP",
                                              "familia_codigo": "ACIDOS", "cantidad": 5}]).status_code == 422
    assert c.get("/pcp").status_code == 200
