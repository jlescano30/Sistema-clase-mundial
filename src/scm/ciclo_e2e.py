"""Ciclo de vida E2E: pedido → loteo → programación PCP → dispensado → engaste → acondicionado / ensachetado →
esterilizado → secado → control de calidad → almacén de PT, por proyecto (México / Exportación / Nacional) y,
para México, por clave del hospital (1.ª entrega, RptMex_ClaveFinal).

Fuentes en vivo (solo lectura, scm.ops):
  ciclo_pedido_of  (26) una fila por línea de pedido con los hechos de su OF en cada etapa
  mexico_claves    (27) requerido / pedido / loteado por clave + por qué no se lotea + simulación (tablas RptMex_*)
  mexico_faltantes (28) componentes de MP que faltan, alterno en stock y OC con fecha de llegada

Reglas (no inventa cifras: todo sale de las consultas):
  · proyecto = regla de Satélite (lista 86 = MEX, OF PE = EXP, resto NAC; sin OF: TipoVenta EXP = EXP).
  · Loteado = cantidad pedida de las líneas que ya tienen OF (= Excel RPTMex «Cant. loteada»).
  · Programado / dispensado no tienen unidades de sutura: cuentan las unidades loteadas de las OF que ya pasaron por la
    etapa (o por una posterior: una OF engastada ya fue programada aunque la programación sea anterior a Satélite).
  · Engaste … PT = unidades reales de Satélite / Kardex de la OF, topadas en lo loteado para calcular lo que falta.
  · Ensachetado (mesas 101–103) y secado solo aplican a algunas suturas: se muestran sin «falta».
"""
from __future__ import annotations

import datetime as dt
import math

import pandas as pd

PROYECTOS = [("TOT", "Total"), ("MEX", "México"), ("EXP", "Exportación"), ("NAC", "Nacional")]
ETAPAS = [
    ("REQUERIDO", "Requerido 1.ª entrega", "RptMex_ClaveFinal (solo México)"),
    ("PEDIDO", "Pedido de producción", "EP_PEDIDO / EP_PEDIDODETALLE (México = lista 86)"),
    ("LOTEADO", "Loteado (OF creada)", "EP_PEDIDODETALLE.NUMEROLOTE"),
    ("PROGRAMADO", "Programado PCP", "TBDDividirProgramacion (o ya en producción)"),
    ("DISPENSADO", "Dispensado", "TBDDispensacionHistorica (o ya en producción)"),
    ("ENGASTE", "Engastado", "TBMEngasteDigitador (Reporte Engaste Digitador)"),
    ("ACONDICIONADO", "Acondicionado", "TBMAcondicionadoDigitador (Reporte Acondicionado Digitador)"),
    ("ENSACHETADO", "Ensachetado (mesas 101–103)", "TBMAcondicionadoDigitador, Mesa 101/102/103"),
    ("ESTERILIZADO", "Esterilizado", "Ciclos de esterilización (TBMEsterilizacionProgramacion)"),
    ("SECADO", "Secado", "ProgramacionSecado (solo familias que secan)"),
    ("CC", "Control de calidad", "Kardex PRI → CONTRCALID (cuarentena)"),
    ("PT", "Almacén de PT", "Kardex NI / CCI → almacenes de PT"),
]
NOMBRE = {e: n for e, n, _ in ETAPAS}
# columnas de la consulta 26 por etapa de OF (en orden de proceso) para «hasta dónde llegó»
COL = {"PROGRAMADO": "programado", "DISPENSADO": "disp_filas", "ENGASTE": "engaste", "ACONDICIONADO": "acondicionado",
       "ESTERILIZADO": "esterilizado", "CC": "cc", "PT": "pt"}
SECUENCIA = ["LOTEADO", "PROGRAMADO", "DISPENSADO", "ENGASTE", "ACONDICIONADO", "ESTERILIZADO", "CC", "PT"]
OPCIONALES = {"ENSACHETADO": "ensachetado", "SECADO": "secado"}
COMPLETO = 0.98   # una etapa se da por terminada para la OF con el 98 % de lo loteado (merma y redondeos)


