"""¿Cuántas personas hay en cada proceso? Desde el ReporteAsignacion (hoy) o desde DS_AsignacionOperaciones (producción).

Uso: python -m scm.headcount "<ReporteAsignacion.xlsx>"
"""
from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd

from scm import mapping

COLS = {"cod_persona": ["CODIGO", "COD. PERSONA"], "nombre": ["NOMBRE DEL TRABAJADOR", "NOMBRE COMPLETO"],
        "area": ["AREA"], "centro_proceso": ["CENTRO DE PROCESO"], "centro_costo": ["CENTRO DE COSTO"],
        "fecha": ["FECHA ASIGNACION", "FECHA DE ASIGNACIÓN", "FECHA"], "horario": ["HORARIO"],
        "asistencia": ["ASISTENCIA"]}


def _hoja(xls: pd.ExcelFile, nombre: str) -> pd.DataFrame:
    raw = xls.parse(nombre, header=None)
    fila = raw.index[raw.apply(lambda r: r.astype(str).str.upper().str.contains("CENTRO DE PROCESO").any(), axis=1)][0]
    df = xls.parse(nombre, header=fila)
    df.columns = [str(c).strip().upper() for c in df.columns]
    out = pd.DataFrame()
    for k, alias in COLS.items():
        col = next((a for a in alias if a in df.columns), None)
        out[k] = df[col] if col else None
    return out


def leer_reporte_asignacion(path: str | Path) -> pd.DataFrame:
    """Una fila por persona con proceso_scm, rol y turno. Junta la hoja de asignación (asistencia) y la de listado (horario)."""
    xls = pd.ExcelFile(path)
    hojas = {n: _hoja(xls, n) for n in xls.sheet_names}
    base = hojas.get("Reporte Asignacion Personal", next(iter(hojas.values())))
    lst = hojas.get("Reporte listado Personal")
    if lst is not None and base["horario"].isna().all():
        base = base.drop(columns="horario").merge(lst[["cod_persona", "horario"]].drop_duplicates("cod_persona"), on="cod_persona", how="left")
    base["cod_persona"] = base.cod_persona.astype(str)
    base["fecha"] = pd.to_datetime(base.fecha, dayfirst=True, errors="coerce").dt.date
    cls = base.apply(lambda r: mapping.clasificar(r.centro_proceso, r.centro_costo), axis=1)
    base["proceso_scm"] = [c[0] for c in cls]
    base["rol"] = [c[1] for c in cls]
    base["turno"] = base.apply(lambda r: mapping.turno(r.centro_costo, r.horario), axis=1)
    base["asistencia"] = base.asistencia.fillna("SIN_DATO").astype(str).str.upper()
    return base[base.proceso_scm.notna()].reset_index(drop=True)


def resumen(personas: pd.DataFrame) -> pd.DataFrame:
    """Personas por proceso (los 7 de la planilla + administración), turno y estado de asistencia."""
    g = personas.groupby(["fecha", "proceso_scm", "turno", "rol"]).agg(
        asignados=("cod_persona", "nunique"),
        presentes=("asistencia", lambda s: int((s == "ASISTENCIA").sum())),
        injustificados=("asistencia", lambda s: int((s == "INJUSTIFICADO").sum())),
        vacaciones=("asistencia", lambda s: int((s == "VACACIONES").sum())),
    ).reset_index()
    sin_dato = personas.asistencia.eq("SIN_DATO").all()
    if sin_dato:
        g[["presentes", "injustificados", "vacaciones"]] = None
    # procesos sin nadie asignado también se listan (ej. SELLADO_SQG): es un hallazgo, no un cero oculto
    fecha = personas.fecha.dropna().iloc[0] if personas.fecha.notna().any() else None
    faltan = [p for p in mapping.PROCESOS if p not in set(g.proceso_scm)]
    if faltan:
        g = pd.concat([g, pd.DataFrame({"fecha": fecha, "proceso_scm": faltan, "turno": "-", "rol": "OPERADOR", "asignados": 0})], ignore_index=True)
    orden = {p: i for i, p in enumerate(mapping.PROCESOS + ["ADMINISTRACION"])}
    return g.sort_values(["proceso_scm", "turno", "rol"], key=lambda s: s.map(orden) if s.name == "proceso_scm" else s).reset_index(drop=True)


def planilla_7(res: pd.DataFrame) -> pd.DataFrame:
    """Formato del Excel 'Diseño vista general': Personas en <proceso> por turno (solo operadores)."""
    op = res[res.rol == "OPERADOR"]
    t = op.pivot_table(index="proceso_scm", columns="turno", values="asignados", aggfunc="sum", fill_value=0)
    t = t.reindex(mapping.PROCESOS, fill_value=0)
    t.insert(0, "concepto", [mapping.ETIQUETAS[p] for p in t.index])
    t["total"] = t[[c for c in t.columns if c in ("T1", "T2")]].sum(axis=1)
    return t.reset_index(names="proceso_scm").drop(columns=[c for c in t.columns if c == "-"], errors="ignore")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    p = leer_reporte_asignacion(sys.argv[1])
    print(planilla_7(resumen(p)).to_string(index=False))
    print()
    print(resumen(p).to_string(index=False))
