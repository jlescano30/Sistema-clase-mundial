"""Ingesta diaria -> actualiza las hojas operativas de data/input/inputs_scm.xlsx.

Diario (recomendado):   python -m scm.ingest --hub --pcp <UNIFICADO PCP.xlsm> --control <Control_Diario_Produccion.xlsx>
                        --hub lee los CSV del Hub de Datos (asistencia, engaste, PT); por defecto SCM_HUB_DIR
Solo archivos:          python -m scm.ingest --asignacion <ReporteAsignacion.xlsx> --pcp <UNIFICADO PCP.xlsm>
Producción (Lakehouse): python -m scm.ingest --fuente sql      (lee Gold/Silver en 60.28 y el PCP desde SharePoint)

Power BI de Producción (fuente puente, SQL directo refrescado en el día):
                        --pbix-engaste <LC_Engaste.pbix> --pbix-acond <LC_Acondicionado.pbix>
                        Engaste: por día se queda con la extracción más completa (Hub o Power BI). Acondicionado: registro
                        por actividad (Enrollado, Ensobrado, AluPol) con fecha, que el CSV del Hub no trae.

Satélite directo:       --satelite [AAAA-MM-DD]  ejecuta el SP usp_Satelite_ReporteEngasteDigitador (y el detalle de
                        TBMEngasteDigitador) desde esa fecha (por defecto hub.DESDE) hasta hoy. Es la cifra oficial
                        (día 07:00–06:59): reemplaza al Hub y al Power BI en todos los días que devuelve. Solo lectura.

Reales manuales:        --reales <Reales_Validados.csv>  (fecha, operacion, cantidad, fuente[, nota]) corrige a mano el real
                        de un día y operación (p. ej. acondicionado o PT que aún no está en ninguna fuente). Manda sobre todo.

Hojas que toca: personal, headcount_dia, plan_pcp_dia, real_operacion_dia, real_operacion_pcp, lotes_pcp,
produccion_real, captura_planta, fuentes_datos, reales_validados.
No toca las hojas de configuración (cfg_*, metas, mix, tasas): esas las mantiene el equipo.
"""
from __future__ import annotations

import argparse
from pathlib import Path

import pandas as pd

from scm import control, headcount, hub, pcp
from scm.excel import read_tables, write_tables

ROOT = Path(__file__).resolve().parents[2]
INPUTS = ROOT / "data" / "input" / "inputs_scm.xlsx"


def actualizar_personal(actual: pd.DataFrame, nuevo: pd.DataFrame) -> pd.DataFrame:
    """Reemplaza al personal ACTUAL por el del día; conserva NUEVOS y los campos manuales (HE, eficiencia histórica)."""
    manual = [c for c in ("hace_horas_extra", "eficiencia_hist", "fecha_ingreso") if c in actual]
    previos = actual[actual.get("tipo", "ACTUAL") == "ACTUAL"].set_index("cod_persona")[manual] if len(actual) else pd.DataFrame()
    nuevo = nuevo.copy()
    nuevo["cod_persona"] = nuevo.cod_persona.astype(str)
    for c in manual:
        if c in previos:
            m = nuevo.cod_persona.map(previos[c].to_dict())
            nuevo[c] = m.where(m.notna(), nuevo.get(c))
    contratados = actual[actual.get("tipo", "ACTUAL") == "NUEVO"] if len(actual) else actual
    return pd.concat([nuevo, contratados], ignore_index=True)


def reemplazar_fechas(hist: pd.DataFrame | None, nuevo: pd.DataFrame, col="fecha") -> pd.DataFrame:
    """Idempotente: si se reingesta un día, se reemplaza (no se duplica)."""
    if hist is None or hist.empty:
        return nuevo
    hist = hist.copy()
    hist[col] = pd.to_datetime(hist[col]).dt.date
    return pd.concat([hist[~hist[col].isin(set(nuevo[col]))], nuevo], ignore_index=True).sort_values(col)


