"""Semana vs programa PCP, meta del PCP, elección Hub/Power BI y ubicación de links de SharePoint (sin conexión)."""
import datetime as dt

import pandas as pd

from scm import pbix, pcp, semana, sharepoint

D1, D2, HOY = dt.date(2026, 11, 2), dt.date(2026, 11, 3), dt.date(2026, 11, 4)


def _of():
    return pd.DataFrame({
        "orden_fabricacion": ["MX1", "PE1", "RG1", "RG2"], "canal": ["Exportación", "Licitaciones", "Exportación", "Stock Permanente"],
        "licitacion_mexico": [True, False, False, False], "cant_programada": [1000, 500, 800, None], "cant_pedida": [1000, 500, 800, 300],
        "fecha_engaste": [D1, D1, D2, D2], "fecha_acond": [D2, D2, HOY, HOY], "fecha_encajado": [None, None, None, None]})


def test_meta_pcp_por_segmento():
    m = pcp.meta_pcp_dia(_of())
    e = m[m.etapa == "ENGASTE"].groupby(["fecha", "segmento"]).cantidad.sum()
    assert e[(D1, "LICITACION_MX")] == 1000 and e[(D1, "LICITACION_OTRAS")] == 500
    assert e[(D2, "REGULAR")] == 1100  # 800 programada + 300 pedida (sin cantidad programada)


def test_semana_debimos_vs_hicimos():
    t = {"plan_pcp_of": _of(),
         "produccion_real": pd.DataFrame({"Fecha": [D1, D1, D2, HOY], "OrdenFabricacion": ["MX1", "PE1", "RG1", "XX9"],
                                          "Cantidad": [400, 500, 900, 50]})}
    t["meta_pcp_dia"] = pcp.meta_pcp_dia(t["plan_pcp_of"])
    g = {"fact_monitor_dia": pd.DataFrame({"meta_licitacion": [700.0], "meta_regulares": [300.0]})}
    s = semana.construir(t, g, HOY)["fact_semana_dia"]
    eng = s[s.etapa == "ENGASTE"].set_index(["fecha", "segmento"])
    assert eng.loc[(D1, "LICITACION_MX"), "programado"] == 1000 and eng.loc[(D1, "LICITACION_MX"), "real"] == 400
    assert eng.loc[(D2, "REGULAR"), "brecha"] == 1100 - 900
    assert eng.loc[(HOY, "REGULAR"), "sin_pcp"] == 50 and eng.loc[(HOY, "REGULAR"), "estado_dia"] == "en curso"
    assert s[s.etapa == "ACONDICIONADO"].real.isna().all()  # sin registro = sin dato, no 0
    j = semana.resumen_json(s, None, HOY)
    assert j["cerrado"]["ENGASTE"]["LICITACION_MX"]["real"] == 400 and j["hoy_real"]["ENGASTE"] == 50


def test_elige_la_extraccion_mas_completa():
    hub = pd.DataFrame({"Fecha": [D1, D2], "OrdenFabricacion": ["A", "B"], "Cantidad": [100, 50]})
    pb = pd.DataFrame({"Fecha": [D1, D2, D2], "OrdenFabricacion": ["A", "B", "C"], "Cantidad": [90, 50, 70]})
    filas, dec = pbix.elegir_engaste(hub, pb)
    assert filas.groupby("Fecha").Cantidad.sum().to_dict() == {D1: 100, D2: 120}
    assert dec.set_index("fecha").fuente[D2].startswith("Power BI")


def test_links_de_sharepoint_sin_red(monkeypatch):
    monkeypatch.setattr(sharepoint, "_base_sitio", lambda host, sitio, tok: f"SITIO[{host}|{sitio}]")
    b, r, _ = sharepoint.ubicar("https://unilene.sharepoint.com/sites/HubdeDatos/Shared%20Documents/Forms/AllItems.aspx?"
                                "id=%2Fsites%2FHubdeDatos%2FShared%20Documents%2FDatos%20e%20IA&viewid=x", "tok")
    assert b == "SITIO[unilene.sharepoint.com|HubdeDatos]" and r == "Datos e IA"
    b, r, _ = sharepoint.ubicar("https://unilene-my.sharepoint.com/personal/desarrollotic_unilene_com/Documents/"
                                "Compartido_Produccion/UNIFICADO%20PCP.xlsm", "tok")
    assert b.endswith("/users/desarrollotic%40unilene.com/drive") and r == "Compartido_Produccion/UNIFICADO PCP.xlsm"
    b, r, _ = sharepoint.ubicar("usuario:desarrollotic@unilene.com|Compartido_Produccion/UNIFICADO PCP.xlsm", "tok")
    assert r == "Compartido_Produccion/UNIFICADO PCP.xlsm"