def _n(v) -> float:
    try:
        f = float(v)
        return 0.0 if math.isnan(f) else f
    except (TypeError, ValueError):
        return 0.0


def _i(v) -> int:
    return int(round(_n(v)))


def _p(num, den):
    return round(num / den, 4) if den else None


def _dm(v) -> str | None:
    if v is None or (isinstance(v, float) and math.isnan(v)) or v is pd.NaT:
        return None
    try:
        return pd.Timestamp(v).strftime("%d/%m/%Y")
    except Exception:
        return None


# ---------------------------------------------------------------- por OF
def _ofs(ciclo: pd.DataFrame) -> pd.DataFrame:
    """Una fila por OF con lo pedido en sus líneas y la etapa más avanzada a la que llegó."""
    c = ciclo[ciclo.of_.notna()].copy()
    if not len(c):
        return pd.DataFrame(columns=["of_", "proyecto", "pedida", "etapa_actual"])
    agg = {"proyecto": "first", "item": "first", "pedido": "first", "pedida": "sum"}
    for col in ["loteado", "programado", "disp_filas", "engaste", "acondicionado", "ensachetado", "esterilizado",
                "secado", "cc", "pt", "fecha_loteo", "fecha_pt", "fecha_requerida"]:
        if col in c.columns:
            agg[col] = "first" if col.startswith("fecha") else "max"
    o = c.groupby("of_", as_index=False).agg(agg)
    for col in COL.values():
        o[col] = pd.to_numeric(o.get(col), errors="coerce").fillna(0.0)
    for col in OPCIONALES.values():
        o[col] = pd.to_numeric(o.get(col), errors="coerce").fillna(0.0)
    o["pedida"] = pd.to_numeric(o.pedida, errors="coerce").fillna(0.0)

    def actual(r) -> str:
        if r.pt >= COMPLETO * r.pedida and r.pedida > 0:
            return "PT"
        for et in reversed(SECUENCIA[1:]):
            if r[COL[et]] > 0:
                return et
        return "LOTEADO"
    o["etapa_actual"] = o.apply(actual, axis=1)
    # llegó a la etapa = la tiene o tiene una posterior (programado / dispensado sin registro en Satélite)
    for i, et in enumerate(SECUENCIA[1:], start=1):
        posteriores = [COL[x] for x in SECUENCIA[i:]]
        o[f"llego_{et}"] = o[posteriores].gt(0).any(axis=1)
    return o


def _embudo(lin: pd.DataFrame, ofs: pd.DataFrame, requerido: float | None) -> list[dict]:
    pedida = _n(lin.pedida.sum())
    con_of = lin[lin.of_.notna()]
    loteado = _n(con_of.pedida.sum())
    filas = []
    if requerido:
        filas.append({"id": "REQUERIDO", "uds": requerido, "base": requerido, "pct": 1.0, "falta": 0.0})
    filas.append({"id": "PEDIDO", "uds": pedida, "base": requerido or pedida, "pct": _p(pedida, requerido) if requerido else 1.0,
                  "falta": max((requerido or pedida) - pedida, 0.0), "pedidos": int(lin.pedido.nunique()),
                  "lineas": int(len(lin))})
    filas.append({"id": "LOTEADO", "uds": loteado, "base": pedida, "pct": _p(loteado, pedida), "falta": max(pedida - loteado, 0.0),
                  "ofs": int(con_of.of_.nunique()), "lineas_sin_lote": int(lin.of_.isna().sum())})
    for et in SECUENCIA[1:]:
        col = COL[et]
        if et in ("PROGRAMADO", "DISPENSADO"):
            uds = _n(ofs.loc[ofs[f"llego_{et}"], "pedida"].sum())
            real = None
        else:
            uds = _n(ofs[[col, "pedida"]].min(axis=1).sum())
            real = _n(ofs[col].sum())
        filas.append({"id": et, "uds": uds, "real": real, "base": loteado, "pct": _p(uds, loteado),
                      "falta": max(loteado - uds, 0.0), "ofs": int((ofs[f"llego_{et}"]).sum())})
        if et == "ACONDICIONADO":
            v = _n(ofs.ensachetado.sum())
            filas.append({"id": "ENSACHETADO", "uds": v, "real": v, "base": None, "pct": None, "falta": None,
                          "ofs": int((ofs.ensachetado > 0).sum())})
        if et == "ESTERILIZADO":
            v = _n(ofs.secado.sum())
            filas.append({"id": "SECADO", "uds": v, "real": v, "base": None, "pct": None, "falta": None,
                          "ofs": int((ofs.secado > 0).sum())})
    for f in filas:
        f["nombre"] = NOMBRE[f["id"]]
    return filas


