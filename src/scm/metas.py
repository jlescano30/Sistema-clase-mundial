"""Meta del periodo 02/11/2026 – 04/01/2027 (PT para entregar el 05/01/2027).

Fuente oficial: Excel «01.Original» de SharePoint (Torre de control › Seguimiento operativo › Proceso productivo),
hoja General, bloque «Resumen» (filas Mexico … Gran total). Si el Excel no está en la carpeta, se usan los valores
confirmados por Gerencia el 13/11/2026 (DEFECTO), que son los mismos del Excel a esa fecha.
"""
from __future__ import annotations

import re
import unicodedata
from pathlib import Path

# (clave, etiqueta en el Excel, nombre en el tablero, meta por defecto)
COMPONENTES = [
    ("mexico", "mexico", "Proyecto México · 1.ª entrega", 5_912_912),
    ("nov_nac", "nov nacional", "Noviembre · nacional", 575_000),
    ("nov_exp", "nov exportaciones", "Noviembre · exportación", 1_243_000),
    ("dic_nac", "dic nacional", "Diciembre · nacional", 599_000),
    ("dic_exp", "dic exportaciones", "Diciembre · exportación", 1_013_000),
    ("imprevistos", "imprevistos", "Imprevistos + oportunidades", 350_000),
]
DEFECTO = {k: v for k, _, _, v in COMPONENTES}
TOTAL_DEFECTO = sum(DEFECTO.values())  # 9,692,912
ENGASTE_PERU, ENGASTE_CHINA = 7_342_912, 2_350_000  # 01.Original filas 85-86 (el resto del total se engasta en China)


def _txt(v) -> str:
    s = unicodedata.normalize("NFKD", str(v or "")).encode("ascii", "ignore").decode().lower()
    return re.sub(r"\s+", " ", s).strip()


def leer_original(ruta: Path) -> dict | None:
    """{clave: meta, 'total': gran total} desde la hoja General de 01.Original; None si no se puede leer."""
    try:
        import openpyxl
        ws = openpyxl.load_workbook(ruta, data_only=True, read_only=True)["General"]
    except Exception:
        return None
    filas = list(ws.iter_rows(min_row=1, max_row=min(ws.max_row or 200, 250), max_col=4, values_only=True))
    # el bloque «Resumen»: la ÚLTIMA aparición de cada etiqueta con un número en la columna B
    out = {}
    for fila in filas:
        if not fila or len(fila) < 2:
            continue
        etiqueta, valor = _txt(fila[0]), fila[1]
        if not isinstance(valor, (int, float)):
            continue
        for k, et, _, _ in COMPONENTES:
            if etiqueta == et or (k == "imprevistos" and etiqueta.startswith("imprevistos")):
                out[k] = float(valor)
        if etiqueta == "gran total":
            out["total"] = float(valor)
    if not all(k in out for k in DEFECTO):
        return None
    return out


def metas(carpeta: Path | None = None) -> dict:
    """{'componentes': [{id, nombre, meta}], 'total', 'fuente'}."""
    leido = None
    if carpeta is not None:
        cand = sorted(Path(carpeta).glob("01*riginal*.xls[xm]"))
        leido = leer_original(cand[0]) if cand else None
    valores = {k: (leido or DEFECTO)[k] for k in DEFECTO}
    total = sum(valores.values())
    fuente = ("Excel 01.Original (SharePoint), hoja General · Resumen" if leido
              else "Valores de 01.Original al 13/11/2026 (sin el Excel en la carpeta)")
    if leido and leido.get("total") and abs(leido["total"] - total) > 1:
        fuente += f" · ojo: el Gran total del Excel ({leido['total']:,.0f}) no es la suma de sus filas ({total:,.0f})"
    return {"componentes": [{"id": k, "nombre": n, "meta": valores[k]} for k, _, n, _ in COMPONENTES],
            "total": total, "fuente": fuente, "engaste_peru": ENGASTE_PERU, "engaste_china": ENGASTE_CHINA}
