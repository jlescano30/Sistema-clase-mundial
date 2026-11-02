"""Lector del Excel de Planeamiento 'UNIFICADO PCP.xlsm' (lo mantiene PCP; vive en SharePoint).

Extrae tres tablas:
  - plan_engaste_dia   (hoja PROGRAMACIÓN): programa diario de engaste por canal y por familia, horas y máquinas
  - real_operacion_dia (hoja INGRESOS):     ingresos diarios del ERP por operación (ENGASTE, ACONDICIONADO, BOLETA FINAL=PT) y OF
  - lotes              (hoja BD):           órdenes de fabricación/lotes con cantidades y fechas por proceso

Uso: python -m scm.pcp "<UNIFICADO PCP.xlsm>"
"""
from __future__ import annotations

import datetime as dt
import sys
import unicodedata

import openpyxl
import pandas as pd


def _txt(v) -> str:
    return unicodedata.normalize("NFKD", str(v or "")).encode("ascii", "ignore").decode().strip().upper()


def _es_fecha(v) -> bool:
    return isinstance(v, (dt.datetime, dt.date)) and v.year >= 2020


def plan_engaste(ws) -> pd.DataFrame:
    """Bloque 'Total Programa' de PROGRAMACIÓN: filas = canal/familia/horas/máquinas, columnas = días."""
    filas = list(ws.iter_rows(min_row=1, max_row=min(ws.max_row or 200, 200), max_col=40, values_only=True))
    r_tot = next((i for i, f in enumerate(filas) if _txt(f[8]).startswith("TOTAL PROGRAM")), None)
    if r_tot is None:
        return pd.DataFrame(columns=["fecha", "concepto", "tipo", "valor"])
    r_hdr = next(i for i in range(r_tot, -1, -1) if sum(_es_fecha(v) for v in filas[i][9:20]) >= 3)
    cols = {j: filas[r_hdr][j] for j in range(9, 20) if _es_fecha(filas[r_hdr][j])}
    out = []
    for i in range(r_hdr + 1, len(filas)):
        etiqueta = filas[i][8]
        if etiqueta in (None, ""):
            if i > r_tot + 3:
                break
            continue
        e = _txt(etiqueta)
        tipo = ("total" if e.startswith("TOTAL PROGRAM") else "horas_programa" if e.startswith("HORAS PROGRAMA")
                else "horas_instaladas" if e.startswith("HORAS INSTALAD") else "maquinas" if e == "MAQUINAS"
                else "canal" if i < r_tot else "familia")
        for j, f in cols.items():
            v = filas[i][j]
            if isinstance(v, (int, float)):
                out.append((f.date() if isinstance(f, dt.datetime) else f, str(etiqueta).strip(), tipo, float(v)))
    return pd.DataFrame(out, columns=["fecha", "concepto", "tipo", "valor"]).sort_values(["fecha", "tipo", "concepto"])


def real_operacion(ws) -> pd.DataFrame:
    filas = ws.iter_rows(min_row=2, max_col=19, values_only=True)
    out = []
    for f in filas:
        fecha, operacion, of, codsut, cant = f[0], f[3], f[4], f[5], f[7]
        if not _es_fecha(fecha) or not isinstance(cant, (int, float)):
            continue
        out.append((fecha.date() if isinstance(fecha, dt.datetime) else fecha, _txt(operacion), str(of), codsut,
                    f[8], f[9], f[14] or f[17], float(cant)))
    df = pd.DataFrame(out, columns=["fecha", "operacion", "orden_fabricacion", "codsut", "familia", "subfamilia", "calibre", "cantidad"])
    df["operacion"] = df.operacion.replace({"BOLETA FINAL": "PT"})
    return df


def lotes(ws) -> pd.DataFrame:
    filas = ws.iter_rows(min_row=1, max_col=44, values_only=True)
    hdr = [str(h or f"col{i}").strip().upper() for i, h in enumerate(next(filas))]
    next(filas)  # fila de etiquetas legibles
    df = pd.DataFrame(list(filas), columns=hdr)
    keep = {"ORDENFABRICACION": "orden_fabricacion", "FECHAPRODUCCION": "fecha_produccion", "ITEM": "item", "CODIGO": "codsut",
            "DESCRIPCION": "descripcion", "NUMERO_LOTE": "lote", "CLIENTE": "cliente", "TIPOSOLICITUD": "canal",
            "CANTIDADPROGRAMADA": "cant_programada", "CANTIDADPEDIDA": "cant_pedida", "CANTIDADINGRESADA": "cant_ingresada",
            "CANTIDADPENDIENTE": "cant_pendiente", "PEDIDONUMERO": "pedido", "FECHA_ENTREGA": "fecha_entrega",
            "CONDICION": "condicion", "SUBFAMILIA": "subfamilia", "CALIBRE": "calibre", "DESCRIPCION_FAM": "familia_cod",
            "CANT_E": "cant_engaste", "ENGASTE": "fecha_engaste", "CANT_A": "cant_acond", "ACOND": "fecha_acond",
            "CANT_EN": "cant_encajado", "ENCAJADO": "fecha_encajado"}
    df = df[[c for c in keep if c in df.columns]].rename(columns=keep)
    df = df[df.orden_fabricacion.notna() & (df.orden_fabricacion.astype(str) != "1")]
    for c in [c for c in df.columns if c.startswith("fecha")]:  # seriales de Excel -> fecha
        df[c] = df[c].map(lambda v: (dt.date(1899, 12, 30) + dt.timedelta(days=float(v))) if isinstance(v, (int, float)) and v > 40000
                          else (v.date() if isinstance(v, dt.datetime) else None))
    for c in [c for c in df.columns if c.startswith("cant")]:
        df[c] = pd.to_numeric(df[c], errors="coerce")
    df["licitacion_mexico"] = df.cliente.astype(str).str.upper().str.contains("BIRMEX|INSOMED|IMPOEXPO", regex=True)
    return df.reset_index(drop=True)


def leer_pcp(path) -> dict[str, pd.DataFrame]:
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    nombres = {_txt(n): n for n in wb.sheetnames}
    return {
        "plan_engaste_dia": plan_engaste(wb[nombres["PROGRAMACION"]]),
        "real_operacion_dia": real_operacion(wb[nombres["INGRESOS"]]),
        "lotes_pcp": lotes(wb[nombres["BD"]]),
    }


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    t = leer_pcp(sys.argv[1])
    p = t["plan_engaste_dia"]
    print(p.pivot_table(index="concepto", columns="fecha", values="valor", aggfunc="sum").to_string())
    r = t["real_operacion_dia"]
    print(r[r.fecha >= dt.date(2026, 10, 20)].pivot_table(index="fecha", columns="operacion", values="cantidad", aggfunc="sum").to_string())
    l = t["lotes_pcp"]
    print(len(l), "lotes;", l.condicion.value_counts().head(6).to_dict())