def leer_reales(path: str) -> pd.DataFrame:
    """CSV de reales validados -> fecha, operacion (ENGASTE | ACONDICIONADO | ENROLLADO | PT), cantidad, fuente, nota, eficiencia (opcional)."""
    r = pd.read_csv(path, sep=None, engine="python", encoding="utf-8-sig", comment="#")
    r.columns = [c.strip().lower() for c in r.columns]
    falta = {"fecha", "operacion", "cantidad"} - set(r.columns)
    if falta:
        raise ValueError(f"{path}: faltan columnas {sorted(falta)}")
    r["fecha"] = pd.to_datetime(r.fecha, dayfirst=False).dt.date
    r["operacion"] = r.operacion.astype(str).str.strip().str.upper()
    r["cantidad"] = pd.to_numeric(r.cantidad, errors="coerce")
    for c in ("fuente", "nota"):
        r[c] = r[c].fillna("").astype(str) if c in r else ""
    r["eficiencia"] = pd.to_numeric(r.eficiencia, errors="coerce") if "eficiencia" in r else None
    return r.dropna(subset=["fecha", "cantidad"])[["fecha", "operacion", "cantidad", "fuente", "nota", "eficiencia"]]


def archivos_entrada(a) -> pd.DataFrame:
    """Frescura de cada archivo de entrada (para mostrar en la Torre 'datos al ...')."""
    import datetime as dt
    rutas = []
    if a.hub:
        rutas += [("Hub de Datos", f) for f in sorted(Path(a.hub).glob("*.csv"))]
    for etiqueta, r in (("PCP", a.pcp), ("Control diario", a.control), ("Reales validados", a.reales),
                        ("Cuadro licitación", getattr(a, "cuadro", None)), ("Asignación", a.asignacion)):
        if r:
            rutas.append((etiqueta, Path(r)))
    filas = [(et, f.name, str(f), dt.datetime.fromtimestamp(f.stat().st_mtime).strftime("%Y-%m-%d %H:%M"),
              round(f.stat().st_size / 1e6, 2)) for et, f in rutas if f.exists()]
    return pd.DataFrame(filas, columns=["grupo", "archivo", "ruta", "modificado", "mb"])


def desde_archivos(asignacion: str | None, pcp_path: str | None) -> dict[str, pd.DataFrame]:
    out = {}
    if asignacion:
        p = headcount.leer_reporte_asignacion(asignacion)
        out["headcount_dia"] = headcount.resumen(p)
        out["personal"] = pd.DataFrame({"cod_persona": p.cod_persona, "nombre": p.nombre.astype(str).str.strip(),
                                        "proceso": p.proceso_scm, "rol": p.rol, "turno": p.turno, "tipo": "ACTUAL",
                                        "fecha_ingreso": None, "hace_horas_extra": 0})
    if pcp_path:
        t = pcp.leer_pcp(pcp_path)
        out["plan_pcp_dia"] = t["plan_engaste_dia"]
        out["real_operacion_dia"] = t["real_operacion_dia"]
        out["lotes_pcp"] = t["lotes_pcp"]
        out["plan_pcp_of"] = t["plan_pcp_of"]
        out["meta_pcp_dia"] = t["meta_pcp_dia"]
    return out


