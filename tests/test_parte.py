"""Parte diario del agente: meta unificada 9,064,608, ayer / semana / brecha y requerido coherente con el Directorio."""
import datetime as dt

import pandas as pd

from scm import monitor, parte


def _gold(hoy=dt.date(2026, 11, 6)):
    meta = monitor.meta_diaria()
    filas, tur = [], []
    for d in pd.date_range("2026-11-02", hoy):
        d = d.date()
        lab = d.weekday() < 5
        filas.append({"fecha": d, "etapa": "ENGASTE", "real": 100_000.0 if lab and d < hoy else None, "presentes": 140.0})
        filas.append({"fecha": d, "etapa": "ENCAJADO", "real": 40_000.0 if lab and d < hoy else None, "presentes": 16.0})
        if lab and d < hoy:
            tur += [{"fecha": d, "turno": "DIA", "segmento": "LICITACION_MX", "cantidad": 10_000, "maquinas": 38, "personas": 38},
                    {"fecha": d, "turno": "DIA", "segmento": "REGULAR", "cantidad": 70_000, "maquinas": 38, "personas": 38},
                    {"fecha": d, "turno": "NOCHE", "segmento": "REGULAR", "cantidad": 20_000, "maquinas": 12, "personas": 12}]
    return {"fact_monitor_dia": meta, "fact_ciclo_dia": pd.DataFrame(filas), "fact_engaste_turno_dia": pd.DataFrame(tur)}


def test_meta_unificada_lv():
    m = monitor.meta_diaria()
    assert round(m.meta_dia.sum()) == monitor.META_TOTAL == 9_692_912  # 01.Original · Resumen (scm.metas)
    assert round(m.meta_licitacion.sum()) == 5_912_912
    assert not m[m.laborable & (pd.to_datetime(m.fecha).dt.dayofweek >= 5)].shape[0]  # sin sábados ni domingos
    assert m.laborable.sum() == 42  # 02/11 al 04/01 L-V sin feriados


def test_parte_ayer_semana_y_requerido():
    out = parte.construir(_gold(), dt.date(2026, 11, 6))
    f, h = out["fact_parte_diario"], out["dim_parte_hoy"].iloc[0]
    assert len(f) == 5 and f.iloc[-1].estado == "EN CURSO"
    assert h.engaste_ayer == 100_000 and pd.Timestamp(h.fecha_ayer).date() == dt.date(2026, 11, 5)
    assert h.engaste_semana == 400_000 and h.mexico_acumulado == 40_000
    assert f.iloc[3].brecha_acum_engaste == round(4 * 235_688.4 - 400_000, 0) or abs(f.iloc[3].brecha_acum_engaste - (4 * 235_688.4 - 400_000)) < 5
    assert h.dias_habiles_engaste == 37  # del 06/11 al 31/12 (cierre de producción; 01–05/01 = revisión), L-V sin feriados
    assert "faltaron" in h.mensaje and h.recomendaciones
    assert h.requerido_engaste_dia > h.ritmo_engaste_5d
