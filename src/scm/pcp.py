"""Lector del Excel de Planeamiento 'UNIFICADO PCP.xlsm' (lo mantiene PCP; vive en SharePoint).

Extrae tres tablas:
  - plan_engaste_dia   (hoja PROGRAMACIÓN): programa diario de engaste por canal y por familia, horas y máquinas
  - real_operacion_dia (hoja INGRESOS):     ingresos diarios del ERP por operación (ENGASTE, ACONDICIONADO, BOLETA FINAL=PT) y OF
  - lotes              (hoja BD):           órdenes de fabricación/lotes con cantidades y fechas por proceso (foto antigua)
  - plan_of            (hoja PCP):          plan vivo por OF: pendiente por etapa (CANT. E/A/EN), fecha de engaste,
                                            acondicionado, encajado y PT, y horas estándar (columna ACTIVO LOTEO)

Reglas de la hoja PCP (fórmulas leídas el 03/11/2026):
  CANT. E / CANT. A / CANT. EN = cantidad pedida − lo ya ingresado en INGRESOS (ENGASTE / Acondicionado / BOLETA FINAL)
  ENGASTE  = fecha que digita PCP;  ACOND = ENGASTE + 1 día hábil L-V;  ENCAJADO = ACOND + 1 (ácidos + 2);
  PT = ENCAJADO (exportación + 3 días hábiles).  Esterilizado no tiene fecha propia: ocurre entre ACOND y ENCAJADO.
  ACTIVO LOTEO (horas) = s/und del 'ESTUDIO DE TIEMPOS 13.01.2026.xlsx' (hoja NYLON Y ST, col. AK) × cantidad / 3600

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


PLAN_OF = ["orden_fabricacion", "fecha_produccion", "item", "codsut", "descripcion", "lote", "cliente", "protocolo", "canal",
           "cant_programada", "cant_pedida", "cant_ingresada", "cant_pendiente", "transf", "pedido", "fecha_entrega", "estado",
           "comentarios", "periodo", "condicion", "fecha_activacion", "rotados", "familia", "subfamilia", "calibre", "familia_cod",
           "horas_std", "fecha_mp", "lotear", "cant_engaste", "fecha_engaste", "cant_acond", "fecha_acond", "asig_a",
           "cant_encajado", "fecha_encajado", "fecha_pt"]


def plan_of(ws) -> pd.DataFrame:
    """Hoja PCP (encabezados en la fila 10): una fila por orden de fabricación con su plan por etapa."""
    filas = ws.iter_rows(min_row=11, max_col=len(PLAN_OF), values_only=True)
    df = pd.DataFrame([f for f in filas if f[0] not in (None, "")], columns=PLAN_OF)
    df["orden_fabricacion"] = df.orden_fabricacion.astype(str).str.strip()
    for c in [c for c in df.columns if c.startswith(("cant_", "horas"))]:
        df[c] = pd.to_numeric(df[c], errors="coerce")
    for c in ("fecha_engaste", "fecha_acond", "fecha_encajado", "fecha_pt", "fecha_produccion"):
        df[c] = pd.to_datetime(df[c], errors="coerce").dt.date
    df["condicion"] = df.condicion.astype(str).str.strip().str.upper()
    df["s_und_std"] = (df.horas_std * 3600 / df.cant_pedida).where(df.cant_pedida > 0)
    df["licitacion_mexico"] = df.cliente.astype(str).str.upper().str.contains("BIRMEX|INSOMED|IMPOEXPO", regex=True)
    keep = ["orden_fabricacion", "fecha_produccion", "item", "codsut", "descripcion", "cliente", "canal", "pedido", "condicion",
            "familia_cod", "lotear", "cant_programada", "cant_pedida", "horas_std", "s_und_std", "cant_engaste", "fecha_engaste", "cant_acond",
            "fecha_acond", "cant_encajado", "fecha_encajado", "fecha_pt", "licitacion_mexico"]
    return df[df.condicion != "ANULADO"][keep].reset_index(drop=True)


def plan_etapa_dia(of: pd.DataFrame) -> pd.DataFrame:
    """Pendiente programado por día y etapa (lo que PCP espera que salga ese día y aún no ingresó)."""
    partes = []
    for etapa, cant, fecha in (("ENGASTE", "cant_engaste", "fecha_engaste"), ("ACONDICIONADO", "cant_acond", "fecha_acond"),
                               ("ENCAJADO", "cant_encajado", "fecha_encajado")):
        x = of[of[fecha].notna() & (of[cant] > 0)]
        g = x.groupby(fecha).agg(cantidad=(cant, "sum"), ordenes=("orden_fabricacion", "nunique"),
                                 licitacion=(cant, lambda s: s[x.loc[s.index, "licitacion_mexico"]].sum())).reset_index()
        if etapa == "ENGASTE":  # horas estándar de lo programado en engaste ese día
            g["horas_std"] = x.groupby(fecha).apply(lambda d: (d.s_und_std * d[cant]).sum() / 3600, include_groups=False).values
        partes.append(g.rename(columns={fecha: "fecha"}).assign(etapa=etapa))
    return pd.concat(partes, ignore_index=True)[["fecha", "etapa", "cantidad", "ordenes", "licitacion", "horas_std"]]


def segmento(canal, licitacion_mexico) -> str:
    """LICITACION_MX (Birmex/Insomed/Impoexpo), LICITACION_OTRAS (canal Licitaciones) o REGULAR (el resto)."""
    if bool(licitacion_mexico):
        return "LICITACION_MX"
    return "LICITACION_OTRAS" if _txt(canal).startswith("LICITACION") else "REGULAR"


def meta_pcp_dia(of: pd.DataFrame) -> pd.DataFrame:
    """Lo que PCP programó por día y etapa = Σ Cantidad Programada de las OF cuya fecha ENGASTE / ACOND, / ENCAJADO es
    ese día (misma regla que MetaEngaste y MetaAcondicionado de los Power BI de Producción). Si PCP re-fecha una OF
    atrasada, sale del día original: la meta de días pasados es la del PCP vigente, igual que en Power BI."""
    cols = ["fecha", "etapa", "segmento", "canal", "cantidad", "ordenes"]
    if of is None or of.empty:
        return pd.DataFrame(columns=cols)
    of = of.copy()
    cant = pd.to_numeric(of.get("cant_programada"), errors="coerce") if "cant_programada" in of else None
    of["cant_meta"] = cant.fillna(pd.to_numeric(of.cant_pedida, errors="coerce")) if cant is not None else of.cant_pedida
    of["segmento"] = [segmento(c, l) for c, l in zip(of.canal, of.licitacion_mexico)]
    partes = []
    for etapa, fecha in (("ENGASTE", "fecha_engaste"), ("ACONDICIONADO", "fecha_acond"), ("ENCAJADO", "fecha_encajado")):
        x = of[pd.notna(of[fecha]) & (of.cant_meta > 0)]
        g = x.groupby([fecha, "segmento", "canal"]).agg(cantidad=("cant_meta", "sum"),
                                                        ordenes=("orden_fabricacion", "nunique")).reset_index()
        partes.append(g.rename(columns={fecha: "fecha"}).assign(etapa=etapa))
    out = pd.concat(partes, ignore_index=True)
    out["fecha"] = pd.to_datetime(out.fecha).dt.date
    return out[cols]


def leer_pcp(path) -> dict[str, pd.DataFrame]:
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    nombres = {_txt(n): n for n in wb.sheetnames}
    return {
        "plan_engaste_dia": plan_engaste(wb[nombres["PROGRAMACION"]]),
        "real_operacion_dia": real_operacion(wb[nombres["INGRESOS"]]),
        "lotes_pcp": lotes(wb[nombres["BD"]]),
        "plan_pcp_of": (of := plan_of(wb[nombres["PCP"]])),
        "meta_pcp_dia": meta_pcp_dia(of),
    }


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    t = leer_pcp(sys.argv[1])
    p = t["plan_engaste_dia"]
    print(p.pivot_table(index="concepto", columns="fecha", values="valor", aggfunc="sum").to_string())
    r = t["real_operacion_dia"]
    print(r[r.fecha >= dt.date(2026, 10, 20)].pivot_table(index="fecha", columns="operacion", values="cantidad", aggfunc="sum").to_string())
    lt = t["lotes_pcp"]
    print(len(lt), "lotes;", lt.condicion.value_counts().head(6).to_dict())
