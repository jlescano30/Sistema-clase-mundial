"""Capacidad de engaste por turno (día / noche) y real por turno, para la pestaña de Gerencia.

Estándar de Producción (Planta 1 · Napo 450), todos editables en el HTML; aquí solo los valores por defecto:
  · 42 engastadoras en total, 5 inoperativas -> 37 operativas.
  · Dado redondo: 2,500 engastes por máquina en un turno de 8 h. Dado cuadrado: 3,500.
  · Turno día (07:00–17:15): 23 máquinas con dado redondo + 14 con dado cuadrado; eficiencia objetivo 68 %.
  · Turno noche (19:00–05:15): 12 máquinas con dado redondo; eficiencia objetivo 50 %.
  · Noviembre: 16 días hábiles, 4 sábados y 4 domingos (lo indicó Producción; el calendario L–V tiene 21).

Capacidad de un turno = Σ máquinas × % de uso × estándar por máquina.  Esperado = capacidad × eficiencia.

Real por turno: el registro de engaste de Satélite (SP usp_Satelite_ReporteEngasteDigitador + TBMEngasteDigitador)
trae la hora de inicio de cada registro. El día de Satélite va de 07:00 a 06:59: turno día = registros que empiezan
entre 07:00 y 18:59 (incluye la sobretiempo); turno noche = 19:00–06:59, contado en el día en que empezó el turno.
Lo que se digita antes de las 07:00 cae en el día anterior, igual que en Satélite.
"""
from __future__ import annotations

import datetime as dt

import pandas as pd

PARAMETROS = {
    "planta": "Planta 1 · Napo 450",
    "maquinas_total": 42, "inoperativas": 5,
    "estandar_redondo": 2500, "estandar_cuadrado": 3500, "horas_turno": 8,
    "dia": {"nombre": "Turno día", "horario": "07:00–17:15", "redondo": 23, "cuadrado": 14, "uso": 1.0, "eficiencia": 0.68},
    "noche": {"nombre": "Turno noche", "horario": "19:00–05:15", "redondo": 12, "cuadrado": 0, "uso": 1.0, "eficiencia": 0.50},
    "desde": "2026-11-02", "dias_habiles_mes": 16, "sabados_mes": 4, "domingos_mes": 4,
    "trabaja_sabados": False, "trabaja_domingos": False,
}
HORA_INICIO_DIA, HORA_INICIO_NOCHE = 7, 19  # día de Satélite: 07:00–06:59


def turno(hora: pd.Series) -> pd.Series:
    h = pd.to_datetime(hora, errors="coerce").dt.hour
    out = pd.Series("SIN_HORA", index=hora.index)
    out[h.between(HORA_INICIO_DIA, HORA_INICIO_NOCHE - 1)] = "DIA"
    out[(h >= HORA_INICIO_NOCHE) | (h < HORA_INICIO_DIA)] = "NOCHE"
    return out


def construir(t: dict, hoy: dt.date, desde: dt.date | None = None) -> dict[str, pd.DataFrame]:
    """fact_engaste_turno_dia (fecha, turno, segmento, cantidad, esperada, maquinas, personas, ultimo_registro)
    y agg_pcp_engaste_mes (programa PCP de engaste del mes por día y segmento)."""
    from scm import semana  # import diferido: semana importa pcp

    desde = desde or hoy.replace(day=1) - dt.timedelta(days=7)
    out = {}
    p = t.get("produccion_real")
    if p is not None and len(p) and "HoraInicioProceso" in p:
        x = p.assign(fecha=pd.to_datetime(p.Fecha, errors="coerce").dt.date)
        x = x[(x.fecha >= desde) & (x.fecha <= hoy)].copy()
        x["turno"] = turno(x.HoraInicioProceso)
        seg = semana.mapa_segmento(t)
        x["segmento"] = x.OrdenFabricacion.astype(str).str.strip().map(seg).fillna("REGULAR")
        x["Cantidad"] = pd.to_numeric(x.Cantidad, errors="coerce").fillna(0)
        x["CantidadEsperada"] = pd.to_numeric(x.get("CantidadEsperada"), errors="coerce")
        g = (x.groupby(["fecha", "turno", "segmento"])
              .agg(cantidad=("Cantidad", "sum"), esperada=("CantidadEsperada", "sum")).reset_index())
        # máquinas y personas se cuentan por turno (no por segmento: una máquina hace varias OF)
        m = (x.groupby(["fecha", "turno"])
              .agg(maquinas=("Maquina", "nunique"), personas=("CodPersona", "nunique"),
                   ultimo_registro=("HoraInicioProceso", "max")).reset_index())
        out["fact_engaste_turno_dia"] = g.merge(m, on=["fecha", "turno"], how="left")
    m = t.get("meta_pcp_dia")
    if m is not None and len(m):
        f = pd.to_datetime(m.fecha, errors="coerce").dt.date
        mes = m[(m.etapa == "ENGASTE") & f.map(lambda d: d is not None and not pd.isna(d) and (d.year, d.month) == (hoy.year, hoy.month))]
        out["agg_pcp_engaste_mes"] = (mes.groupby(["fecha", "segmento"]).cantidad.sum().reset_index()
                                      .rename(columns={"cantidad": "programado"}))
    return out


def resumen_json(t: dict, hoy: dt.date | None) -> dict:
    """Bloque `capacidad` del HTML: parámetros por defecto + real por turno + programa PCP del mes."""
    from scm.store import registros
    vacio = pd.DataFrame()
    r = t.get("fact_engaste_turno_dia", vacio)
    md = t.get("fact_monitor_dia", vacio)
    meta = {}
    if len(md) and hoy is not None:
        f = pd.to_datetime(md.fecha, errors="coerce")
        mm = md[(f.dt.year == hoy.year) & (f.dt.month == hoy.month)]
        meta = {"licitacion": float(mm.meta_licitacion.sum()), "regulares": float(mm.meta_regulares.sum())}
    return {"parametros": PARAMETROS, "hoy": str(hoy) if hoy else None,
            "turnos": registros(r) if len(r) else [],
            "pcp_mes": registros(t.get("agg_pcp_engaste_mes", vacio)),
            "meta_mes": meta}
