"""Excel de SharePoint «Torre de control / Seguimiento operativo / Proceso productivo» (SOLO LECTURA).

Cada área llena su Excel (03.Dispensación … 13.Encajado). Todos tienen una hoja «Dias…» con:
  A Fecha · B día · C Status/observaciones · D peso del feriado · E.. «cantidad de …» · «número de trabajadores»
Regla de los mismos Excel para separar lo real de lo proyectado:
  real  = filas marcadas «cerrado» (05.Engaste N, su celda Producido = SUMIF «cerrado») o «ya se fabricó» (resto);
          en 12.Esterilización la columna «esterilizado» se escribe a mano solo el día que se esteriliza (sin marca),
          por eso ahí cuenta todo valor tecleado (no fórmula) hasta ayer.
  plan  = lo demás (fórmulas peso × meta por día).
Este módulo:
  1. sincronizar(): baja la carpeta por Microsoft Graph solo si cambió (misma app de Entra que scm.sharepoint) a
     SCM_PROCESO_DIR (por defecto <SCM_DATOS>/proceso_productivo). Sin credenciales de Graph usa los archivos que ya
     estén ahí (copiados a mano o con la carpeta sincronizada por OneDrive en la laptop).
  2. leer(): convierte cada columna «cantidad de …» en una serie diaria {fecha: (valor, real)}.
  3. cruce(): compara cada serie con su par del sistema (Satélite / Power BI / PCP) para el tablero.

  python -m scm.proceso_productivo              # lee la carpeta y muestra el resumen por Excel
  python -m scm.proceso_productivo --sincronizar  # además baja de SharePoint lo que cambió
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import sys
import time
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
INICIO = dt.date(2026, 11, 2)
TOLERANCIA = 0.02  # ±2 %: digitación tardía del día (Satélite / Power BI se refrescan a distinta hora que el Excel)

# Orden del flujo (Flujo_Produccion_Suturas.png): dispensar -> rotulado (impresión) -> engastar -> acondicionar
# (enrollado, ensobrado, etiquetado, sellado) -> esterilizar -> secado -> encajado.
# Por archivo (prefijo numérico): área, y por columna (palabra clave del encabezado): con qué serie del sistema cuadra.
#   sistema = clave de la serie del tablero (ver tablero._series_sistema) · regla = marcador | tecleado
MAPA = {
    "01": {"area": "Original (metas)", "columnas": {}},
    "02": {"area": "Planeamiento", "columnas": {}},
    "03": {"area": "Dispensación", "columnas": {}},
    "04": {"area": "Impresión / rotulado", "columnas": {"soporte": {"etiqueta": "Soporte impreso"},
                                                        "caja": {"etiqueta": "Caja impresa"},
                                                        "troquel": {"etiqueta": "Troquelado"}}},
    # 05 «Engaste día» copia la cifra de Power BI Capacidad PCP «Engaste» (10/11 107 972 ≈ 107 973; 12/11 102 863 ≈ 102 858)
    "05": {"area": "Engaste día", "tablero": "engaste", "columnas": {"engaste": {"etiqueta": "Engaste", "sistema": "engaste"}}},
    "05A": {"area": "Engaste noche", "columnas": {"engaste": {"etiqueta": "Engaste noche", "sistema": "engaste_noche"}}},
    "06": {"area": "Engaste (Ch) / caja final", "columnas": {
        "engaste": {"etiqueta": "Engaste total", "sistema": "engaste"},
        "caja final": {"etiqueta": "Caja final", "sistema": "caja_final"}}},
    "07": {"area": "Enrollado / sellado", "tablero": "acondicionado", "columnas": {"enrollado": {"etiqueta": "Enrollado (sellado)", "sistema": "sellado"}}},
    "08": {"area": "Ensobrado", "columnas": {"ensobrado": {"etiqueta": "Ensobrado", "sistema": "ensobrado"}}},
    "09": {"area": "Sobre neumático", "columnas": {}},
    "10": {"area": "Sobre manual", "columnas": {}},
    "11": {"area": "Secado", "tablero": "secado", "columnas": {"secado": {"etiqueta": "Secado", "sistema": "secado"}}},
    "12": {"area": "Esterilización", "tablero": "esterilizado", "columnas": {
        "esterilizado proyecto": {"etiqueta": "Esterilizado", "sistema": "esterilizado", "regla": "tecleado"},
        "esterilizado servicio": {"etiqueta": "Esterilizado servicio", "regla": "tecleado"}}},
    "14": {"area": "Programación", "columnas": {"engast": {"etiqueta": "Planificada para engastar"}}},
    "13": {"area": "Encajado", "tablero": "pt", "columnas": {"encajado": {"etiqueta": "Encajado", "sistema": "pt"}}},
}
MARCA_REAL = re.compile(r"cerrad|ya se fabric", re.I)
_ESTADO = {"hasta": 0.0, "resultado": None, "sync": None}


def carpeta() -> Path:
    if os.environ.get("SCM_PROCESO_DIR"):
        return Path(os.environ["SCM_PROCESO_DIR"])
    if os.environ.get("SCM_DATOS"):
        return Path(os.environ["SCM_DATOS"]) / "proceso_productivo"
    return ROOT / "data" / "sharepoint" / "proceso_productivo"


def _txt(v) -> str:
    s = unicodedata.normalize("NFKD", str(v or "")).encode("ascii", "ignore").decode().lower()
    return re.sub(r"\s+", " ", s).strip()


def _fecha(v) -> dt.date | None:
    if isinstance(v, dt.datetime):
        return v.date()
    if isinstance(v, dt.date):
        return v
    return None


def _numero(v) -> float | None:
    if isinstance(v, bool) or v is None:
        return None
    if isinstance(v, (int, float)):
        return float(v)
    return None


# ------------------------------------------------------------------ lectura
def leer_archivo(ruta: Path, hoy: dt.date) -> dict:
    """{archivo, area, modificado, hojas, series: [...], aviso}. Una serie por columna «cantidad de …»."""
    import openpyxl
    pref = re.match(r"\s*(\d+)([A-Za-z]?)(?=[.\s_-])", ruta.name)
    orden = (pref.group(1).zfill(2) + pref.group(2).upper()) if pref else "99"
    cfg = MAPA.get(orden, {"area": ruta.stem, "columnas": {}})
    out = {"archivo": ruta.name, "area": cfg["area"], "orden": orden, "tablero": cfg.get("tablero"), "cabecera": {},
           "modificado": dt.datetime.fromtimestamp(ruta.stat().st_mtime).strftime("%d/%m %H:%M"), "series": [], "aviso": None}
    try:
        wf = openpyxl.load_workbook(ruta, data_only=False, read_only=False)
        wv = openpyxl.load_workbook(ruta, data_only=True, read_only=False)
    except Exception as ex:  # archivo abierto / a medio bajar / no es Excel
        out["aviso"] = f"No se pudo abrir: {str(ex)[:120]}"
        return out
    hojas = [h for h in wv.sheetnames if _txt(h).startswith("dias")]
    if not hojas:
        out["aviso"] = "Sin hoja «Dias»"
    for nombre in hojas:
        hv, hf = wv[nombre], wf[nombre]
        fila_h = next((r for r in range(1, min(hv.max_row, 40) + 1) if _txt(hv.cell(r, 1).value) == "fecha"), None)
        if not fila_h:
            continue
        # cabecera (filas encima de «Fecha»): «Meta engaste» 7 500 000 · «Pendiente» 6 506 314 · «UND / DÍA» 125 121 …
        for r in range(1, fila_h - 1):
            for c in range(1, min(hv.max_column, 20) + 1):
                et = hv.cell(r, c).value
                if isinstance(et, str) and et.strip() and not _numero(et):
                    v = next((x for x in (hv.cell(r + 1, c).value, hv.cell(r + 1, c + 1).value) if _numero(x) is not None), None)
                    if v is not None and _txt(et) not in out["cabecera"]:
                        out["cabecera"][_txt(et)] = _numero(v)
        # encabezado partido en varias filas («cantidad de / entrega / listo / soporte»): se une hasta la primera fecha
        fila_d = next((r for r in range(fila_h + 1, fila_h + 8) if _fecha(hv.cell(r, 1).value)), fila_h + 1)
        enc = {c: _txt(" ".join(str(hv.cell(r, c).value or "") for r in range(fila_h, fila_d)))
               for c in range(1, hv.max_column + 1)}
        c_marca = next((c for c, t in enc.items() if t.startswith(("status", "observaciones"))), 3)
        c_peso = next((c for c, t in enc.items() if t.startswith("peso")), None)   # «peso de operación del día» (1 / 0.25 / 0.2 …)
        c_trab = next((c for c, t in enc.items() if "trabajadores" in t and "total" in t),
                      next((c for c, t in enc.items() if "trabajadores" in t), None))
        filas = []
        for r in range(fila_d, hv.max_row + 1):
            f = _fecha(hv.cell(r, 1).value)
            if f:
                filas.append((r, f, MARCA_REAL.search(str(hv.cell(r, c_marca).value or "")) is not None))
                w = _numero(hv.cell(r, c_peso).value) if c_peso else None
                if w is not None and 0 <= w <= 1.5:
                    out.setdefault("pesos", {})[f] = w
        # todas las columnas numéricas de los días reales (personas día/noche, rendimiento, etc.) para el Directorio
        cols = out.setdefault("columnas", {})
        for c, t in enc.items():
            if c <= 2 or c == c_marca or not t or t.startswith(("rend", "ratio", "peso")):
                continue
            vals = {}
            for r, f, marcado in filas:
                v = _numero(hv.cell(r, c).value)
                if marcado and v is not None:
                    vals[f] = v
            if vals:
                cols[f"{nombre}|{t}"] = vals
        for c, t in enc.items():
            if not t.startswith("cantidad"):
                continue
            nombre_col = t.replace("cantidad de", "").replace("cantidad", "").strip()
            clave = next((k for k in sorted(cfg["columnas"], key=len, reverse=True) if k in nombre_col), None)
            ccfg = cfg["columnas"].get(clave, {}) if clave else {}
            regla = ccfg.get("regla", "marcador")
            dias, trab = {}, {}
            for r, f, marcado in filas:
                v = _numero(hv.cell(r, c).value)
                formula = str(hf.cell(r, c).value or "").startswith("=")
                real = marcado or (regla == "tecleado" and f < hoy and not formula and bool(v))
                if v is not None:
                    dias[f] = (v, real)
                if c_trab and real:
                    n = _numero(hv.cell(r, c_trab).value)
                    if n:
                        trab[f] = n
            if not dias:
                continue
            out["series"].append({"hoja": nombre, "columna": nombre_col or t, "etiqueta": ccfg.get("etiqueta") or nombre_col.capitalize(),
                                  "sistema": ccfg.get("sistema"), "regla": regla, "dias": dias, "trabajadores": trab})
    return out


# Abrir cada Excel con openpyxl (dos veces: fórmulas y valores) tarda de 10 a 40 s por archivo y son 15: el tablero
# tardaba minutos solo en esto. Se guarda lo leído por (archivo, fecha de modificación, tamaño, hoy): solo se vuelve a
# leer el Excel que cambió. La caché vive en data/ (volumen compartido por la API, sus workers y el job).
CACHE_LECTURA = ROOT / "data" / ".cache_proceso_productivo.pkl"
_VERSION_CACHE = 1  # subir si cambia leer_archivo()


def _cargar_cache() -> dict:
    import pickle
    try:
        c = pickle.loads(CACHE_LECTURA.read_bytes())
        return c if isinstance(c, dict) and c.get("_v") == _VERSION_CACHE else {"_v": _VERSION_CACHE}
    except Exception:  # no existe / corrupta / de otra versión: se vuelve a leer
        return {"_v": _VERSION_CACHE}


def _guardar_cache(c: dict) -> None:
    import pickle
    try:
        CACHE_LECTURA.parent.mkdir(parents=True, exist_ok=True)
        tmp = CACHE_LECTURA.with_suffix(f".{os.getpid()}.tmp")
        tmp.write_bytes(pickle.dumps(c))
        os.replace(tmp, CACHE_LECTURA)
    except OSError:  # sin permiso de escritura: funciona igual, solo más lento
        pass


def leer(dir_: Path | None = None, hoy: dt.date | None = None) -> list[dict]:
    d = dir_ or carpeta()
    hoy = hoy or dt.date.today()
    if not d.exists():
        return []
    cache, out, cambio = _cargar_cache(), [], False
    for p in sorted(d.glob("*.xls[xm]")):
        if p.name.startswith(("~$", ".")):
            continue
        st = p.stat()
        clave = (str(p.resolve()), st.st_mtime, st.st_size, hoy.isoformat())
        r = cache.get(p.name)
        if not (r and r[0] == clave):
            r = (clave, leer_archivo(p, hoy))
            if not str(r[1].get("aviso") or "").startswith("No se pudo abrir"):
                cache[p.name] = r  # un archivo a medio bajar no se guarda: se reintenta en la próxima lectura
                cambio = True
        out.append(r[1])
    if cambio:
        _guardar_cache(cache)
    return out


# ------------------------------------------------------------------ SharePoint (Graph)
def sincronizar(dir_: Path | None = None) -> dict:
    """Baja de SharePoint los Excel que cambiaron. {ok, descargados, error}. Nunca escribe en SharePoint."""
    from scm import sharepoint
    sharepoint._cargar_env()
    ref = os.environ.get("SCM_SP_PROCESO_URL", "").strip()
    d = dir_ or carpeta()
    if not ref:
        return {"ok": False, "descargados": 0, "error": "Falta SCM_SP_PROCESO_URL en .env"}
    if not (os.environ.get("SCM_TENANT_ID") and os.environ.get("SCM_CLIENT_ID")):
        return {"ok": False, "descargados": 0, "error": "Falta SCM_TENANT_ID / SCM_CLIENT_ID en .env"}
    if sharepoint.modo() == "app" and not os.environ.get("SCM_CLIENT_SECRET"):
        return {"ok": False, "descargados": 0, "error": "Falta SCM_CLIENT_SECRET (TI)"}
    try:
        tok = sharepoint._token(interactivo=False)
        base, ruta, it = sharepoint.ubicar(ref, tok)
        it = sharepoint._item(base, ruta, it, tok)
        estado_f = d / ".estado_sharepoint.json"
        estado = json.loads(estado_f.read_text(encoding="utf-8")) if estado_f.exists() else {}
        n = 0
        for h in sharepoint._hijos(base, it["id"], tok):
            if "folder" in h or not h["name"].lower().endswith((".xlsx", ".xlsm")):
                continue
            local = d / h["name"]
            if estado.get(h["id"]) != h["lastModifiedDateTime"] or not local.exists():
                sharepoint._bajar(base, h, local, tok)
                estado[h["id"]] = h["lastModifiedDateTime"]
                n += 1
        d.mkdir(parents=True, exist_ok=True)
        estado_f.write_text(json.dumps(estado, indent=1), encoding="utf-8")
        return {"ok": True, "descargados": n, "error": None}
    except Exception as ex:
        return {"ok": False, "descargados": 0, "error": str(ex)[:200]}


def obtener(hoy: dt.date | None = None, cada_s: int = 300) -> dict:
    """Sincroniza (como mucho cada 2 min) y lee. {archivos, sync, carpeta}. Lo usa el tablero en cada «Actualizar»."""
    if _ESTADO["resultado"] is not None and _ESTADO["hasta"] > time.time():
        return _ESTADO["resultado"]
    sync = sincronizar()
    try:
        archivos = leer(hoy=hoy)
    except Exception as ex:
        archivos, sync = [], {**sync, "error": f"lectura: {ex}"[:200]}
    res = {"archivos": archivos, "sync": sync, "carpeta": str(carpeta())}
    _ESTADO.update(hasta=time.time() + cada_s, resultado=res)
    return res


# ------------------------------------------------------------------ cruce con el sistema
def cruce(archivos: list[dict], sistema: dict[str, dict], hoy: dt.date) -> list[dict]:
    """Una fila por serie de Excel: último día real, sistema ese día, diferencia, acumulado y plan de hoy.

    sistema: {clave: {fecha: valor}} (tablero._series_sistema)."""
    caja = sistema.get("caja_final", {})
    # Copias entre archivos: si dos Excel tienen los mismos números reales (≥ 3 días), el dato es del archivo «dueño»
    # (el que tiene esa columna configurada y cruza con el sistema; si no, el de menor número) y los demás son copia
    # (pasa con «Entrega listo en caja final» y «Engaste» de la plantilla en 01/02/03/10/11 y con 05A = 05).
    firmas: dict = {}
    for a in sorted(archivos, key=lambda x: x["orden"]):
        for s in a["series"]:
            reales = tuple(sorted((f, round(v)) for f, (v, r) in s["dias"].items() if r and INICIO <= f < hoy and v))
            if len(reales) >= 3:
                firmas.setdefault(reales, []).append((a, s))
    duenio = {}
    for grupo in firmas.values():
        if len(grupo) > 1:
            # el nombre de columna más repetido es el original (08 «ensobrado» con números de «caja final» es la copia)
            nombres = [x[1]["columna"] for x in grupo]
            comun = max(set(nombres), key=nombres.count)
            cand = [x for x in grupo if x[1]["columna"] == comun] or grupo
            jefe = min(cand, key=lambda x: (x[1]["sistema"] is None, x[1]["regla"] != "tecleado", x[0]["orden"]))
            for a, s in grupo:
                if s is not jefe[1]:
                    duenio[id(s)] = f"{jefe[0]['archivo']} · {jefe[1]['etiqueta']}"
    filas = []
    for a in sorted(archivos, key=lambda x: x["orden"]):
        if not a["series"]:
            filas.append({"orden": a["orden"], "archivo": a["archivo"], "area": a["area"], "etiqueta": "—",
                          "estado": "SIN_DATOS", "nota": a["aviso"] or "Sin columnas «cantidad de …»", "modificado": a["modificado"]})
        for s in a["series"]:
            reales = {f: v for f, (v, r) in s["dias"].items() if r and INICIO <= f < hoy}
            ult = max(reales) if reales else None
            sis = sistema.get(s["sistema"] or "", {})
            v_sis = sis.get(ult) if ult else None
            comunes = [f for f in reales if sis.get(f) is not None]
            acum_x, acum_s = sum(reales[f] for f in comunes), sum(sis[f] for f in comunes)
            plan_hoy = s["dias"].get(hoy, (None, False))[0]
            plan_rest = sum(v for f, (v, r) in s["dias"].items() if f >= hoy and not r)
            # ¿copió la caja final del PCP en vez del dato de su área? (pasa en 08, 11, 13 y la plantilla)
            iguales = [f for f in reales if caja.get(f) and abs(reales[f] - caja[f]) < 1]
            copia = s["sistema"] != "caja_final" and len(iguales) >= 3 and len(iguales) >= .6 * len(reales)
            if not reales:
                estado, nota = "SIN_REAL", "Aún no marca ningún día como real («cerrado» / «ya se fabricó»)"
            elif id(s) in duenio:
                estado, nota = "COPIA", f"Mismos números que {duenio[id(s)]}: no es un dato propio de esta área"
            elif copia:
                estado, nota = "COPIA", f"Los días reales son la caja final del PCP ({len(iguales)} de {len(reales)} días), no el dato del área"
            elif not s["sistema"]:
                estado, nota = "SOLO_EXCEL", "No existe en Satélite ni en el ERP: solo lo registra este Excel"
            elif v_sis is None:
                estado, nota = "SIN_SISTEMA", "El sistema no tiene dato ese día"
            else:
                dif = (reales[ult] - v_sis) / v_sis if v_sis else 0
                estado = "CUADRA" if abs(dif) <= TOLERANCIA else "DIFIERE"
                nota = None if estado == "CUADRA" else f"Excel {reales[ult]:,.0f} vs sistema {v_sis:,.0f} ({dif:+.1%})"
            filas.append({"orden": a["orden"], "archivo": a["archivo"], "area": a["area"], "etiqueta": s["etiqueta"],
                          "hoja": s["hoja"], "sistema": s["sistema"], "regla": s["regla"],
                          "ultimo_fecha": str(ult) if ult else None, "ultimo_excel": reales.get(ult) if ult else None,
                          "ultimo_sistema": v_sis, "trabajadores": s["trabajadores"].get(ult) if ult else None,
                          "acum_excel": sum(reales.values()), "dias_reales": len(reales),
                          "acum_comun_excel": acum_x if comunes else None, "acum_comun_sistema": acum_s if comunes else None,
                          "plan_hoy": plan_hoy, "plan_restante": plan_rest, "estado": estado, "nota": nota,
                          "modificado": a["modificado"], "tablero": a.get("tablero"), "cabecera": a.get("cabecera") or {},
                          "diario": [{"fecha": str(f), "excel": v, "real": r, "sistema": sis.get(f)}
                                     for f, (v, r) in sorted(s["dias"].items()) if INICIO <= f <= hoy]})
    return filas


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--sincronizar", action="store_true")
    ap.add_argument("--carpeta")
    a = ap.parse_args(argv)
    from scm import sharepoint
    sharepoint._cargar_env()
    d = Path(a.carpeta) if a.carpeta else carpeta()
    if a.sincronizar:
        print("SharePoint:", sincronizar(d))
    hoy = dt.date.today()
    arch = leer(d, hoy)
    if not arch:
        print(f"No hay Excel en {d}")
        return 1
    print("(sin cruzar con Satélite/Power BI: el cruce con el sistema se ve en el tablero, sección Seguimiento operativo)")
    for x in cruce(arch, {}, hoy):
        print(f"{x['archivo'][:22]:22} {x['etiqueta'][:24]:24} último real {x.get('ultimo_fecha') or '-':10} "
              f"{(x.get('ultimo_excel') or 0):>10,.0f}  acum {(x.get('acum_excel') or 0):>11,.0f}  "
              f"plan hoy {(x.get('plan_hoy') or 0):>9,.0f}  {x['estado']}")
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
