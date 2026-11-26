"""Excel de «Proceso productivo» (SharePoint): real vs plan y cruce con el sistema. Datos sintéticos."""
import datetime as dt

import openpyxl
import pytest

from scm import proceso_productivo as pp
from scm import tablero

HOY = dt.date(2026, 11, 11)


def _dias(ws, encabezado, filas, fila_h=5):
    """Hoja «Dias» con el encabezado partido en 2 filas, como los Excel reales."""
    for c, (a, b) in enumerate(encabezado, 1):
        ws.cell(fila_h, c, a)
        ws.cell(fila_h + 1, c, b)
    for i, fila in enumerate(filas):
        for c, v in enumerate(fila, 1):
            ws.cell(fila_h + 2 + i, c, v)


@pytest.fixture
def carpeta(tmp_path):
    enc = [("Fecha", ""), ("dia de", "semana"), ("Status", ""), ("peso de", "operacion"), ("cantidad", "de engaste"),
           ("numero de", "trabajadores total")]
    wb = openpyxl.Workbook()
    wb.active.title = "General"
    _dias(wb.create_sheet("Dias"), enc, [
        (dt.datetime(2026, 11, 2), "lun", "cerrado", "no aplica", 85_935, 30),
        (dt.datetime(2026, 11, 3), "mar", "cerrado", "no aplica", 105_977, 31),
        (dt.datetime(2026, 11, 10), "mar", "cerrado", "no aplica", 103_299, 42),
        (dt.datetime(2026, 11, 11), "mié", "visita del papa", 0.8, 91_800, None),   # plan tecleado: no es real
        (dt.datetime(2026, 11, 12), "jue", "", 1, "=G12*8.5", None)])               # plan por fórmula
    wb.save(tmp_path / "05.Engaste N.xlsx")

    enc_e = [("Fecha", ""), ("día de", "semana"), ("observaciones", "1"), ("peso de", "operación"),
             ("cantidad de", "esterilizado proyecto")]
    wb = openpyxl.Workbook()
    _dias(wb.create_sheet("Dias"), enc_e, [
        (dt.datetime(2026, 11, 8), "dom", "ya se fabrico", "no aplica", 24_263),
        (dt.datetime(2026, 11, 9), "lun", "", 1, 99_370),        # sin marca pero tecleado antes de hoy: real
        (dt.datetime(2026, 11, 11), "mié", "", 1, 12_753)])      # hoy: aún no es real
    wb.save(tmp_path / "12.Esterilización.xlsx")

    enc_s = [("Fecha", ""), ("dia de", "semana"), ("observaciones", "1"), ("peso de", "operacion"), ("cantidad", "de ensobrado")]
    wb = openpyxl.Workbook()
    _dias(wb.create_sheet("Dias"), enc_s, [(dt.datetime(2026, 11, d), "", "ya se fabrico", "no aplica", v)
                                           for d, v in ((2, 31_744), (3, 20_996), (4, 24_312))])
    wb.save(tmp_path / "08.Ensobrado.xlsx")
    wb = openpyxl.Workbook()
    wb.save(tmp_path / "~$05.Engaste N.xlsx")  # archivo de bloqueo de Excel: se ignora
    return tmp_path


def test_real_es_lo_marcado_cerrado_y_el_plan_no(carpeta):
    arch = {a["archivo"]: a for a in pp.leer(carpeta, HOY)}
    assert "~$05.Engaste N.xlsx" not in arch
    s = arch["05.Engaste N.xlsx"]["series"][0]
    assert s["sistema"] == "engaste" and s["etiqueta"] == "Engaste"
    reales = {f: v for f, (v, r) in s["dias"].items() if r}
    assert reales == {dt.date(2026, 11, 2): 85_935, dt.date(2026, 11, 3): 105_977, dt.date(2026, 11, 10): 103_299}
    assert s["dias"][HOY] == (91_800, False)
    assert s["trabajadores"][dt.date(2026, 11, 10)] == 42


def test_esterilizacion_cuenta_lo_tecleado_hasta_ayer(carpeta):
    s = next(a for a in pp.leer(carpeta, HOY) if a["orden"] == "12")["series"][0]
    assert s["sistema"] == "esterilizado"
    assert s["dias"][dt.date(2026, 11, 9)] == (99_370, True) and s["dias"][HOY] == (12_753, False)


