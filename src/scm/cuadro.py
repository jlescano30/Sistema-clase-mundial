"""Lector de 'cuadro_margenes_mexico ok.xlsx', hoja 'Diseño vista general'.

Busca cada tabla por su TÍTULO (no por número de fila), porque Comercial agrega o mueve filas:
  DISTRIBUCIÓN TOTAL · DISTRIBUCIÓN 1° ENTREGA (5 ENE) · DISTRIBUCIÓN RESTANTE 2027 · DISTRIBUCIÓN RESTANTE 2028
y el bloque 'Plan de fabricación' (Unidades nov / Unidades dic / Hay backlog).
"""
from __future__ import annotations

import unicodedata

import openpyxl

HOJA = "Diseño vista general"


def _t(v) -> str:
    return unicodedata.normalize("NFKD", str(v or "")).encode("ascii", "ignore").decode().strip().upper()


def _num(v) -> float:
    return float(v) if isinstance(v, (int, float)) else 0.0


def _fila_titulo(ws, *palabras) -> int:
    for r in range(1, ws.max_row + 1):
        t = _t(ws.cell(r, 1).value)
        if t.startswith("DISTRIBUCI") and all(p in t for p in palabras):
            return r
    raise ValueError(f"No encuentro la tabla con título {palabras} en '{HOJA}'")


def _pivot(ws, titulo: int) -> dict:
    hdr = next(r for r in range(titulo, titulo + 10) if _t(ws.cell(r, 1).value) == "MARCA")
    cols = [c for c in range(5, ws.max_column + 1) if ws.cell(hdr, c).value not in (None, "") and _t(ws.cell(hdr, c).value) != "TOTAL GENERAL"]
    c_tot = next(c for c in range(5, ws.max_column + 1) if _t(ws.cell(hdr, c).value) == "TOTAL GENERAL")
    filas, marca, r = [], None, hdr + 1
    while not _t(ws.cell(r, 1).value).startswith("TOTAL GENERAL"):
        marca = ws.cell(r, 1).value or marca
        filas.append({"marca": marca, "familia": ws.cell(r, 2).value,
                      "valores": [_num(ws.cell(r, c).value) for c in cols], "total": _num(ws.cell(r, c_tot).value)})
        r += 1
    return {"calibres": [str(ws.cell(hdr, c).value) for c in cols], "filas": filas,
            "total_calibre": [_num(ws.cell(r, c).value) for c in cols], "total": _num(ws.cell(r, c_tot).value)}


def _mensual(ws, titulo: int) -> dict:
    hdr = next(r for r in range(titulo, titulo + 10) if _t(ws.cell(r, 3).value).startswith("PENDIENTE TOTAL"))
    c_ini = next(c for c in range(4, 10) if _t(ws.cell(hdr, c).value).startswith(("ENE", "ENERO")))
    meses_cols = list(range(c_ini, c_ini + 12))
    filas, marca, r = [], None, hdr + 1
    while ws.cell(r, 2).value not in (None, ""):
        marca = ws.cell(r, 1).value or marca
        filas.append({"marca": marca, "familia": ws.cell(r, 2).value, "pendiente_total": _num(ws.cell(r, 3).value),
                      "pendiente_anio": _num(ws.cell(r, 4).value), "peso": _num(ws.cell(r, 5).value),
                      "meses": [_num(ws.cell(r, c).value) for c in meses_cols]})
        r += 1
    tot = [sum(f["meses"][i] for f in filas) for i in range(12)]
    return {"meses": [str(ws.cell(hdr, c).value) for c in meses_cols], "filas": filas, "total_mes": tot, "total": sum(tot)}


def _valor(ws, etiqueta: str) -> float:
    for r in range(1, ws.max_row + 1):
        if _t(ws.cell(r, 1).value).startswith(etiqueta):
            return _num(ws.cell(r, 2).value)
    return 0.0


def leer(path) -> dict:
    ws = openpyxl.load_workbook(path, data_only=True)[HOJA]
    return {
        "total": _pivot(ws, _fila_titulo(ws, "TOTAL")),
        "primera": _pivot(ws, _fila_titulo(ws, "ENTREGA")),
        "r2027": _mensual(ws, _fila_titulo(ws, "2027")),
        "r2028": _mensual(ws, _fila_titulo(ws, "2028")),
        "regulares": {"nov": _valor(ws, "UNIDADES NOV"), "dic": _valor(ws, "UNIDADES DIC"), "backlog": _valor(ws, "HAY BACKLOG")},
    }


def mix_largo(c: dict) -> list[tuple]:
    """(entrega, marca, familia, calibre, unidades) para la hoja mix_licitacion del Excel de inputs."""
    out = []
    for f in c["primera"]["filas"]:
        out += [("1A_2027-01-05", f["marca"], f["familia"], cal, v) for cal, v in zip(c["primera"]["calibres"], f["valores"]) if v]
    tot = {f["familia"]: f["total"] for f in c["total"]["filas"]}
    for anio in ("2027", "2028"):
        pend = {f["familia"]: f["pendiente_anio"] for f in c[f"r{anio}"]["filas"]}
        for f in c["total"]["filas"]:
            if pend.get(f["familia"]) and tot[f["familia"]]:
                out += [(anio, f["marca"], f["familia"], cal, round(pend[f["familia"]] * v / tot[f["familia"]], 1))
                        for cal, v in zip(c["total"]["calibres"], f["valores"]) if v]
    return out