def _donde(ofs: pd.DataFrame) -> list[dict]:
    """Dónde está hoy cada OF (etapa más avanzada): OF y unidades loteadas en cada etapa."""
    out = []
    for et in SECUENCIA:
        x = ofs[ofs.etapa_actual == et]
        out.append({"id": et, "nombre": NOMBRE[et] if et != "PT" else "En PT (completo)", "ofs": int(len(x)),
                    "uds": _n(x.pedida.sum())})
    return out


# ---------------------------------------------------------------- México por clave
def _situacion(r: dict) -> str:
    if r.get("stock_alterno", 0) and _n(r["stock_alterno"]) >= _n(r.get("deficit")):
        return f"Cubrible con alterno {r.get('alterno') or ''} ({_i(r['stock_alterno']):,} en stock)".strip()
    if r.get("oc_llegada"):
        return f"Espera OC {r.get('oc_numero') or ''} · llega {_dm(r['oc_llegada'])} ({_i(r.get('oc_pendiente')):,} pend.)"
    if _n(r.get("oc_vencida")) > 0:
        return "OC vencida: pedir nueva fecha al proveedor"
    return "Requiere compra (sin OC abierta)"


def _faltantes(falt: pd.DataFrame) -> list[dict]:
    if falt is None or not len(falt):
        return []
    out = []
    for r in falt.to_dict("records"):
        out.append({"origen": r.get("origen"), "clave": r.get("clave"), "referencia": r.get("referencia"),
                    "linea": r.get("linea"), "item": r.get("item"), "componente": r.get("componente"),
                    "componente_desc": r.get("componente_desc"), "familia": r.get("familia"),
                    "necesario": _n(r.get("necesario")), "stock": _n(r.get("stock")), "deficit": _n(r.get("deficit")),
                    "diagnostico": r.get("diagnostico") or None, "stock_alterno": _n(r.get("stock_alterno")),
                    "alterno": r.get("alterno"), "oc_pendiente": _n(r.get("oc_pendiente")),
                    "oc_llegada": _dm(r.get("oc_llegada")), "oc_numero": r.get("oc_numero"),
                    "situacion": _situacion(r)})
    return out


