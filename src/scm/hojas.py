"""Convierte TODAS las pestañas de un Excel (UNIFICADO PCP.xlsm, cuadro_margenes_mexico ok.xlsx...) en tablas.

Cada hoja -> data/bronze/sharepoint/<archivo>/<hoja>.parquet (+ .csv si se pide) y un _indice.csv con: hoja, filas,
columnas, fila de encabezado detectada y primeras columnas. Lee valores (no fórmulas): lo mismo que se ve en Excel.
Es la capa Bronze "tal cual": las tablas de negocio (plan_pcp_of, meta_pcp_dia, mix_licitacion...) salen de pcp.py
y cuadro.py; esto sirve para auditar, consultar cualquier pestaña y cargarla a SQL sin tocar el Excel.

Uso: python -m scm.hojas "<archivo.xlsx|xlsm>" [--destino data/bronze/sharepoint] [--csv]
"""
from __future__ import annotations

import argparse
import re
import sys
import unicodedata
from pathlib import Path

import openpyxl
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
DESTINO = ROOT / "data" / "bronze" / "sharepoint"
MAX_COLS = 200
MAX_FILAS = 100_000   # hojas con formato hasta la fila 1 048 576 (INICIO): se corta y se avisa en el índice
CORTE_VACIAS = 2_000  # tras 2 000 filas vacías seguidas se asume fin de datos


def _slug(s: str) -> str:
    s = unicodedata.normalize("NFKD", str(s)).encode("ascii", "ignore").decode()
    return re.sub(r"[^A-Za-z0-9]+", "_", s).strip("_").lower() or "hoja"


def _vacia(v) -> bool:
    return v is None or (isinstance(v, str) and not v.strip())


def _fila_encabezado(filas: list[tuple]) -> int:
    """De las 30 primeras filas, la que tiene más textos cortos (≥3; p. ej. la fila 10 de la hoja PCP)."""
    mejor, n_mejor = 0, 2
    for i, f in enumerate(filas[:30]):
        n = sum(isinstance(v, str) and 0 < len(v.strip()) <= 60 for v in f)
        if n > n_mejor:
            mejor, n_mejor = i, n
    return mejor


def hoja_a_tabla(ws) -> tuple[pd.DataFrame, int, bool]:
    filas, vacias, cortada = [], 0, False
    for r in ws.iter_rows(values_only=True):
        f = tuple(r[:MAX_COLS])
        if all(_vacia(v) for v in f):
            vacias += 1
            if vacias >= CORTE_VACIAS:
                break
            continue
        vacias = 0
        filas.append(f)
        if len(filas) >= MAX_FILAS:
            cortada = True
            break
    if not filas:
        return pd.DataFrame(), 0, False
    h = _fila_encabezado(filas)
    ancho = max(len(f) for f in filas)
    hdr, vistos = [], {}
    for j in range(ancho):
        v = filas[h][j] if j < len(filas[h]) else None
        n = re.sub(r"\s+", " ", str(v)).strip() if v not in (None, "") else f"col_{j + 1}"
        vistos[n] = vistos.get(n, 0) + 1
        hdr.append(n if vistos[n] == 1 else f"{n}_{vistos[n]}")
    cuerpo = [list(f) + [None] * (ancho - len(f)) for f in filas[h + 1:]]
    df = pd.DataFrame(cuerpo, columns=hdr)
    df = df.loc[:, df.notna().any()]  # columnas totalmente vacías fuera
    # parquet necesita un tipo por columna: lo mixto (texto + número + fecha) se guarda como texto
    for c in df.columns:
        tipos = {type(v) for v in df[c].dropna()}
        if len(tipos) > 1:
            df[c] = df[c].map(lambda v: None if v is None else str(v))
    return df, h + 1, cortada


def exportar(path, destino: Path = DESTINO, csv: bool = False) -> pd.DataFrame:
    path = Path(path)
    out = Path(destino) / _slug(path.stem)
    out.mkdir(parents=True, exist_ok=True)
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    indice = []
    for nombre in wb.sheetnames:
        ws = wb[nombre]
        try:
            df, fila_hdr, cortada = hoja_a_tabla(ws)
        except Exception as e:  # una hoja rara no debe frenar las demás
            indice.append((nombre, None, None, None, f"ERROR: {e}", ""))
            continue
        archivo = out / f"{_slug(nombre)}.parquet"
        if len(df):
            df.to_parquet(archivo, index=False)
            if csv:
                df.to_csv(archivo.with_suffix(".csv"), index=False, encoding="utf-8-sig")
        indice.append((nombre, len(df), df.shape[1], fila_hdr, ", ".join(map(str, df.columns[:8]))[:160],
                       f"cortada en {MAX_FILAS:,} filas" if cortada else ""))
    wb.close()
    idx = pd.DataFrame(indice, columns=["hoja", "filas", "columnas", "fila_encabezado", "primeras_columnas", "aviso"])
    idx.insert(0, "archivo", path.name)
    idx.to_csv(out / "_indice.csv", index=False, encoding="utf-8-sig")
    return idx


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("archivos", nargs="+")
    ap.add_argument("--destino", default=str(DESTINO))
    ap.add_argument("--csv", action="store_true")
    a = ap.parse_args(argv)
    for f in a.archivos:
        print(exportar(f, Path(a.destino), a.csv).to_string(index=False))
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
