"""Conectores de producción (solo lectura). Credenciales siempre desde variables de entorno (.env).

- SQL Server Gold del Lakehouse (172.168.60.28 / DWH_DATASET_UNILENE): DS_Engaste, DS_Acondicionado,
  DS_AsignacionOperaciones, DS_AsistenciaOperaciones.
- SharePoint por Microsoft Graph (app con Sites.Selected): inputs_scm.xlsx y UNIFICADO PCP.xlsm fijados por driveId/itemId.
"""
from __future__ import annotations

import io
import os

import pandas as pd

from scm import mapping


def _env(nombre: str) -> str:
    v = os.environ.get(nombre)
    if not v:
        raise RuntimeError(f"Falta la variable de entorno {nombre} (ver .env.example)")
    return v


# ---------------------------------------------------------------- SQL Server
def conexion_sql():
    import pyodbc
    return pyodbc.connect(
        f"DRIVER={{{os.environ.get('SCM_SQL_DRIVER', 'ODBC Driver 17 for SQL Server')}}};"
        f"SERVER={_env('SCM_SQL_SERVER')};DATABASE={_env('SCM_SQL_DATABASE')};"
        f"UID={_env('SCM_SQL_USER')};PWD={_env('SCM_SQL_PASSWORD')};ApplicationIntent=ReadOnly;TrustServerCertificate=yes",
        timeout=30,
    )


def query(sql: str, params: tuple = ()) -> pd.DataFrame:
    with conexion_sql() as cn:
        return pd.read_sql(sql, cn, params=params)


SQL_ASIGNACION = """
SELECT CAST(a.Fecha AS date) AS fecha, CAST(a.CodEmpleado AS varchar(20)) AS cod_persona, a.NombreEmpleado AS nombre,
       a.CentroProceso AS centro_proceso, a.CentroCosto AS centro_costo, a.HoraIngresoProgramada AS horario,
       CASE WHEN s.Asistio = 1 THEN 'ASISTENCIA' WHEN s.Vacaciones = 1 THEN 'VACACIONES'
            WHEN s.FaltaInjustificada = 1 THEN 'INJUSTIFICADO' ELSE 'SIN_DATO' END AS asistencia
FROM dbo.DS_AsignacionOperaciones a
LEFT JOIN dbo.DS_AsistenciaOperaciones s ON s.CodEmpleado = a.CodEmpleado AND s.Fecha = a.Fecha
WHERE a.Fecha = ?
"""
# Nota: los nombres de columnas de DS_AsignacionOperaciones/DS_AsistenciaOperaciones deben validarse contra
# lakehouse-gold/contracts (vw_ds_asignacion*.yml). Ajustar aquí si difieren.

SQL_PRODUCCION = """
SELECT CAST(e.FechaInicio AS date) AS Fecha, e.OrdenFabricacion, e.CodItem, e.CodSut, 'ENGASTE' AS Actividad,
       e.Cantidad, CAST(NULL AS float) AS Merma, 'ENGASTE' AS Tipo, e.CodMaquinaEngaste AS Maquina,
       CAST(e.CodEngastador AS varchar(20)) AS CodPersona, e.Engastador AS Persona, e.FechaInicio AS HoraInicioProceso,
       e.FechaFin AS HoraFinProceso, e.Minutos * 60 AS TiempoSegundos, CAST(NULL AS float) AS Velocidad, e.CantidadEsperada
FROM dbo.DS_Engaste e WHERE e.FechaInicio >= ?
UNION ALL
SELECT CAST(a.HoraInicioProceso AS date), a.OrdenFabricacion, a.CodItem, a.CodSut, a.Actividad, a.Cantidad, a.Merma, a.Tipo,
       COALESCE(a.Maquina, a.Mesa), CAST(a.CodPersona AS varchar(20)), a.Persona, a.HoraInicioProceso, a.HoraFinProceso,
       a.TiempoSegundos, a.Velocidad, CASE WHEN a.Velocidad > 0 THEN a.TiempoSegundos / a.Velocidad END
FROM dbo.DS_Acondicionado a WHERE a.HoraInicioProceso >= ?
"""


def asignacion_dia(fecha) -> pd.DataFrame:
    df = query(SQL_ASIGNACION, (fecha,))
    cls = df.apply(lambda r: mapping.clasificar(r.centro_proceso, r.centro_costo), axis=1)
    df["proceso_scm"], df["rol"] = [c[0] for c in cls], [c[1] for c in cls]
    df["turno"] = df.apply(lambda r: mapping.turno(r.centro_costo, r.horario), axis=1)
    return df[df.proceso_scm.notna()]


def produccion_desde(fecha) -> pd.DataFrame:
    """Mismas columnas que el BD del Power BI 'App Proceso Operaciones' (hoja produccion_real)."""
    return query(SQL_PRODUCCION, (fecha, fecha))


# ---------------------------------------------------------------- SharePoint / Graph
def _token_graph() -> str:
    import msal
    app = msal.ConfidentialClientApplication(
        _env("SCM_CLIENT_ID"), authority=f"https://login.microsoftonline.com/{_env('SCM_TENANT_ID')}",
        client_credential=_env("SCM_CLIENT_SECRET"))
    tok = app.acquire_token_for_client(scopes=["https://graph.microsoft.com/.default"])
    if "access_token" not in tok:
        raise RuntimeError(f"Graph: {tok.get('error_description')}")
    return tok["access_token"]


def descargar_sharepoint(drive_id: str, item_id: str) -> io.BytesIO:
    """Descarga el archivo en memoria (no deja copia en disco)."""
    import requests
    r = requests.get(f"https://graph.microsoft.com/v1.0/drives/{drive_id}/items/{item_id}/content",
                     headers={"Authorization": f"Bearer {_token_graph()}"}, timeout=120)
    r.raise_for_status()
    return io.BytesIO(r.content)


def desde_lakehouse(fecha=None) -> dict[str, pd.DataFrame]:
    """Lo mismo que ingest.desde_archivos pero desde producción."""
    from scm import headcount, pcp
    fecha = fecha or pd.Timestamp.today().date()
    p = asignacion_dia(fecha)
    out = {"headcount_dia": headcount.resumen(p),
           "personal": pd.DataFrame({"cod_persona": p.cod_persona, "nombre": p.nombre, "proceso": p.proceso_scm, "rol": p.rol,
                                     "turno": p.turno, "tipo": "ACTUAL", "fecha_ingreso": None, "hace_horas_extra": 0})}
    if os.environ.get("SCM_PCP_ITEM_ID"):
        t = pcp.leer_pcp(descargar_sharepoint(_env("SCM_DRIVE_ID"), _env("SCM_PCP_ITEM_ID")))
        out.update({"plan_pcp_dia": t["plan_engaste_dia"], "real_operacion_dia": t["real_operacion_dia"], "lotes_pcp": t["lotes_pcp"]})
    return out