def _claves(claves: pd.DataFrame, lin_mx: pd.DataFrame, ofs_mx: pd.DataFrame, falt: list[dict]) -> list[dict]:
    if claves is None or not len(claves):
        return []
    por_item = {}
    for it, g in ofs_mx.groupby("item") if len(ofs_mx) else []:
        por_item[it] = {
            "programado": _n(g.loc[g.llego_PROGRAMADO, "pedida"].sum()),
            "dispensado": _n(g.loc[g.llego_DISPENSADO, "pedida"].sum()),
            **{k.lower(): _n(g[[COL[k], "pedida"]].min(axis=1).sum()) for k in ("ENGASTE", "ACONDICIONADO", "ESTERILIZADO", "CC", "PT")},
            "ensachetado": _n(g.ensachetado.sum()), "secado": _n(g.secado.sum()),
            "donde": {et: int((g.etapa_actual == et).sum()) for et in SECUENCIA if (g.etapa_actual == et).any()},
        }
    falt_item: dict[str, list] = {}
    for f in falt:
        if f["origen"] == "PEDIDO":
            falt_item.setdefault(f["item"], []).append(f)
    sim_item: dict[str, list] = {}
    for f in falt:
        if f["origen"] == "SIMULACION":
            sim_item.setdefault(f["item"], []).append(f)
    out = []
    for r in claves.to_dict("records"):
        req, ped, lot = _n(r["requerido"]), _n(r["pedido"]), _n(r["loteado"])
        st = por_item.get(r["item"], {})
        estado = "Lote total" if lot >= req and req > 0 else ("Lote parcial" if lot > 0 else "Sin lote")
        causas = []
        sin_ped = max(req - ped, 0.0)
        if sin_ped > 0:
            t = f"Falta cargar pedido de {_i(sin_ped):,} uds"
            if r.get("sim_estado"):
                t += (f" (simulación {_dm(r.get('sim_carga'))}: {_i(r.get('sim_loteable')):,} loteables con stock, "
                      f"{_i(r.get('sim_pendiente')):,} sin MP · {r['sim_estado']})")
            causas.append(t)
        if _n(r.get("lineas_falta_mp")) > 0:
            comp = sorted(falt_item.get(r["item"], []), key=lambda f: -f["deficit"])
            vistos, det = set(), []
            for f in comp:
                if f["componente"] in vistos:
                    continue
                vistos.add(f["componente"])
                det.append(f"{f['componente_desc'] or f['componente']} (faltan {_i(f['deficit']):,}; {f['situacion']})")
                if len(det) == 2:
                    break
            causas.append(f"{_i(r['lineas_falta_mp'])} línea(s) de pedido sin lote por falta de MP: " + "; ".join(det))
        if _n(r.get("lineas_mp_completa")) > 0:
            causas.append(f"{_i(r['lineas_mp_completa'])} línea(s) con toda la MP: lista(s) para lotear")
        if not causas:
            causas.append("Loteado completo" if estado == "Lote total" else "Pedido loteado; falta producir")
        alerta = ("CRITICO" if estado == "Sin lote" else "ALTO" if lot < 0.5 * req else "MEDIO" if lot < req else "OK")
        out.append({"clave": r["clave"], "item": r["item"], "codsut": r.get("codsut"), "descripcion": r.get("descripcion"),
                    "bloque": _i(r.get("bloque")), "requerido": req, "pedido": ped, "sin_pedido": sin_ped, "loteado": lot,
                    "pendiente_lotear": max(req - lot, 0.0), "lotes": _i(r.get("lotes")), "estado": estado, "alerta": alerta,
                    "programado": st.get("programado", 0.0), "dispensado": st.get("dispensado", 0.0),
                    "engaste": st.get("engaste", 0.0), "acondicionado": st.get("acondicionado", 0.0),
                    "ensachetado": st.get("ensachetado", 0.0), "esterilizado": st.get("esterilizado", 0.0),
                    "secado": st.get("secado", 0.0), "cc": st.get("cc", 0.0), "pt": st.get("pt", 0.0),
                    "falta_engastar": max(req - st.get("engaste", 0.0), 0.0), "falta_pt": max(req - st.get("pt", 0.0), 0.0),
                    "donde": st.get("donde", {}), "causa": " · ".join(causas),
                    "sim_loteable": _n(r.get("sim_loteable")), "sim_pendiente": _n(r.get("sim_pendiente"))})
    orden = {"CRITICO": 0, "ALTO": 1, "MEDIO": 2, "OK": 3}
    return sorted(out, key=lambda x: (orden[x["alerta"]], -x["pendiente_lotear"]))