def aplicar_pbix(t: dict, nuevo: dict, a) -> None:
    """Empalma los .pbix de Producción sobre el Hub (engaste) y agrega el registro de acondicionado por actividad."""
    from scm import pbix
    filas = []
    if a.pbix_engaste:
        pe, ref = pbix.engaste(a.pbix_engaste)
        pe = pe[pe.Fecha >= pd.Timestamp(hub.DESDE).date()]
        elegido, decision = pbix.elegir_engaste(t.get("produccion_real"), pe)
        t["produccion_real"] = nuevo["produccion_real"] = elegido
        if len(decision):
            t["fuente_engaste_dia"] = decision
        pt = hub.pt_ingresado(a.hub) if a.hub else pd.DataFrame(columns=["fecha", "operacion", "cantidad"])
        t["real_operacion_dia"] = nuevo["real_operacion_dia"] = hub.real_operacion(
            t.get("real_operacion_pcp", t.get("real_operacion_dia")), elegido, pt)
        filas.append(("Power BI", Path(a.pbix_engaste).name, str(a.pbix_engaste), ref))
    if a.pbix_acond:
        ac, ref = pbix.acondicionado(a.pbix_acond)
        ac = ac[ac.fecha >= pd.Timestamp(hub.DESDE).date()]
        g = ac.groupby(["fecha", "orden_fabricacion", "actividad"], as_index=False)[
            ["cantidad", "merma", "seg_reales", "esperada"]].sum(min_count=1)
        t["acond_actividad_dia"] = nuevo["acond_actividad_dia"] = g
        filas.append(("Power BI", Path(a.pbix_acond).name, str(a.pbix_acond), ref))
    if filas:  # en "modificado" va la hora de refresco del informe (lo que importa), no la del archivo
        extra = pd.DataFrame([(g, n, r, (ref.strftime("%Y-%m-%d %H:%M") if ref else ""), round(Path(r).stat().st_size / 1e6, 2))
                              for g, n, r, ref in filas], columns=["grupo", "archivo", "ruta", "modificado", "mb"])
        t["archivos_entrada"] = pd.concat([t.get("archivos_entrada", pd.DataFrame()), extra], ignore_index=True)