def test_cruce_con_sistema(carpeta):
    sistema = {"engaste": {dt.date(2026, 11, 2): 85_935, dt.date(2026, 11, 3): 105_977, dt.date(2026, 11, 10): 108_452},
               "esterilizado": {dt.date(2026, 11, 8): 24_263, dt.date(2026, 11, 9): 99_370},
               "caja_final": {dt.date(2026, 11, 2): 31_744, dt.date(2026, 11, 3): 20_996, dt.date(2026, 11, 4): 24_312}}
    f = {r["archivo"]: r for r in pp.cruce(pp.leer(carpeta, HOY), sistema, HOY)}
    eng = f["05.Engaste N.xlsx"]
    assert eng["ultimo_fecha"] == "2026-11-10" and eng["estado"] == "DIFIERE"   # 103 299 vs 108 452 (-4.8 %)
    assert eng["acum_comun_excel"] == 85_935 + 105_977 + 103_299 and eng["plan_hoy"] == 91_800
    assert f["12.Esterilización.xlsx"]["estado"] == "CUADRA"
    assert f["08.Ensobrado.xlsx"]["estado"] == "COPIA"                            # copió la caja final del PCP
    assert [r["orden"] for r in pp.cruce(pp.leer(carpeta, HOY), sistema, HOY)] == ["05", "08", "12"]  # orden del flujo


def test_sin_credenciales_no_falla(monkeypatch, tmp_path):
    monkeypatch.setenv("SCM_PROCESO_DIR", str(tmp_path / "no_existe"))
    monkeypatch.delenv("SCM_SP_PROCESO_URL", raising=False)
    monkeypatch.setattr(pp, "_ESTADO", {"hasta": 0.0, "resultado": None, "sync": None})
    monkeypatch.setattr("scm.sharepoint._cargar_env", lambda: None)
    r = pp.obtener(HOY)
    assert r["archivos"] == [] and not r["sync"]["ok"] and "SCM_SP_PROCESO_URL" in r["sync"]["error"]


def test_tablero_incluye_seguimiento(monkeypatch, carpeta):
    from test_tablero_eficiencia import _vivo_falso
    monkeypatch.setattr(tablero, "_vivo", _vivo_falso)
    monkeypatch.setattr(tablero, "_foto_pcp", lambda: {})
    monkeypatch.setattr(tablero, "_registro_pcp", lambda d, h: tablero.pd.DataFrame())
    monkeypatch.setattr(pp, "obtener", lambda hoy=None: {"archivos": pp.leer(carpeta, HOY), "carpeta": str(carpeta),
                                                         "sync": {"ok": False, "error": "sin Graph"}})
    d = tablero.datos({})
    seg = d["seguimiento"]
    assert seg["archivos"] == 3 and {r["archivo"] for r in seg["filas"]} >= {"05.Engaste N.xlsx", "12.Esterilización.xlsx"}


def test_metas_y_mexico_por_cliente(tmp_path):
    from scm import metas
    m = metas.metas(tmp_path)  # sin 01.Original: valores confirmados al 13/11
    assert m["total"] == 9_692_912 and [c["meta"] for c in m["componentes"]] == [5_912_912, 575_000, 1_243_000, 599_000, 1_013_000, 350_000]
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "General"
    for fila in [("Resumen",), ("Mexico", 6_000_000), ("Nov Nacional", 575_000), ("Nov Exportaciones", 1_243_000),
                 ("Dic Nacional", 599_000), ("Dic Exportaciones", 1_013_000), ("Imprevistos + oportunidades", 350_000),
                 ("Gran total", 9_780_000)]:
        ws.append(list(fila))
    wb.save(tmp_path / "01.Original.xlsx")
    m = metas.metas(tmp_path)
    assert m["componentes"][0]["meta"] == 6_000_000 and m["total"] == 9_780_000 and "01.Original" in m["fuente"]
    df = tablero.pd.DataFrame({"seg": ["LICITACION_MX", "SIN_OF_EN_PCP", "SIN_OF_EN_PCP", "NACIONAL"], "cliente_id": [7, 7, 8, 7]})
    assert list(tablero._mexico_por_cliente(df, "seg")) == ["LICITACION_MX", "LICITACION_MX", "SIN_OF_EN_PCP", "NACIONAL"]


