"""Lee los Power BI de Producción (LC_Engaste.pbix, LC_Acondicionado.pbix) como fuente puente. SOLO LECTURA.

Por qué: esos .pbix consultan SQL directo (172.168.60.20: SatelliteCore.TBMEngasteDigitador y TBMRecordProd*) y el
equipo los refresca durante el día; el CSV del Hub se extrae de madrugada (~06-09 h) y suele traer el turno noche
incompleto. Ej. 04/11: Hub 09:01 = 76 315 engastadas; LC_Engaste refrescado 10:16 = 114 590.
Cuando TI cree las vistas torre.* (sql/vivo/01_vistas_torre_vivo.sql) esta fuente deja de hacer falta.

Cómo obtener el .pbix al día: Power BI Service > informe > Archivo > Descargar este archivo > "Una copia del informe
con los datos" (o abrirlo en Desktop y Actualizar). Guardarlo en la carpeta de datos con el mismo nombre.

Hallazgo (05/11/2026): MetaEngaste/MetaAcondicionado del .pbix arman la fecha como yyyy & "0" & M & dd, lo que da
9 dígitos de octubre a diciembre (202601102) y no cruza con Calendario: la meta sale vacía en esos meses.
Corrección para quien mantiene el informe: Date.ToText([Fecha], "yyyyMMdd"). La Torre recalcula la meta desde la
hoja PCP con la misma regla (Σ Cantidad Programada de las OF cuya fecha ENGASTE / ACOND, es ese día).

Uso: python -m scm.pbix "<LC_Engaste.pbix>" ["<LC_Acondicionado.pbix>"]      (resumen por día; requiere pbixray)
"""
from __future__ import annotations

import datetime as dt
import sys
from pathlib import Path

import pandas as pd


def _abrir(path):
    try:
        from pbixray import PBIXRay
    except ImportError as e:  # dependencia opcional
        raise RuntimeError("Falta pbixray: pip install pbixray") from e
    return PBIXRay(str(path))


def _refresco(m) -> dt.datetime | None:
    try:
        v = m.get_table("Actualizacion").iloc[0, 0]
        return pd.Timestamp(v).to_pydatetime().replace(microsecond=0)
    except Exception:
        return None


def _fecha_int(s: pd.Series) -> pd.Series:
    return pd.to_datetime(s.astype("Int64").astype(str), format="%Y%m%d", errors="coerce").dt.date


def engaste(path) -> tuple[pd.DataFrame, dt.datetime | None]:
    """Tabla Engaste del .pbix con el contrato de produccion_real (igual que hub.engaste)."""
    m = _abrir(path)
    e = m.get_table("Engaste")
    nombres = m.get_table("Engastador").drop_duplicates("CodEngastador").set_index("CodEngastador").Engastador
    items = m.get_table("Item").drop_duplicates("CodItem").set_index("CodItem").codsut
    cod = e.CodEngastador.astype(str).str.strip()
    out = pd.DataFrame({
        "Fecha": _fecha_int(e.fecha), "OrdenFabricacion": e.OrdenFabricacion.astype(str).str.strip(),
        "CodItem": e.CodItem, "CodSut": e.CodItem.map(items), "Actividad": "ENGASTE",
        "Cantidad": pd.to_numeric(e.Cantidad, errors="coerce"), "Merma": None, "Tipo": "ENGASTE",
        "Maquina": e.CodMaquinaEngaste, "CodPersona": cod,
        "Persona": e.CodEngastador.map(nombres).astype(str).str.strip(),
        "HoraInicioProceso": e.FechaInicio, "HoraFinProceso": e.FechaFin,
        "TiempoSegundos": pd.to_numeric(e.Minutos, errors="coerce") * 60, "Velocidad": None,
        # TiempoMin del .pbix = minutos × Und_h_Teórica / 60 = cantidad esperada (mismo cálculo que la vista torre)
        "CantidadEsperada": pd.to_numeric(e.TiempoMin, errors="coerce")})
    return out.dropna(subset=["Fecha"]), _refresco(m)


def acondicionado(path) -> tuple[pd.DataFrame, dt.datetime | None]:
    """Registro de acondicionado por actividad (Enrollado, Ensobrado, Ensobrado/Etiquetado AluPol) con fecha."""
    m = _abrir(path)
    a = m.get_table("Acondicionado")
    out = pd.DataFrame({"fecha": pd.to_datetime(a.Fecha, errors="coerce").dt.date,
                        "orden_fabricacion": a.OrdenFabricacion.astype(str).str.strip(),
                        "actividad": a.Actividad.astype(str), "cantidad": pd.to_numeric(a.Cantidad, errors="coerce"),
                        "merma": pd.to_numeric(a.Merma, errors="coerce"),
                        "seg_reales": pd.to_numeric(a.TiempoSegundos, errors="coerce"),
                        "esperada": pd.to_numeric(a.CantidadEsperada, errors="coerce"),
                        "cod_persona": a.CodPersona.astype(str)})
    return out.dropna(subset=["fecha"]), _refresco(m)


def elegir_engaste(hub: pd.DataFrame, pbix: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Por día, toma la extracción más completa (mayor total) del mismo registro (TBMEngasteDigitador).
    El Hub suele quedarse corto en el último día (turno noche sin digitar); el .pbix pierde algunas OF por sus
    INNER JOIN de ítem/ISTAG. Devuelve (filas elegidas, tabla de decisión por día)."""
    if pbix is None or pbix.empty:
        return hub, pd.DataFrame()
    if hub is None or hub.empty:
        return pbix, pd.DataFrame()
    hub = hub.assign(Fecha=pd.to_datetime(hub.Fecha).dt.date)
    pbix = pbix.assign(Fecha=pd.to_datetime(pbix.Fecha).dt.date)
    th = hub.groupby("Fecha").Cantidad.sum()
    tp = pbix.groupby("Fecha").Cantidad.sum()
    dias = sorted(set(th.index) | set(tp.index))
    usar_pbix = {d for d in dias if tp.get(d, 0) > th.get(d, 0)}
    filas = pd.concat([hub[~hub.Fecha.isin(usar_pbix)], pbix[pbix.Fecha.isin(usar_pbix)]], ignore_index=True)
    decision = pd.DataFrame({"fecha": dias, "hub": [th.get(d) for d in dias], "pbix": [tp.get(d) for d in dias],
                             "fuente": ["Power BI LC_Engaste" if d in usar_pbix else "Hub de Datos" for d in dias]})
    return filas.sort_values("Fecha").reset_index(drop=True), decision


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    e, r = engaste(sys.argv[1])
    print("LC_Engaste refrescado:", r)
    print(e[e.Fecha >= dt.date.today() - dt.timedelta(days=7)].groupby("Fecha").Cantidad.sum().to_string())
    if len(sys.argv) > 2 and Path(sys.argv[2]).exists():
        a, r = acondicionado(sys.argv[2])
        print("LC_Acondicionado refrescado:", r)
        x = a[a.fecha >= dt.date.today() - dt.timedelta(days=7)]
        print(x.pivot_table(index="fecha", columns="actividad", values="cantidad", aggfunc="sum").to_string())