def aplicar_satelite(t: dict, nuevo: dict, a) -> None:
    """Engaste oficial de Satélite (SP) encima de Hub / Power BI, por día."""
    import datetime as dt
    from scm import satelite
    if not satelite.configurado():
        print("AVISO: --satelite sin credenciales (SCM_SATELITE_* o SCM_VIVO_* en .env); se usa Hub / Power BI")
        return
    desde = dt.date.fromisoformat(a.satelite)
    sat, tot, aviso = satelite.engaste(desde, dt.date.today())
    if sat.empty:
        print("AVISO: el SP de Satélite no devolvió filas")
        return
    previo = t.get("produccion_real")
    if previo is not None and len(previo):
        previo = previo.assign(Fecha=pd.to_datetime(previo.Fecha).dt.date)
        hub_dia = previo.groupby("Fecha").Cantidad.sum()
        previo = previo[~previo.Fecha.isin(set(sat.Fecha))]  # Satélite manda en los días que trae
    else:
        hub_dia = pd.Series(dtype=float)
    elegido = pd.concat([previo, sat], ignore_index=True) if previo is not None and len(previo) else sat
    t["produccion_real"] = nuevo["produccion_real"] = elegido.sort_values("Fecha").reset_index(drop=True)
    rv = t.get("reales_validados")
    if rv is not None and len(rv):  # el engaste oficial ya es Satélite: los reales manuales de engaste de esos días sobran
        rv = rv.assign(fecha=pd.to_datetime(rv.fecha).dt.date)
        t["reales_validados"] = nuevo["reales_validados"] = rv[~((rv.operacion == "ENGASTE") & rv.fecha.isin(set(sat.Fecha)))]
    t["fuente_engaste_dia"] = pd.DataFrame({"fecha": tot.fecha, "hub": tot.fecha.map(hub_dia), "pbix": None,
                                            "satelite": tot.cantidad, "fuente": "Satélite (SP oficial, día 07:00–06:59)"})
    pt = hub.pt_ingresado(a.hub) if a.hub else pd.DataFrame(columns=["fecha", "operacion", "cantidad"])
    t["real_operacion_dia"] = nuevo["real_operacion_dia"] = hub.real_operacion(
        t.get("real_operacion_pcp", t.get("real_operacion_dia")), t["produccion_real"], pt)
    extra = pd.DataFrame([("Satélite", satelite.SP, "SatelliteCore", dt.datetime.now().strftime("%Y-%m-%d %H:%M"), None)],
                         columns=["grupo", "archivo", "ruta", "modificado", "mb"])
    t["archivos_entrada"] = pd.concat([t.get("archivos_entrada", pd.DataFrame()), extra], ignore_index=True)
    print(f"Satélite: {len(sat)} registros {desde}..hoy · " + ", ".join(f"{d:%d/%m} {c:,.0f}" for d, c in zip(tot.fecha, tot.cantidad))
          + (f" · AVISO: {aviso}" if aviso else ""))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--asignacion")
    ap.add_argument("--pcp")
    ap.add_argument("--hub", nargs="?", const=str(hub.HUB_DEFECTO), help="carpeta con los CSV del Hub de Datos")
    ap.add_argument("--control", help="Control_Diario_Produccion.xlsx que llenan los supervisores")
    ap.add_argument("--reales", help="CSV de reales validados (fecha, operacion, cantidad, fuente)")
    ap.add_argument("--cuadro", help="cuadro_margenes_mexico ok.xlsx (mix de la licitación por familia y calibre)")
    ap.add_argument("--pbix-engaste", help="LC_Engaste.pbix descargado del servicio (datos refrescados)")
    ap.add_argument("--pbix-acond", help="LC_Acondicionado.pbix descargado del servicio (datos refrescados)")
    ap.add_argument("--satelite", nargs="?", const=hub.DESDE, help="engaste oficial desde Satélite (SP), desde AAAA-MM-DD")
    ap.add_argument("--fuente", choices=["archivos", "sql"], default="archivos")
    ap.add_argument("--inputs", default=str(INPUTS))
    a = ap.parse_args()

    if a.fuente == "sql":
        from scm import sources
        nuevo = sources.desde_lakehouse()
    else:
        nuevo = desde_archivos(a.asignacion, a.pcp)

    t = read_tables(Path(a.inputs))
    if "real_operacion_pcp" not in t and "real_operacion_dia" in t:
        t["real_operacion_pcp"] = t["real_operacion_dia"]  # primera vez: lo vigente es solo PCP
    if "real_operacion_dia" in nuevo:
        t["real_operacion_pcp"] = nuevo["real_operacion_dia"]  # foto del PCP; el Hub se empalma encima
    if a.hub:
        h = hub.leer_hub(a.hub, pcp_real=t.get("real_operacion_pcp", t.get("real_operacion_dia")))
        nuevo.update(h)
        t["fuentes_datos"] = hub.diagnostico(a.hub)
        t["produccion_real"] = h["produccion_real"]
        t["headcount_dia"] = h["headcount_dia"]  # el Hub trae la historia completa: reemplaza
    if a.control:
        nuevo["captura_planta"] = t["captura_planta"] = control.leer(a.control)
    if a.reales:
        nuevo["reales_validados"] = t["reales_validados"] = leer_reales(a.reales)
    if a.cuadro:
        from scm import cuadro
        nuevo["mix_licitacion"] = t["mix_licitacion"] = pd.DataFrame(
            cuadro.mix_largo(cuadro.leer(a.cuadro)), columns=["entrega", "marca", "familia", "calibre", "unidades"])
    if "personal" in nuevo:
        t["personal"] = actualizar_personal(t.get("personal", pd.DataFrame()), nuevo["personal"])
    if "headcount_dia" in nuevo and not a.hub:
        t["headcount_dia"] = reemplazar_fechas(t.get("headcount_dia"), nuevo["headcount_dia"])
    for k in ("plan_pcp_dia", "real_operacion_dia", "lotes_pcp", "plan_pcp_of", "meta_pcp_dia"):
        if k in nuevo:
            t[k] = nuevo[k]  # el PCP es la foto completa vigente
    t["archivos_entrada"] = archivos_entrada(a)
    if a.pbix_engaste or a.pbix_acond:
        aplicar_pbix(t, nuevo, a)
    if a.satelite:
        aplicar_satelite(t, nuevo, a)
    write_tables(Path(a.inputs), t)
    print("OK", a.inputs, {k: len(v) for k, v in nuevo.items()})


if __name__ == "__main__":
    main()