def test_engaste_hora_y_ciclo():
    eh = tablero.pd.DataFrame([
        {"fecha": "2026-11-13", "hora": 7, "grupo": "T1_NAPO_450", "cantidad": 563, "maquinas": 3, "engastadores": 3, "registros": 2},
        {"fecha": "2026-11-13", "hora": 7, "grupo": "T1_NAPO_476", "cantidad": 814, "maquinas": 2, "engastadores": 2, "registros": 2},
        {"fecha": "2026-11-13", "hora": None, "grupo": "T1_NAPO_450", "cantidad": 563, "maquinas": 3, "engastadores": 3, "registros": 2}])
    asi = tablero.pd.DataFrame([{"f": HOY, "id_centro_proceso": 4, "area": "ENGASTE - NAPO 450 - 2 PISO", "programados": 24, "asistio": 19,
                                 "falto": 5, "vacaciones": 0, "permisos": 0, "injustificados": 5}])
    r = tablero._engaste_hora({"engaste_hora": eh, "asistencia": asi}, HOY)
    d = r["dias"]["2026-11-13"]
    assert d["horas"][0]["real"] == {"T1_NAPO_450": 563, "T1_NAPO_476": 814} and d["dia"]["T1_NAPO_450"]["maquinas"] == 3
    assert r["personas"][0]["grupo"] == "Planta 1 · Napo 450" and r["personas"][0]["asistio"] == 19
    p = r["parametros"]  # simulador: todas las máquinas (25 + 19) × 9 h = 127 270 («Capacidad Total»)
    cap = 9 * ((p["p1_total"] - p["p1_inoperativas"]) * p["und_dia_redondo"] + (p["p2_total"] - p["p2_inoperativas"]) * p["und_dia_cuadrado"]) / p["horas_efectivas"]
    assert abs(cap - 127_270) < 10
    cv = tablero.pd.DataFrame([
        {"orden_fabricacion": "A1", "item": "X", "plan_of": 1000, "cliente_id": 1, "programado": None, "fecha_programada": None,
         "fecha_dispensado": "2026-11-05", "engastado": 1000, "fecha_ult_engaste": None, "acondicionado": 600, "esterilizado": 500,
         "fecha_ult_acond": None, "secado": 0, "en_cc": 0, "pt": 0, "fecha_ult_pt": None},
        {"orden_fabricacion": "B2", "item": "Y", "plan_of": 500, "cliente_id": 2, "programado": None, "fecha_programada": None,
         "fecha_dispensado": None, "engastado": 0, "fecha_ult_engaste": None, "acondicionado": 0, "esterilizado": 0,
         "fecha_ult_acond": None, "secado": 0, "en_cc": 0, "pt": 0, "fecha_ult_pt": None},
        {"orden_fabricacion": "C3", "item": "Z", "plan_of": 100, "cliente_id": 2, "programado": None, "fecha_programada": None,
         "fecha_dispensado": "2026-10-01", "engastado": 100, "fecha_ult_engaste": None, "acondicionado": 100, "esterilizado": 100,
         "fecha_ult_acond": None, "secado": 0, "en_cc": 0, "pt": 100, "fecha_ult_pt": None}])   # C3 ya entregó: no cuenta
    c = tablero._ciclo({"ciclo": cv}, {})
    t = c["segmentos"][0]
    assert t["ofs"] == 2 and t["plan"] == 1500 and t["por_dispensar"] == 500 and t["por_acondicionar"] == 400
    assert t["por_esterilizar"] == 100 and t["por_entregar"] == 500 and t["por_etapa"] == {"Esterilizado / secado": 1, "Programada": 1}


def test_copias_entre_excel(tmp_path):
    enc = [("Fecha", ""), ("dia de", "semana"), ("observaciones", "1"), ("peso de", "operacion")]
    filas = [(dt.datetime(2026, 11, d), "", "ya se fabrico", "no aplica") for d in (2, 3, 4)]
    caja, eng = (31_744, 20_996, 24_312), (86_134, 105_977, 115_070)
    for nombre, cols in (("01.Original.xlsx", [("cantidad de", "entrega listo en caja final", caja), ("cantidad", "de engaste", eng)]),
                         ("03.Dispensación.xlsx", [("cantidad de", "entrega listo en caja final", caja), ("cantidad", "de engaste", eng)]),
                         ("06.Engaste Ch.xlsx", [("cantidad", "de engaste", eng)]),
                         ("08.Ensobrado.xlsx", [("cantidad", "de ensobrado", caja)]),
                         ("09.Sobre Neumatico.xlsx", [("cantidad", "de ensachetado", (32_000, 30_000, 31_000))])):
        wb = openpyxl.Workbook()
        _dias(wb.create_sheet("Dias"), enc + [(a, b) for a, b, _ in cols],
              [f + tuple(v[i] for _, _, v in cols) for i, f in enumerate(filas)])
        wb.save(tmp_path / nombre)
    f = {(r["archivo"], r["etiqueta"]): r for r in pp.cruce(pp.leer(tmp_path, HOY), {}, HOY)}
    assert f[("06.Engaste Ch.xlsx", "Engaste total")]["estado"] != "COPIA"           # dueño: cruza con el sistema
    assert f[("01.Original.xlsx", "Engaste")]["estado"] == "COPIA" and "06.Engaste Ch" in f[("01.Original.xlsx", "Engaste")]["nota"]
    assert f[("08.Ensobrado.xlsx", "Ensobrado")]["estado"] == "COPIA"               # pegó la caja final de la plantilla
    assert f[("03.Dispensación.xlsx", "Entrega listo en caja final")]["estado"] == "COPIA"
    assert f[("09.Sobre Neumatico.xlsx", "Ensachetado")]["estado"] == "SOLO_EXCEL"   # dato propio


