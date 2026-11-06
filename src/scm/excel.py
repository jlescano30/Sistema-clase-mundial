"""Escritura de Excel con una tabla de Excel por hoja (legible por Power Query, SheetJS y el pipeline)."""
from __future__ import annotations

from pathlib import Path

import openpyxl
import pandas as pd
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.table import Table, TableStyleInfo


def write_tables(path: Path, hojas: dict[str, pd.DataFrame]) -> None:
    """Escritura atómica: se arma en un archivo temporal y se reemplaza al final. Si el proceso se corta a mitad,
    el Excel anterior queda intacto (antes un corte dejaba el .xlsx truncado e ilegible)."""
    import os
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    final, path = path, path.with_name(f".{path.stem}.tmp{path.suffix}")
    try:
        _escribir(path, hojas)
        os.replace(path, final)
    finally:
        if path.exists():
            path.unlink()


def _escribir(path: Path, hojas: dict[str, pd.DataFrame]) -> None:
    with pd.ExcelWriter(path, engine="openpyxl", date_format="YYYY-MM-DD", datetime_format="YYYY-MM-DD") as xw:
        for name, df in hojas.items():
            df.to_excel(xw, sheet_name=name, index=False)
    wb = openpyxl.load_workbook(path)
    for name, df in hojas.items():
        ws = wb[name]
        ncols, nrows = max(len(df.columns), 1), max(len(df), 1) + 1
        t = Table(displayName=f"t_{name}", ref=f"A1:{get_column_letter(ncols)}{nrows}")
        t.tableStyleInfo = TableStyleInfo(name="TableStyleMedium2", showRowStripes=True)
        ws.add_table(t)
        for i, col in enumerate(df.columns, 1):
            ws.column_dimensions[get_column_letter(i)].width = max(11, min(48, len(str(col)) + 4))
        ws.freeze_panes = "A2"
    wb.save(path)


def read_tables(path: Path) -> dict[str, pd.DataFrame]:
    return pd.read_excel(path, sheet_name=None)
