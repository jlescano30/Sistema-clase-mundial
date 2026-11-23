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
    etiquetas = [_txt(f[0]) if f else "" for f in filas]
    # SOLO el bloque «Resumen»: desde la celda «Resumen» hasta «Gran total». Debajo hay otros cuadros
    # («Objetivo» Noviembre / Diciembre, porcentajes) que también tienen filas «Mexico» y no son la meta (23/11).
    ini = next((i for i, e in enumerate(etiquetas) if e == "resumen"), 0)
    fin = next((i for i in range(ini, len(filas)) if etiquetas[i] == "gran total"), len(filas) - 1)
    out = {}
    for fila, etiqueta in zip(filas[ini:fin + 1], etiquetas[ini:fin + 1]):
        if not fila or len(fila) < 2 or isinstance(fila[1], bool) or not isinstance(fila[1], (int, float)):
            continue
        valor = float(fila[1])
        for k, et, _, _ in COMPONENTES:
            if k not in out and (etiqueta == et or (k == "imprevistos" and etiqueta.startswith("imprevistos"))):
                out[k] = valor
        if etiqueta == "gran total":
            out["total"] = valor
    if not all(k in out for k in DEFECTO) or any(0 < out[k] < 1 for k in DEFECTO):  # un % no es una meta en und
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


# ------------------------------------------------------------------ simulador de 01.Original (hoja Datos)
# Fila 7 = proceso (ENGASTE, ENRROLLADO, …), fila 8 = columna («Meta … x Dia», «Meta … Acum.», «Personas … x Dia»),
# desde la fila 9 un día por fila. Es el plan día a día de la Gerencia hasta la 1.ª entrega.
PLAN_PROCESOS = [  # (id, rótulo en la fila 7, nombre en el Directorio)
    ("engaste", "engaste", "Engaste"), ("acondicionado", "enrrollado", "Enrollado (acondicionado)"),
    ("sobre_neumatico", "sobre neumatico", "Sobre neumático"), ("sobre_manual", "sobre manual", "Sobre manual"),
    ("secado", "secado", "Secado"), ("esterilizado", "esterilizado", "Esterilizado"),
    ("pt", "encajado", "Encajado (PT)"), ("impresion", "impresion", "Impresión"),
]
_PLAN: dict = {}


def plan_diario(carpeta: Path | None) -> dict:
    """{'procesos': [{id, nombre, meta, dias: {fecha: {dia, acum, personas}}}], 'fuente'} desde 01.Original › Datos.
    Vacío si no está el Excel. Se relee solo si el archivo cambió."""
    import datetime as dt
    cand = sorted(Path(carpeta).glob("01*riginal*.xls[xm]")) if carpeta else []
    if not cand:
        return {"procesos": [], "fuente": "Sin 01.Original en la carpeta de Proceso productivo"}
    ruta = cand[0]
    clave = (str(ruta), ruta.stat().st_mtime)
    if _PLAN.get("clave") == clave:
        return _PLAN["res"]
    try:
        import openpyxl
        ws = openpyxl.load_workbook(ruta, data_only=True, read_only=True)["Datos"]
        filas = list(ws.iter_rows(min_row=1, max_row=min(ws.max_row or 120, 200), max_col=60, values_only=True))
    except Exception as ex:
        return {"procesos": [], "fuente": f"No se pudo leer 01.Original › Datos: {str(ex)[:120]}"}
    f7 = next((i for i, r in enumerate(filas) if r and any(_txt(v) == "engaste" for v in r)), None)
    if f7 is None:
        return {"procesos": [], "fuente": "01.Original › Datos sin la fila de procesos"}
    grupos, enc = filas[f7], filas[f7 + 1]
    cab = {}  # metas de la fila 1 («Meta Engaste» 7 342 912 …)
    for r in filas[:4]:
        for j, v in enumerate(r or ()):
            if isinstance(v, str) and _txt(v).startswith("meta") and j + 1 < len(r) and isinstance(r[j + 1], (int, float)):
                cab.setdefault(_txt(v)[5:].replace("enrrollado", "enrollado"), float(r[j + 1]))
    procesos = []
    for pid, rot, nombre in PLAN_PROCESOS:
        j0 = next((j for j, v in enumerate(grupos) if _txt(v) == rot), None)
        if j0 is None:
            continue
        j1 = next((j for j in range(j0 + 1, len(grupos)) if grupos[j]), len(grupos))
        cols = {_txt(enc[j]): j for j in range(j0, j1) if enc[j]}
        c_dia = next((j for t, j in cols.items() if t.startswith("meta") and t.endswith("x dia")), None)
        c_acu = next((j for t, j in cols.items() if t.startswith("meta") and "acum" in t), None)
        c_per = next((j for t, j in cols.items() if t.startswith("personas")), None)
        dias = {}
        for r in filas[f7 + 2:]:
            f = r[0] if r else None
            if not isinstance(f, (dt.date, dt.datetime)):
                continue
            f = f.date() if isinstance(f, dt.datetime) else f
            v = lambda j: float(r[j]) if j is not None and j < len(r) and isinstance(r[j], (int, float)) else None
            if v(c_dia) is not None or v(c_acu) is not None:
                dias[f] = {"dia": v(c_dia), "acum": v(c_acu), "personas": v(c_per)}
        if dias:
            meta = max((d["acum"] or 0) for d in dias.values())
            procesos.append({"id": pid, "nombre": nombre, "meta": meta, "dias": dias})
    res = {"procesos": procesos, "fuente": f"Excel 01.Original (SharePoint), hoja Datos · {dt.datetime.fromtimestamp(ruta.stat().st_mtime):%d/%m %H:%M}"}
    _PLAN.update(clave=clave, res=res)
    return res


def responsables(carpeta: Path | None) -> list[dict]:
    """[{codigo, proceso, responsable, meta}] de 01.Original › Procesos (columnas Nombre de Proceso / Responsable / Meta).
    Lo usa Wilson para «¿quién es el líder de engaste?». Los nombres se responden localmente: nunca se envían al modelo de IA."""
    cand = sorted(Path(carpeta).glob("01*riginal*.xls[xm]")) if carpeta else []
    if not cand:
        return []
    try:
        import openpyxl
        ws = openpyxl.load_workbook(cand[0], data_only=True, read_only=True)["Procesos"]
        filas = list(ws.iter_rows(min_row=1, max_row=40, max_col=6, values_only=True))
    except Exception:
        return []
    fh = next((i for i, r in enumerate(filas) if r and any(_txt(v) == "responsable" for v in r)), None)
    if fh is None:
        return []
    cr = next(j for j, v in enumerate(filas[fh]) if _txt(v) == "responsable")
    out = []
    for r in filas[fh + 1:]:
        if not r or r[0] is None or r[cr - 1] is None:
            if out:
                break
            continue
        resp = str(r[cr] or "").strip(" -")
        out.append({"codigo": str(r[0]).strip(), "proceso": str(r[cr - 1]).strip(), "responsable": resp or None,
                    "meta": r[cr + 1] if len(r) > cr + 1 and isinstance(r[cr + 1], (int, float)) else None})
    return out
