"""Satélite (SatelliteCore) directo, SOLO LECTURA: reemplaza a Grafana y al CSV del Hub para el engaste.

Dos lecturas, con el mismo corte de día que Satélite (07:00 a 06:59 del día siguiente):
  1. EXEC dbo.usp_Satelite_ReporteEngasteDigitador @FechaInicio, @FechaFin, 'T'
     -> la cifra oficial por OF y día (la misma que muestra Satélite y Grafana), con NumeroDeParte, familia, hebra, calibre.
  2. SELECT sobre dbo.TBMEngasteDigitador con el mismo filtro (Estado='R', día = FechaInicio − 7 h)
     -> hora de inicio/fin, máquina de engaste, engastador, probador y máquina de probado (para turnos y máquinas).
  El detalle se limita a las OF que devuelve el SP, así el total del día cuadra con el SP.

.env:  SCM_SATELITE_SERVER (por defecto SCM_VIVO_SERVER o 172.168.60.20), SCM_SATELITE_DATABASE=SatelliteCore,
       SCM_SATELITE_USER / SCM_SATELITE_PASSWORD (por defecto SCM_VIVO_USER / SCM_VIVO_PASSWORD).
       El usuario necesita solo EXECUTE sobre el SP y SELECT sobre TBMEngasteDigitador (ver sql/satelite/permisos.sql).

CLI:   python -m scm.satelite --probar                      # total por día de los últimos 7 días
       python -m scm.satelite --desde 2026-11-02 --hasta 2026-11-05
No se guardan nombres de personas: solo códigos.
"""
from __future__ import annotations

import argparse
import datetime as dt
import os
import sys

import pandas as pd

SP = "dbo.usp_Satelite_ReporteEngasteDigitador"
CORTE_HORA = 7  # el día de Satélite va de 07:00 a 06:59
SQL_DETALLE = """
SELECT ed.CodigoEngaste, LTRIM(RTRIM(ed.OrdenFabricacion)) OrdenFabricacion,
       CAST(DATEADD(HOUR, -7, ed.FechaInicio) AS DATE) FechaEngaste, ed.FechaInicio, ed.FechaFin,
       ed.CodEngastador, ed.CodMaquinaEngaste, ed.CodProbador, ed.CodMaquinaProbado, ed.Cantidad,
       LTRIM(RTRIM(ed.TipoProceso)) TipoProceso
FROM dbo.TBMEngasteDigitador ed WITH (NOLOCK)
WHERE ed.Estado = 'R' AND CAST(DATEADD(HOUR, -7, ed.FechaInicio) AS DATE) BETWEEN ? AND ?
"""


def _cargar_env() -> None:
    from pathlib import Path
    f = Path(__file__).resolve().parents[2] / ".env"
    if f.exists():
        for linea in f.read_text(encoding="utf-8").splitlines():
            linea = linea.strip()
            if linea and not linea.startswith("#") and "=" in linea:
                k, v = linea.split("=", 1)
                v = v.split(" #", 1)[0].strip().strip('"')
                if v:
                    os.environ.setdefault(k.strip(), v)


def _cfg(k: str, defecto: str | None = None) -> str | None:
    return os.environ.get(f"SCM_SATELITE_{k}") or os.environ.get(f"SCM_VIVO_{k}") or defecto


def configurado() -> bool:
    _cargar_env()
    return bool(_cfg("USER") and _cfg("PASSWORD"))


def _conexion():
    import pyodbc
    _cargar_env()
    drivers = sorted(d for d in pyodbc.drivers() if d.startswith("ODBC Driver") and "SQL Server" in d)
    driver = os.environ.get("SCM_SQL_DRIVER") or (drivers[-1] if drivers else "ODBC Driver 17 for SQL Server")
    return pyodbc.connect(
        f"DRIVER={{{driver}}};"
        f"SERVER={_cfg('SERVER', '172.168.60.20')};DATABASE={os.environ.get('SCM_SATELITE_DATABASE', 'SatelliteCore')};"
        f"UID={_cfg('USER')};PWD={_cfg('PASSWORD')};ApplicationIntent=ReadOnly;TrustServerCertificate=yes",
        timeout=20)


def _df(cur) -> pd.DataFrame:
    return pd.DataFrame.from_records(cur.fetchall(), columns=[c[0] for c in cur.description])


def reporte_sp(desde: dt.date, hasta: dt.date, tipo: str = "T", con=None) -> pd.DataFrame:
    """Resultado del SP de Satélite tal cual (cifra oficial por OF y día)."""
    c = con or _conexion()
    try:
        cur = c.cursor()
        cur.execute(f"SET NOCOUNT ON; EXEC {SP} @FechaInicio=?, @FechaFin=?, @TipoProceso=?", desde, hasta, tipo)
        return _df(cur)
    finally:
        if con is None:
            c.close()


def detalle(desde: dt.date, hasta: dt.date, con=None) -> pd.DataFrame:
    c = con or _conexion()
    try:
        cur = c.cursor()
        cur.execute(SQL_DETALLE, desde, hasta)
        return _df(cur)
    finally:
        if con is None:
            c.close()