def _sin_lote(lin: pd.DataFrame, falt: list[dict], hoy: dt.date) -> list[dict]:
    """Líneas de pedido sin OF (las 40 de más unidades) con su causa cuando se conoce (México: RptMex)."""
    x = lin[lin.of_.isna()].copy()
    if not len(x):
        return []
    causa = {}
    for f in falt:
        if f["origen"] == "PEDIDO":
            causa.setdefault((str(f["referencia"]).strip(), str(f["item"]).strip()), []).append(f)
    x = x.sort_values("pedida", ascending=False).head(40)
    out = []
    for r in x.to_dict("records"):
        fs = sorted(causa.get((str(r["pedido"]).strip(), str(r["item"]).strip()), []), key=lambda f: -f["deficit"])
        vistos = set()
        fs = [f for f in fs if not (f["componente"] in vistos or vistos.add(f["componente"]))]
        if fs:
            c = "Falta MP: " + "; ".join(f"{f['componente_desc'] or f['componente']} → {f['situacion']}" for f in fs[:2])
        elif r["proyecto"] == "MEX":
            c = "No figura con faltantes en el análisis de MP (RptMex): revisar con PCP por qué no se loteó"
        else:
            c = "Pendiente de lotear (análisis de MP disponible solo para México)"
        fr = r.get("fecha_requerida")
        out.append({"proyecto": r["proyecto"], "pedido": r["pedido"], "linea": _i(r["linea"]), "item": r["item"],
                    "codsut": r.get("codsut"), "pedida": _n(r["pedida"]), "fecha_pedido": _dm(r.get("fecha_pedido")),
                    "fecha_requerida": _dm(fr), "vencida": bool(fr is not None and not pd.isna(fr) and pd.Timestamp(fr).date() < hoy),
                    "causa": c})
    return out


# ---------------------------------------------------------------- todo junto
def construir(ciclo: pd.DataFrame, claves: pd.DataFrame | None = None, faltantes: pd.DataFrame | None = None,
              hoy: dt.date | None = None, desde: dt.date | None = None) -> dict:
    hoy = hoy or dt.date.today()
    if ciclo is None or not len(ciclo):
        return {"ok": False, "error": "Sin datos del ciclo de pedidos (consulta 26).", "proyectos": []}
    ciclo = ciclo.copy()
    ciclo["of_"] = ciclo.of_.where(ciclo.of_.notna() & (ciclo.of_.astype(str).str.strip() != ""), None)
    ciclo["pedida"] = pd.to_numeric(ciclo.pedida, errors="coerce").fillna(0.0)
    ofs = _ofs(ciclo)
    falt = _faltantes(faltantes)
    req_mx = _n(claves.requerido.sum()) if claves is not None and len(claves) else None
    proyectos = []
    for pid, nom in PROYECTOS:
        lin = ciclo if pid == "TOT" else ciclo[ciclo.proyecto == pid]
        o = ofs if pid == "TOT" else ofs[ofs.proyecto == pid]
        if not len(lin):
            continue
        proyectos.append({"id": pid, "nombre": nom, "etapas": _embudo(lin, o, req_mx if pid == "MEX" else None),
                          "donde": _donde(o)})
    lin_mx, ofs_mx = ciclo[ciclo.proyecto == "MEX"], ofs[ofs.proyecto == "MEX"]
    cl = _claves(claves, lin_mx, ofs_mx, falt)
    mx = None
    if cl:
        sim_l = sum(c["sim_loteable"] for c in cl)
        sim_p = sum(c["sim_pendiente"] for c in cl)
        mx = {"claves": len(cl), "requerido": req_mx, "pedido": sum(c["pedido"] for c in cl),
              "sin_pedido": sum(c["sin_pedido"] for c in cl), "loteado": sum(c["loteado"] for c in cl),
              "pendiente_lotear": sum(c["pendiente_lotear"] for c in cl),
              "pedido_sin_lote": max(sum(c["pedido"] for c in cl) - sum(c["loteado"] for c in cl), 0.0),
              "estados": {e: sum(1 for c in cl if c["estado"] == e) for e in ("Lote total", "Lote parcial", "Sin lote")},
              "alertas": {a: sum(1 for c in cl if c["alerta"] == a) for a in ("CRITICO", "ALTO", "MEDIO", "OK")},
              "engaste": sum(c["engaste"] for c in cl), "pt": sum(c["pt"] for c in cl),
              "falta_engastar": sum(c["falta_engastar"] for c in cl), "falta_pt": sum(c["falta_pt"] for c in cl),
              "sim_loteable": sim_l, "sim_pendiente": sim_p,
              "lineas_falta_mp": int(sum(_n(x) for x in claves.lineas_falta_mp)) if "lineas_falta_mp" in claves else 0,
              "lineas_mp_completa": int(sum(_n(x) for x in claves.lineas_mp_completa)) if "lineas_mp_completa" in claves else 0,
              "componentes_faltan": len({f["componente"] for f in falt if f["origen"] == "PEDIDO"}),
              "carga_rptmex": _dm(claves.carga_rptmex.max()) if "carga_rptmex" in claves else None,
              "carga_simulacion": _dm(claves.sim_carga.max()) if "sim_carga" in claves else None,
              "lista": cl}
    return {"ok": True, "hoy": str(hoy), "desde": str(desde) if desde else None,
            "etapas": [{"id": e, "nombre": n, "fuente": f} for e, n, f in ETAPAS],
            "proyectos": proyectos, "mexico": mx, "faltantes": falt, "sin_lote": _sin_lote(ciclo, falt, hoy),
            "reglas": ["Proyecto con la regla de Satélite: lista 86 = México, OF PE = Exportación, resto Nacional "
                       "(línea sin OF: TipoVenta EXP = Exportación).",
                       f"Pedidos de suturas preparados desde el {_dm(desde) or '01/10/2026'} más todos los de la lista México.",
                       "Loteado = cantidad pedida de las líneas con OF (= Excel RPTMex). Programado / dispensado = unidades "
                       "loteadas de las OF que ya pasaron por la etapa (o por una posterior).",
                       "Engaste a PT = unidades reales de Satélite / Kardex por OF, topadas en lo loteado para calcular lo que falta.",
                       "Por qué no se lotea (México) = tablas RptMex_* que carga el job diario del ERP (validación de stock y "
                       "simulación); la Torre no ejecuta SP."]}


