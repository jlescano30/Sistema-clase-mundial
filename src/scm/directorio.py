"""Página de Directorio: Proyecto México 1.ª entrega (05/01) + regulares nov/dic, ¿llegamos?, brecha diaria
desde el lunes, simulador de todo el flujo, personal (Satélite) y cumplimiento según PCP.

Fuentes (todas locales o del Gold; la descarga directa de SharePoint usa scm.sharepoint cuando hay sesión):
  · cuadro_margenes_mexico ok.xlsx  -> hoja «Diseño vista general» (1.ª entrega y total por familia × calibre)
  · Gold de la Torre                -> avance por día, etapa y segmento (fact_semana_dia), engaste por turno,
                                       productividad por proceso (agg_personal_proceso), OF del PCP (plan_pcp_of)
  · inputs_scm.xlsx                 -> engaste real por OF (produccion_real), para «qué va y qué no va»
  · ReporteAsignacion *.xlsx        -> asignados y asistencia por centro de costo (Satélite › Asignación personal)
  · EVOLUCION_DIARIA_PROBADORES.xlsx-> unidades probadas por probador y día
  · config/directorio_pcp.json      -> foto del REPORTE DE BACKLOG del PCP (cuando el PCP local está desactualizado)

Uso:  python -m scm.directorio --hoy 2026-11-06 --salida "<carpeta>/Directorio_Plan_Mexico_2026-11-06.html"
Los nombres de personas NO se publican: solo conteos por centro de costo.
"""
from __future__ import annotations

import argparse
import base64
import datetime as dt
import glob
import json
import os
import sys
from pathlib import Path

import pandas as pd

from scm.store import ROOT, GoldStore, registros

DATOS = Path(os.environ.get("SCM_DATOS", ROOT.parent / "Sistema Produccion Clase Mundial" / "Proyecto Mexico"))
LOGO_URL = "/static/assets/logo_largo.png"


def _num(v):
    try:
        f = float(v)
        return None if pd.isna(f) else f
    except (TypeError, ValueError):
        return None


def cuadro(path: Path) -> dict:
    """Bloques «DISTRIBUCIÓN TOTAL» y «DISTRIBUCIÓN 1° ENTREGA» de la hoja Diseño vista general."""
    if not path.exists():
        return {}
    v = pd.read_excel(path, sheet_name="Diseño vista general", header=None)
    out = {"archivo": path.name, "modificado": dt.datetime.fromtimestamp(path.stat().st_mtime).strftime("%Y-%m-%d %H:%M")}
    col0 = v[0].fillna("").astype(str).str.upper()  # pandas 3: astype(str) deja los vacíos como NaN
    for clave, patron in (("total", "DISTRIBUCIÓN TOTAL"), ("primera", "1° ENTREGA")):
        ini = next((i for i, s in col0.items() if patron in s), None)
        if ini is None:
            continue
        hdr = next(i for i in range(ini, ini + 6) if str(v.iat[i, 0]).strip().lower() == "marca")
        cal = {c: str(v.iat[hdr, c]).strip() for c in range(4, v.shape[1]) if str(v.iat[hdr, c]).strip() not in ("", "nan")}
        filas, marca = [], None
        for i in range(hdr + 1, hdr + 12):
            a, fam = str(v.iat[i, 0]).strip(), str(v.iat[i, 1]).strip()
            if a.lower().startswith("total"):
                out[clave] = {"total": _num(v.iat[i, [c for c, n in cal.items() if n.lower().startswith("total")][0]]),
                              "calibres": [n for n in cal.values() if not n.lower().startswith("total")], "filas": filas}
                break
            if a not in ("", "nan"):
                marca = a
            if fam in ("", "nan"):
                continue
            filas.append({"marca": marca, "familia": fam,
                          **{n: _num(v.iat[i, c]) for c, n in cal.items()}})
    return out


