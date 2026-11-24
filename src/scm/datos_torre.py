"""Archivos de SharePoint «Proyecto Licitación México › Torre de control › 0.Datos» (SOLO LECTURA).

  · Seguimiento_Ordenes_Compra Mex *.xlsx  (Supply): cuándo llega cada OC, por clave de México y por ítem.
      hoja «Por clave»       clave · OC · proveedor · código MP · ETA · MP para 1.ª entrega · suturas que habilita
      hoja «Seguimiento PO»  una fila por línea de OC con ETA inicial / actualizada y estado
  · Carpeta «MP» (opcional): resultados de Query_infoMP_Mex_V2.sql exportados a Excel por el área (todos los
      proyectos, pedidos del mes). Se reconocen por sus columnas, no por el nombre del archivo:
      [TipoReferenciaOrigen, ReferenciaOrigen, LineaOrigen, ItemOrigen, Falta]   líneas sin lote (Falta 0 = tiene toda la MP)
      [... TieneMP, ItemComponente, CantidadNecesario, StockDisponible]           qué MP le falta a cada línea
      [ItemComponente, ItemAlterno, StockDisponible, almacencodigo]              stock del alterno (control de calidad / tránsito)
      [ItemComponente, ItemAlterno, NumeroOrden, PendienteOC, FechaLlegada]      OC abiertas del componente o su alterno
    Lo ideal es que el DBA programe esa query como job y deje sus resultados en tablas (sql/jobs/RptTorre_MP.sql):
    la Torre no ejecuta SP (usp_Proceso_GenerarMateriaPrima_Pedido, usp_Proceso_ValidarStockMateriaPrima).

sincronizar() baja la carpeta (y su subcarpeta MP) por Microsoft Graph solo si cambió; obtener() lee con caché por
archivo (fecha de modificación + tamaño), igual que scm.proceso_productivo.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import pickle
import re
import time
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
URL_DEFECTO = "https://unilene.sharepoint.com/sites/ProyectoLicitacin-Mxico/Shared Documents/Torre de control/0.Datos"
CACHE = ROOT / "data" / ".cache_datos_torre.pkl"
_VERSION = 3
_ESTADO = {"hasta": 0.0, "resultado": None}


def carpeta() -> Path:
    if os.environ.get("SCM_TORRE_DATOS_DIR"):
        return Path(os.environ["SCM_TORRE_DATOS_DIR"])
    if os.environ.get("SCM_DATOS"):
        return Path(os.environ["SCM_DATOS"]) / "torre_datos"
    return ROOT / "data" / "sharepoint" / "torre_datos"


def _carpetas_mp() -> list[Path]:
    """MP de la carpeta sincronizada y, si se define, una carpeta local (p. ej. los Excel _v2 del área)."""
    out = [carpeta() / "MP"]
    if os.environ.get("SCM_MP_V2_DIR"):
        out.append(Path(os.environ["SCM_MP_V2_DIR"]))
    return [c for c in out if c.exists()]


# ------------------------------------------------------------------ SharePoint (Graph)
def sincronizar() -> dict:
    """Baja de SharePoint los archivos que cambiaron de 0.Datos y 0.Datos/MP. Nunca escribe en SharePoint."""
    from scm import sharepoint
    sharepoint._cargar_env()
    ref = os.environ.get("SCM_SP_TORRE_DATOS_URL", URL_DEFECTO).strip()
    if not (os.environ.get("SCM_TENANT_ID") and os.environ.get("SCM_CLIENT_ID")):
        return {"ok": False, "descargados": 0, "error": "Falta SCM_TENANT_ID / SCM_CLIENT_ID en .env"}
    if sharepoint.modo() == "app" and not os.environ.get("SCM_CLIENT_SECRET"):
        return {"ok": False, "descargados": 0, "error": "Falta SCM_CLIENT_SECRET (TI)"}
    try:
        tok = sharepoint._token(interactivo=False)
        base, ruta, it = sharepoint.ubicar(ref, tok)
        it = sharepoint._item(base, ruta, it, tok)
        d = carpeta()
        d.mkdir(parents=True, exist_ok=True)
        estado_f = d / ".estado_sharepoint.json"
        estado = json.loads(estado_f.read_text(encoding="utf-8")) if estado_f.exists() else {}
        n = 0
        pendientes = [(it["id"], d)]
        while pendientes:
            pid, dest = pendientes.pop()
            for h in sharepoint._hijos(base, pid, tok):
                if "folder" in h:
                    if dest == d and h["name"].upper() == "MP":  # solo la subcarpeta MP (no Contexto, Supply, old…)
                        pendientes.append((h["id"], dest / h["name"]))
                    continue
                if not h["name"].lower().endswith((".xlsx", ".xlsm")) or h["name"].startswith("~$"):
                    continue
                local = dest / h["name"]
                if estado.get(h["id"]) != h["lastModifiedDateTime"] or not local.exists():
                    dest.mkdir(parents=True, exist_ok=True)
                    sharepoint._bajar(base, h, local, tok)
                    estado[h["id"]] = h["lastModifiedDateTime"]
                    n += 1
        estado_f.write_text(json.dumps(estado, indent=1), encoding="utf-8")
        return {"ok": True, "descargados": n, "error": None}
    except Exception as ex:
        return {"ok": False, "descargados": 0, "error": str(ex)[:200]}


# ------------------------------------------------------------------ utilidades
def _fecha(v) -> str | None:
    if v is None or (isinstance(v, float) and pd.isna(v)):
        return None
    try:
        t = pd.to_datetime(v, errors="coerce", dayfirst=False)
    except Exception:
        return None
    return None if pd.isna(t) else t.date().isoformat()


def _num(v) -> float:
    try:
        x = float(v)
        return 0.0 if pd.isna(x) else x
    except (TypeError, ValueError):
        return 0.0


def _txt(v) -> str:
    return "" if v is None or (isinstance(v, float) and pd.isna(v)) else str(v).strip()


def _col(df: pd.DataFrame, *pistas: str) -> str | None:
    """Primera columna cuyo nombre (sin mayúsculas ni tildes) contiene alguna pista."""
    import unicodedata
    norm = {c: unicodedata.normalize("NFKD", str(c)).encode("ascii", "ignore").decode().lower() for c in df.columns}
    for p in pistas:  # primero el nombre exacto («ETA» y no «Código en receta»), luego el que lo contiene
        for c, n in norm.items():
            if n.strip() == p:
                return c
    for p in pistas:
        for c, n in norm.items():
            if p in n:
                return c
    return None


# ------------------------------------------------------------------ OC (Supply)
def leer_oc(ruta: Path) -> dict:
    """{archivo, modificado, por_clave {clave: [...]}, por_item {item: [...]}, resumen [...]}."""
    out = {"archivo": ruta.name, "modificado": dt.datetime.fromtimestamp(ruta.stat().st_mtime).strftime("%d/%m %H:%M"),
           "por_clave": {}, "por_item": {}, "resumen": [], "aviso": None}
    try:
        hojas = pd.read_excel(ruta, sheet_name=None)
    except Exception as ex:
        out["aviso"] = f"No se pudo abrir: {str(ex)[:120]}"
        return out
    pc = next((h for n, h in hojas.items() if "clave" in n.lower()), None)
    if pc is not None and len(pc):
        c_cl, c_oc, c_pr = _col(pc, "clave"), _col(pc, "oc"), _col(pc, "proveedor")
        c_mp, c_rec, c_eta = _col(pc, "codigo mp"), _col(pc, "receta"), _col(pc, "eta")
        c_cant, c_1, c_hab = _col(pc, "cantidad mp"), _col(pc, "1"), _col(pc, "habilita")
        for r in pc.to_dict("records"):
            cl = _txt(r.get(c_cl))
            if not re.match(r"^\d{3}\.\d{3}\.\d{4}$", cl):
                continue
            out["por_clave"].setdefault(cl, []).append({
                "oc": _txt(r.get(c_oc)), "proveedor": _txt(r.get(c_pr)), "mp": _txt(r.get(c_mp)), "receta": _txt(r.get(c_rec)),
                "eta": _fecha(r.get(c_eta)), "cantidad_mp": _num(r.get(c_cant)), "primera_mp": _num(r.get(c_1)),
                "habilita": _num(r.get(c_hab))})
    po = next((h for n, h in hojas.items() if "seguimiento po" in n.lower() and "nacional" not in n.lower()), None)
    if po is not None and len(po):
        c_it, c_oc, c_pr = _col(po, "codigo / item", "codigo", "item"), _col(po, "orden"), _col(po, "proveedor")
        c_cat, c_des, c_cant = _col(po, "categoria"), _col(po, "descrip"), _col(po, "cantidad")
        c_eta0, c_eta1, c_est = _col(po, "eta inicial"), _col(po, "eta actualizada"), _col(po, "estado")
        c_hab = _col(po, "suturas birmex que habilita", "habilita")
        res: dict = {}
        for r in po.to_dict("records"):
            it = _txt(r.get(c_it))
            if not it or it.lower().startswith("total"):
                continue
            eta = _fecha(r.get(c_eta1)) or _fecha(r.get(c_eta0))
            fila = {"oc": _txt(r.get(c_oc)), "proveedor": _txt(r.get(c_pr)), "categoria": _txt(r.get(c_cat)),
                    "descripcion": _txt(r.get(c_des))[:80], "cantidad": _num(r.get(c_cant)), "eta": eta,
                    "eta_inicial": _fecha(r.get(c_eta0)), "estado": _txt(r.get(c_est)), "habilita": _num(r.get(c_hab))}
            out["por_item"].setdefault(it, []).append(fila)
            k = (fila["categoria"] or "Otros", fila["estado"] or "—")
            a = res.setdefault(k, {"categoria": k[0], "estado": k[1], "lineas": 0, "cantidad": 0.0, "habilita": 0.0,
                                   "eta_min": None, "eta_max": None})
            a["lineas"] += 1
            a["cantidad"] += fila["cantidad"]
            a["habilita"] += fila["habilita"]
            if eta:
                a["eta_min"] = min(filter(None, [a["eta_min"], eta]))
                a["eta_max"] = max(filter(None, [a["eta_max"], eta]))
        out["resumen"] = sorted(res.values(), key=lambda x: (x["categoria"], x["estado"]))
    return out


# ------------------------------------------------------------------ MP de todos los proyectos (Query V2)
def _tipo_mp(df: pd.DataFrame) -> str | None:
    cols = {str(c).lower() for c in df.columns}
    if {"tienemp", "itemcomponente"} <= cols:
        return "detalle"
    if {"numeroorden", "pendienteoc"} <= cols:
        return "oc"
    if {"itemalterno", "stockdisponible", "almacencodigo"} <= cols:
        return "alternos"
    if {"referenciaorigen", "lineaorigen", "falta"} <= cols:
        return "lineas"
    return None


def leer_mp_archivo(ruta: Path) -> dict:
    out = {"archivo": ruta.name, "modificado": dt.datetime.fromtimestamp(ruta.stat().st_mtime).strftime("%d/%m %H:%M"),
           "mtime": ruta.stat().st_mtime, "tipo": None, "filas": [], "aviso": None}
    try:
        df = pd.read_excel(ruta)
    except Exception as ex:
        out["aviso"] = f"No se pudo abrir: {str(ex)[:120]}"
        return out
    df.columns = [str(c).strip() for c in df.columns]
    out["tipo"] = _tipo_mp(df)
    low = {c: c.lower() for c in df.columns}
    out["filas"] = [{low[k]: v for k, v in r.items()} for r in df.to_dict("records")]
    return out


def _mp(archivos: list[dict]) -> dict:
    """Junta los resultados V2: estado de MP por línea de pedido sin lote y, por componente, alternos y OC."""
    lineas, detalle, alternos, oc = {}, [], {}, {}
    # solo la corrida más reciente de cada tipo (en la carpeta pueden quedar Excel de corridas anteriores)
    ultimo = {}
    for a in archivos:
        if a["tipo"]:
            ultimo[a["tipo"]] = max(ultimo.get(a["tipo"], 0), a.get("mtime", 0))
    for a in archivos:
        a["usado"] = bool(a["tipo"]) and a.get("mtime", 0) >= ultimo[a["tipo"]] - 6 * 3600
    for a in (x for x in archivos if x["usado"]):
        for r in a["filas"]:
            if a["tipo"] == "lineas":
                k = (_txt(r.get("referenciaorigen")), int(_num(r.get("lineaorigen"))))
                lineas[k] = {"item": _txt(r.get("itemorigen")), "falta": int(_num(r.get("falta")))}
            elif a["tipo"] == "detalle" and _txt(r.get("tienemp")).upper() == "N":
                detalle.append({"pedido": _txt(r.get("referenciaorigen")), "linea": int(_num(r.get("lineaorigen"))),
                                "item": _txt(r.get("itemorigen")), "componente": _txt(r.get("itemcomponente")),
                                "componente_desc": _txt(r.get("nombreitemcomponente")),
                                "familia": _txt(r.get("familiaitemcomponente")),
                                "necesario": _num(r.get("cantidadnecesario")), "stock": _num(r.get("stockdisponible"))})
            elif a["tipo"] == "alternos":
                alternos.setdefault(_txt(r.get("itemcomponente")), []).append(
                    {"alterno": _txt(r.get("itemalterno")), "desc": _txt(r.get("descitemalterno")),
                     "stock": _num(r.get("stockdisponible")), "almacen": _txt(r.get("almacencodigo")).upper()})
            elif a["tipo"] == "oc":
                oc.setdefault(_txt(r.get("itemcomponente")), []).append(
                    {"alterno": _txt(r.get("itemalterno")), "oc": _txt(r.get("numeroorden")), "proveedor": _txt(r.get("proveedor")),
                     "pendiente": _num(r.get("pendienteoc")), "llegada": _fecha(r.get("fechallegada"))})
    for d in detalle:  # una línea que figura en el detalle tiene falta aunque no esté en el archivo de líneas
        lineas.setdefault((d["pedido"], d["linea"]), {"item": d["item"], "falta": 1})
    archivos_ok = [a for a in archivos if a["tipo"]]
    return {"ok": bool(archivos_ok), "lineas": lineas, "detalle": detalle, "alternos": alternos, "oc": oc,
            "archivos": [{"archivo": a["archivo"], "tipo": a["tipo"], "modificado": a["modificado"], "filas": len(a["filas"]),
                          "usado": a["usado"]} for a in archivos],
            "carga": max((a["modificado"] for a in archivos_ok), default=None)}


def situacion_mp(componente: str, deficit: float, mp: dict, hoy: dt.date) -> str:
    """Qué hacer con un componente que falta: alterno con stock, OC que llega (fecha) o comprar."""
    alt = [a for a in mp.get("alternos", {}).get(componente, []) if a["stock"] > 0]
    if alt and sum(a["stock"] for a in alt) >= deficit:
        a = max(alt, key=lambda x: x["stock"])
        donde = {"CONTRCALID": "en control de calidad", "TRANSITO": "en tránsito"}.get(a["almacen"], a["almacen"].lower())
        return f"Alterno {a['alterno']} con {a['stock']:,.0f} {donde}"
    ocs = sorted((o for o in mp.get("oc", {}).get(componente, []) if o["pendiente"] > 0),
                 key=lambda o: o["llegada"] or "9999")
    futuras = [o for o in ocs if o["llegada"] and o["llegada"] >= hoy.isoformat()]
    if futuras:
        o = futuras[0]
        return f"Espera OC {o['oc']} ({o['pendiente']:,.0f}) · llega {dt.date.fromisoformat(o['llegada']):%d/%m/%Y}"
    if ocs:
        o = ocs[0]
        return f"OC {o['oc']} vencida ({o['pendiente']:,.0f} pendientes" + (
            f", debió llegar el {dt.date.fromisoformat(o['llegada']):%d/%m/%Y})" if o["llegada"] else ")")
    return "Sin OC abierta: requiere compra"


# ------------------------------------------------------------------ lectura con caché
def _cache() -> dict:
    try:
        c = pickle.loads(CACHE.read_bytes())
        return c if isinstance(c, dict) and c.get("_v") == _VERSION else {"_v": _VERSION}
    except Exception:
        return {"_v": _VERSION}


def _guardar(c: dict) -> None:
    try:
        CACHE.parent.mkdir(parents=True, exist_ok=True)
        tmp = CACHE.with_suffix(f".{os.getpid()}.tmp")
        tmp.write_bytes(pickle.dumps(c))
        os.replace(tmp, CACHE)
    except OSError:
        pass


def _leer_con_cache(cache: dict, ruta: Path, lector) -> tuple[dict, bool]:
    st = ruta.stat()
    clave = (str(ruta.resolve()), st.st_mtime, st.st_size)
    r = cache.get(str(ruta.resolve()))
    if r and r[0] == clave:
        return r[1], False
    v = lector(ruta)
    if not str(v.get("aviso") or "").startswith("No se pudo abrir"):
        cache[str(ruta.resolve())] = (clave, v)
        return v, True
    return v, False


def leer() -> dict:
    cache, cambio = _cache(), False
    oc = None
    d = carpeta()
    cand = sorted((p for p in d.glob("Seguimiento_Ordenes_Compra*.xls[xm]") if not p.name.startswith("~$")),
                  key=lambda p: p.stat().st_mtime, reverse=True) if d.exists() else []
    if cand:
        oc, c = _leer_con_cache(cache, cand[0], leer_oc)
        cambio |= c
    archivos = []
    for cm in _carpetas_mp():
        for p in sorted(cm.glob("*.xls[xm]")):
            if p.name.startswith(("~$", ".")):
                continue
            a, c = _leer_con_cache(cache, p, leer_mp_archivo)
            cambio |= c
            archivos.append(a)
    if cambio:
        _guardar(cache)
    return {"oc": oc, "mp": _mp(archivos), "carpeta": str(d)}


def obtener(cada_s: int = 300) -> dict:
    """Sincroniza (como mucho cada 5 min, si hay credenciales de Graph) y lee. Nunca lanza excepción."""
    if _ESTADO["resultado"] is not None and _ESTADO["hasta"] > time.time():
        return _ESTADO["resultado"]
    try:
        sync = sincronizar()
    except Exception as ex:
        sync = {"ok": False, "descargados": 0, "error": str(ex)[:200]}
    try:
        res = {**leer(), "sync": sync}
    except Exception as ex:
        res = {"oc": None, "mp": {"ok": False, "lineas": {}, "detalle": [], "alternos": {}, "oc": {}, "archivos": []},
               "sync": sync, "error": str(ex)[:200]}
    sql = mp_sql()
    if sql.get("ok"):  # el job RptTorre_MP manda sobre los Excel (es la misma lógica, pero cada hora y sin copiar a mano)
        res["mp"] = sql
    res["mp_fuente"] = "sql" if sql.get("ok") else ("excel" if res["mp"].get("ok") else None)
    res["mp_sql_error"] = sql.get("error")
    _ESTADO.update(hasta=time.time() + cada_s, resultado=res)
    return res


def mp_sql() -> dict:
    """MP de la última carga OK del job RptTorre_MP (sql/ops/29_mp_torre.sql). {ok: False, error} si aún no existe."""
    try:
        from scm import ops
        if not ops.configurado():
            return {"ok": False, "error": "sin credenciales SQL"}
        hoy = dt.date.today()
        df = ops.consultar("mp_torre", hoy, hoy)
    except Exception as ex:  # tablas aún no creadas por el DBA, sin red…
        return {"ok": False, "error": str(ex)[:200]}
    if df is None or not len(df):
        return {"ok": False, "error": "el job RptTorre_MP aún no tiene cargas"}
    carga = pd.to_datetime(df.fecha_carga.max())
    archivos = []
    for tipo, g in df.groupby("tipo"):
        archivos.append({"archivo": f"RptTorre_MP_{tipo} (SQL)", "tipo": tipo, "modificado": f"{carga:%d/%m %H:%M}",
                         "mtime": carga.timestamp(), "filas": g.drop(columns=["tipo", "fecha_carga"]).to_dict("records"),
                         "aviso": None})
    return _mp(archivos)


if __name__ == "__main__":
    import sys
    sys.stdout.reconfigure(encoding="utf-8")
    from scm import sharepoint
    sharepoint._cargar_env()
    r = obtener(0)
    print("sync:", r["sync"])
    oc = r["oc"] or {}
    print("OC:", oc.get("archivo"), "claves", len(oc.get("por_clave", {})), "ítems", len(oc.get("por_item", {})))
    m = r["mp"]
    print("MP V2:", m["archivos"], "líneas", len(m["lineas"]), "detalle", len(m["detalle"]))