def construir_seguro(*args, **kw) -> dict:
    try:
        return construir(*args, **kw)
    except Exception as ex:  # el ciclo nunca tumba el tablero
        print(f"[ciclo_e2e] {ex}")
        return {"ok": False, "error": str(ex)[:300], "proyectos": []}


def excel(c: dict) -> bytes:
    """Libro .xlsx con el ciclo (embudo por proyecto, México por clave, faltantes de MP y líneas sin lote)."""
    import io
    filas = []
    for p in c.get("proyectos", []):
        for e in p["etapas"]:
            filas.append({"Proyecto": p["nombre"], "Etapa": e["nombre"], "Unidades": e["uds"], "% del anterior base": e.get("pct"),
                          "Falta": e.get("falta"), "OF": e.get("ofs"), "Real Satélite/Kardex": e.get("real")})
    hojas = {"Embudo": pd.DataFrame(filas),
             "Donde_estan_las_OF": pd.DataFrame([{"Proyecto": p["nombre"], "Etapa actual": d["nombre"], "OF": d["ofs"],
                                                  "Unidades loteadas": d["uds"]} for p in c.get("proyectos", []) for d in p["donde"]]),
             "Mexico_Claves": pd.DataFrame([{k: v for k, v in x.items() if k != "donde"} for x in (c.get("mexico") or {}).get("lista", [])]),
             "Faltantes_MP": pd.DataFrame(c.get("faltantes", [])),
             "Pedidos_sin_lote": pd.DataFrame(c.get("sin_lote", []))}
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as xw:
        for n, df in hojas.items():
            (df if len(df) else pd.DataFrame({"(sin datos)": []})).to_excel(xw, sheet_name=n, index=False)
    return buf.getvalue()