def personal(path: Path | None) -> dict:
    """Asignados y asistentes por centro de costo y día (planta Suturas). Asistió = tiene hora de ingreso."""
    if path is None or not path.exists():
        return {}
    L = pd.read_excel(path, sheet_name="Reporte listado Personal", header=2)
    L = L[L["Area"].astype(str).str.upper() == "PLANTA SUTURAS"].copy()
    L["asistio"] = L["Ingreso"].notna() & (L["Ingreso"].astype(str).str.strip() != "")
    L["fecha"] = pd.to_datetime(L["Fecha"], errors="coerce").dt.date
    g = (L.groupby(["Centro de Proceso", "Centro de Costo", "fecha"])
          .agg(asignados=("Cod. Persona", "nunique"), asistieron=("asistio", "sum")).reset_index()
          .rename(columns={"Centro de Proceso": "proceso", "Centro de Costo": "centro_costo"}))
    return {"archivo": path.name, "modificado": dt.datetime.fromtimestamp(path.stat().st_mtime).strftime("%Y-%m-%d %H:%M"),
            "filas": registros(g)}


def probadores(path: Path) -> dict:
    if not path.exists():
        return {}
    b = pd.read_excel(path, sheet_name="BD", header=0)
    b["fecha"] = pd.to_datetime(b["Fecha"], errors="coerce").dt.date
    b = b.dropna(subset=["fecha"])
    con = b[b["UBICACIÓN"].notna()]  # probadores identificados con código y planta
    d = (con.groupby(["fecha", "UBICACIÓN"]).agg(unidades=("Cant.", "sum"), probadores=("Cod. Prob.", "nunique")).reset_index()
           .rename(columns={"UBICACIÓN": "planta"}))
    t = b.groupby(["fecha", "TURNO"]).agg(unidades=("Cant.", "sum")).reset_index().rename(columns={"TURNO": "turno"})
    tasa = float(d.unidades.sum() / d.probadores.sum()) if d.probadores.sum() else None
    return {"archivo": path.name, "por_planta": registros(d), "por_turno": registros(t), "und_probador_dia": tasa}


def estado_of_mexico(of: pd.DataFrame, real: pd.DataFrame | None, hoy: dt.date, desde: dt.date = dt.date(2026, 11, 2)) -> dict:
    """¿Qué va y qué no va? OF de la hoja PCP vs engaste real por OF."""
    if of is None or of.empty:
        return {}
    of = of.copy()
    of["fecha_engaste"] = pd.to_datetime(of.fecha_engaste, errors="coerce").dt.date
    of["prog"] = pd.to_numeric(of.cant_programada, errors="coerce").fillna(pd.to_numeric(of.cant_pedida, errors="coerce")).fillna(0)
    eng, corte = {}, hoy - dt.timedelta(days=1)
    if real is not None and len(real):
        eng = real.groupby(real.OrdenFabricacion.astype(str).str.strip()).Cantidad.sum().to_dict()
        por_dia = real.groupby(pd.to_datetime(real.Fecha).dt.date).Cantidad.sum()
        completos = por_dia[por_dia >= 0.3 * por_dia.tail(10).median()]
        corte = min(corte, completos.index.max()) if len(completos) else corte  # último día con registro completo
    of["engastado"] = of.orden_fabricacion.astype(str).str.strip().map(eng).fillna(0)
    # solo lo que toca desde el lunes del control (las OF anteriores ya se revisaron en su semana)
    of = of[of.fecha_engaste.isna() | (of.fecha_engaste >= desde)]

    def est(r):
        f = r.fecha_engaste
        if f is None or pd.isna(f):
            return "Sin fecha de engaste en PCP"
        if f >= hoy:
            return "Programado (aún no toca)"
        if f > corte:
            return "Sin registro real aún"
        if r.engastado >= 0.95 * r.prog:
            return "Va: engastado"
        if r.engastado > 0:
            return "Parcial: atrasado"
        return "No va: debió engastarse y no empezó"
    of["estado"] = of.apply(est, axis=1)
    of["segmento"] = of.apply(lambda r: "Licitación México" if bool(r.licitacion_mexico) else
                              ("Otras licitaciones" if str(r.canal).strip().lower().startswith("licit") else "Regulares"), axis=1)
    res = (of.groupby(["segmento", "estado"]).agg(ordenes=("orden_fabricacion", "nunique"), programado=("prog", "sum"),
                                                  engastado=("engastado", "sum")).reset_index())
    mx = of[of.licitacion_mexico.astype(bool)].sort_values(["fecha_engaste", "prog"], ascending=[True, False])
    cols = ["orden_fabricacion", "descripcion", "codsut", "fecha_engaste", "prog", "engastado", "estado"]
    return {"resumen": registros(res), "mexico": registros(mx[[c for c in cols if c in mx]].head(40)),
            "mexico_total": {"ordenes": int(mx.orden_fabricacion.nunique()), "programado": float(mx.prog.sum())},
            "corte_real": str(corte)}