def maquina(codigo) -> str | None:
    """Satélite deja escribir la máquina a mano: 'PREE11', '11', '023', 'SN'. Se normaliza a 'PREE-11'; sin número -> None."""
    import re
    m = re.search(r"(\d+)", str(codigo or ""))
    n = int(m.group(1)) if m else 0
    return f"PREE-{n:02d}" if n > 0 else None


def a_produccion_real(sp: pd.DataFrame, det: pd.DataFrame) -> pd.DataFrame:
    """Contrato produccion_real (igual que hub.engaste) desde el SP + detalle. Fecha = día de Satélite."""
    if sp is None or sp.empty:
        return pd.DataFrame()
    sp = sp.assign(OrdenFabricacion=sp.OrdenFabricacion.astype(str).str.strip())
    attr = sp.drop_duplicates("OrdenFabricacion").set_index("OrdenFabricacion")
    if det is not None and len(det):
        d = det.assign(OrdenFabricacion=det.OrdenFabricacion.astype(str).str.strip())
        d = d[d.OrdenFabricacion.isin(attr.index)]  # mismas OF que el SP (sus INNER JOIN a ítem y lote)
        ini, fin = pd.to_datetime(d.FechaInicio), pd.to_datetime(d.FechaFin)
        out = pd.DataFrame({
            "Fecha": pd.to_datetime(d.FechaEngaste).dt.date, "OrdenFabricacion": d.OrdenFabricacion,
            "CodItem": d.OrdenFabricacion.map(attr.NumeroDeParte), "CodSut": d.OrdenFabricacion.map(attr.NumeroDeParte),
            "Actividad": "ENGASTE", "Cantidad": pd.to_numeric(d.Cantidad, errors="coerce"), "Merma": None,
            "Tipo": d.TipoProceso.map({"P": "PRODUCCION", "R": "REPROCESO"}).fillna("ENGASTE"),
            "Maquina": d.CodMaquinaEngaste.map(maquina), "CodPersona": d.CodEngastador.astype(str).str.strip(),
            "Persona": None, "HoraInicioProceso": ini, "HoraFinProceso": fin,
            "TiempoSegundos": (fin - ini).dt.total_seconds(), "Velocidad": None, "CantidadEsperada": None,
            "CodProbador": d.CodProbador.astype(str).str.strip(), "MaquinaProbado": d.CodMaquinaProbado.map(maquina),
            "Familia": d.OrdenFabricacion.map(attr.Familia), "Calibre": d.OrdenFabricacion.map(attr.Calibre)})
    else:  # sin permiso de SELECT sobre la tabla: solo la cifra del SP (sin turno ni máquina)
        out = pd.DataFrame({"Fecha": pd.to_datetime(sp.FechaEngaste).dt.date, "OrdenFabricacion": sp.OrdenFabricacion,
                            "CodItem": sp.NumeroDeParte, "CodSut": sp.NumeroDeParte, "Actividad": "ENGASTE",
                            "Cantidad": pd.to_numeric(sp.Cantidad, errors="coerce"), "Tipo": "ENGASTE",
                            "Familia": sp.Familia, "Calibre": sp.Calibre})
    return out.dropna(subset=["Fecha"]).reset_index(drop=True)


def engaste(desde: dt.date, hasta: dt.date) -> tuple[pd.DataFrame, pd.DataFrame, str]:
    """(produccion_real, totales del SP por día, aviso). Una sola conexión para las dos lecturas."""
    c = _conexion()
    try:
        sp = reporte_sp(desde, hasta, con=c)
        aviso = ""
        try:
            det = detalle(desde, hasta, con=c)
        except Exception as ex:  # el usuario solo tiene EXECUTE: se sigue con la cifra oficial
            det, aviso = None, f"Sin SELECT sobre TBMEngasteDigitador ({type(ex).__name__}): sin turno ni máquina"
    finally:
        c.close()
    tot = (sp.assign(fecha=pd.to_datetime(sp.FechaEngaste).dt.date).groupby("fecha").Cantidad.sum()
             .reset_index(name="cantidad")) if len(sp) else pd.DataFrame(columns=["fecha", "cantidad"])
    return a_produccion_real(sp, det), tot, aviso


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--desde")
    ap.add_argument("--hasta")
    ap.add_argument("--probar", action="store_true")
    a = ap.parse_args()
    if not configurado():
        print("Satélite sin credenciales: complete SCM_SATELITE_USER / SCM_SATELITE_PASSWORD (o SCM_VIVO_*) en .env")
        return 2
    hasta = dt.date.fromisoformat(a.hasta) if a.hasta else dt.date.today()
    desde = dt.date.fromisoformat(a.desde) if a.desde else hasta - dt.timedelta(days=7)
    pr, tot, aviso = engaste(desde, hasta)
    print(f"Satélite {SP} {desde}..{hasta} (día 07:00–06:59)")
    print(tot.to_string(index=False))
    if len(pr) and "HoraInicioProceso" in pr:
        print("Detalle:", len(pr), "registros ·", pr.Maquina.nunique(), "máquinas ·", pr.CodPersona.nunique(), "engastadores ·",
              pr.CodProbador.nunique(), "probadores")
    if aviso:
        print("AVISO:", aviso)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