def test_plan_por_peso_del_dia_cuadra_con_la_meta():
    """Debimos = meta por peso (lun–vie 1, sáb 0.25, dom 0.20; el Excel manda); hecho + lo que queda = meta."""
    import datetime as dt
    from scm import tablero
    D = dt.date
    assert tablero._peso(D(2026, 11, 14), {}) == 0.25 and tablero._peso(D(2026, 11, 15), {}) == 0.20
    assert tablero._peso(D(2026, 11, 17), {}) == 1.0 and tablero._peso(D(2026, 11, 16), {D(2026, 11, 16): 0.75}) == 0.75
    real = {D(2026, 11, 2): 100_000, D(2026, 11, 7): 20_000, D(2026, 11, 9): 90_000}
    pl = tablero._plan(1_000_000, real, D(2026, 11, 2), D(2026, 11, 29), D(2026, 11, 10), {})
    assert pl["hecho"] == 210_000 and pl["falta"] == 790_000
    assert abs(sum(pl["debimos"][d] for d in pl["futuro"]) - 790_000) < 1e-6
    lun, sab = pl["debimos"][D(2026, 11, 16)], pl["debimos"][D(2026, 11, 21)]
    assert abs(sab / lun - 0.25) < 1e-9
    # meta de cada día pasado = lo que faltaba al empezar el día ÷ los pesos que quedaban hasta el cierre
    W = sum(pl["peso"].values())
    assert abs(pl["debimos"][D(2026, 11, 2)] - 1_000_000 / W) < 1e-6
    assert abs(pl["debimos"][D(2026, 11, 3)] - 900_000 / (W - 1)) < 1e-6          # ya se hicieron 100,000 el 02/11
    # todas las etapas cierran el 31/12 (5 días de revisión antes del 05/01)
    assert tablero._ventana_cierre(D(2026, 11, 2), D(2027, 1, 4)) == (D(2026, 11, 2), D(2026, 12, 31))
    assert tablero._ventana_cierre(D(2026, 12, 1), D(2027, 1, 4)) == (D(2026, 12, 1), D(2026, 12, 31))


def test_of_sin_pcp_toma_segmento_del_erp():
    import pandas as pd
    from scm import tablero
    df = pd.DataFrame({"seg": ["LICITACION_MX", "SIN_OF_EN_PCP", "SIN_OF_EN_PCP", "SIN_OF_EN_PCP", "SIN_OF_EN_PCP", "EXPORTACION"],
                       "cliente_id": [900, 900, 501, 502, None, 503],
                       "tipo_ref": ["EXP", "EXP", "EXP", "STP", None, "NOR"]})
    r = tablero._mexico_por_cliente(df, "seg").tolist()
    # cliente México -> México; EXP -> exportación; STP -> nacional; sin OF en el ERP sigue aparte; el PCP manda
    assert r == ["LICITACION_MX", "LICITACION_MX", "EXPORTACION", "NACIONAL", "SIN_OF_EN_PCP", "EXPORTACION"]