def construir(hoy: dt.date) -> dict:
    t = GoldStore().tablas()
    sem = t.get("fact_semana_dia", pd.DataFrame())
    turnos = t.get("fact_engaste_turno_dia", pd.DataFrame())
    pers_proc = t.get("agg_personal_proceso", pd.DataFrame())
    try:
        real = pd.read_excel(ROOT / "data" / "input" / "inputs_scm.xlsx", sheet_name="produccion_real")
    except Exception:  # sin inputs locales no hay detalle por OF
        real = None
    asig = sorted(glob.glob(str(DATOS / "ReporteAsignacion*.xlsx")), key=os.path.getmtime)
    snap = ROOT / "config" / "directorio_pcp.json"
    arch = t.get("dim_archivos_entrada", pd.DataFrame())
    return {
        "hoy": str(hoy), "generado": dt.datetime.now().strftime("%Y-%m-%d %H:%M"),
        "cuadro": cuadro(DATOS / "cuadro_margenes_mexico ok.xlsx"),
        "avance": registros(sem[pd.to_datetime(sem.fecha) >= "2026-11-02"]) if len(sem) else [],
        "turnos": registros(turnos[pd.to_datetime(turnos.fecha) >= "2026-11-02"]) if len(turnos) else [],
        "procesos": registros(pers_proc) if len(pers_proc) else [],
        "personal": personal(Path(asig[-1]) if asig else None),
        "probadores": probadores(DATOS / "EVOLUCION_DIARIA_PROBADORES.xlsx"),
        "pcp_of": estado_of_mexico(t.get("plan_pcp_of"), real, hoy),
        "pcp_foto": json.loads(snap.read_text(encoding="utf-8")) if snap.exists() else {},
        "archivos": registros(arch) if len(arch) else [],
    }


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--hoy", default=str(dt.date.today()))
    ap.add_argument("--salida", default=str(ROOT / "data" / "gold" / "directorio.html"))
    a = ap.parse_args()
    datos = construir(dt.date.fromisoformat(a.hoy))
    html = (ROOT / "dashboard" / "directorio.html").read_text(encoding="utf-8")
    torre = (ROOT / "dashboard" / "torre.html").read_text(encoding="utf-8")  # mismo estilo visual que la Torre
    html = html.replace("/*__CSS__*/", torre.split("<style>", 1)[1].split("</style>", 1)[0])
    logo = base64.b64encode((ROOT / "dashboard" / "assets" / "logo_largo.png").read_bytes()).decode()
    html = html.replace(LOGO_URL, f"data:image/png;base64,{logo}")
    html = html.replace("/*__DATA__*/null", json.dumps(datos, ensure_ascii=False, allow_nan=False, default=str).replace("</", "<\\/"))
    Path(a.salida).write_text(html, encoding="utf-8")
    print("OK", a.salida)


if __name__ == "__main__":
    main()