def test_como_vamos_semana_proyeccion_y_capacidad():
    import datetime as dt
    import pandas as pd
    from scm import tablero, parte
    ini, hoy = parte.INICIO, parte.INICIO + dt.timedelta(days=9)          # lun 02/11 .. mié 11/11 (en curso)
    dias = [ini + dt.timedelta(days=i) for i in range(10)]
    val = lambda d, base: None if d >= hoy else (base if d.weekday() < 5 else base / 4)
    areas = []
    for k, base in (("engaste", 100_000), ("acondicionado", 90_000), ("esterilizado", 90_000), ("secado", 30_000), ("pt", 80_000)):
        filas = [{"fecha": str(d), "hicimos": val(d, base if d < ini + dt.timedelta(days=7) else base * 1.1),
                  "debimos": 200_000, "personas": 50} for d in dias]
        hecho = sum(f["hicimos"] or 0 for f in filas)
        areas.append({"id": k, "dias": filas, "meta": 3_000_000, "hecho": hecho, "ritmo": base, "base_dia": 200_000,
                      "peso_restante": 10, "fin": "2026-12-27"})
    et = pd.DataFrame([{"f": d, "turno": t, "cantidad": 50_000, "engastadores": 25, "maquinas": 25}
                       for d in dias if d < hoy and d.weekday() < 5 for t in ("DIA", "NOCHE")])
    c = tablero._como_vamos(areas, {"engaste_turno": et}, hoy)
    s1, s2 = c["semanas"][0], c["semanas"][1]
    assert s1["completa"] and not s2["completa"]
    assert s1["etapas"]["engaste"]["prom_lv"] == 100_000 and round(s2["etapas"]["engaste"]["var_lv"], 2) == 0.10
    p = next(x for x in c["proyeccion"] if x["id"] == "engaste")
    assert p["proyectado"] == round(p["hecho"] + 100_000 * 10) and p["veces"] == 2
    k = c["capacidad"]
    assert k["und_engastador"] == 2_000 and k["engastadores_hoy"] == 50
    assert k["engastadores_necesarios"] == 100 and k["faltan_engastadores"] == 50 and k["turnos_necesarios"] == 3
    assert not c["veredicto"]["cumple"] and c["dias"][-1]["en_curso"]


def test_pt_proyecto_regla_satelite():
    """PT por lote: manda la columna proyecto (México = pedido en TBDConfiguracion 86, EXP = lote PE…), no el PCP."""
    en = tablero.pd.DataFrame({"lote": ["PE1", "PE2", "NA1", "X"], "cliente_id": [24326, 24326, 7, 7],
                               "proyecto": ["MEX", "EXP", "NAC", None]})
    assert list(tablero._segmento_pt(en, {})) == ["LICITACION_MX", "EXPORTACION", "NACIONAL", "NACIONAL"]
    viejo = en.drop(columns="proyecto")   # SQL antiguo: vuelve a la regla PCP + cliente
    assert list(tablero._segmento_pt(viejo, {})) == ["SIN_OF_EN_PCP"] * 4


def test_flujo_por_proyecto_matriz():
    """Matriz del Directorio: flujo (25) + Kardex (11) por proyecto; TOT trae personas distintas, no la suma."""
    import datetime as dt
    pd_ = tablero.pd
    hoy = dt.date(2026, 11, 23)
    fl = pd_.DataFrame({"fecha": ["2026-11-22"] * 4 + ["2026-11-23"], "etapa": ["ENGASTE"] * 5,
                        "proyecto": ["MEX", "EXP", "NAC", "TOT", "TOT"], "cantidad": [60, 30, 10, 100, 7], "personas": [5, 3, 1, 8, 2]})
    kx = pd_.DataFrame({"fecha": ["2026-11-22"] * 3, "movimiento": ["ENTREGADA_ALMACEN"] * 2 + ["PRODUCIDA_CC"],
                        "proyecto": ["MEX", "EXP", "MEX"], "cantidad": [40, 20, 9]})
    seg = {"meta": 500, "hoy_debe": 10, "dias": [{"fecha": "2026-11-22", "debimos": 50}, {"fecha": "2026-11-24", "debimos": 50}]}
    areas = [{"id": "engaste", "segmentos": {"total": seg, "mexico": seg}, "dias": [{"fecha": "2026-11-23", "personas": 40}],
              "personas_necesarias": 90}]
    f = tablero._flujo(areas, {"flujo": fl, "kardex": kx}, hoy)
    e = {x["id"]: x["proyectos"] for x in f["etapas"]}
    assert e["ENGASTE"]["TOT"]["real_acum"] == 107 and e["ENGASTE"]["TOT"]["personas_ayer"] == 8
    assert e["ENGASTE"]["MEX"]["meta_acum"] == 50 and e["ENGASTE"]["TOT"]["asistencia_hoy"] == 40
    assert e["PT"]["TOT"]["real_acum"] == 60 and e["PT"]["MEX"]["real_acum"] == 40 and e["CC"]["MEX"]["real_ayer"] == 9
