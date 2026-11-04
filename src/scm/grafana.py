"""Conector de SOLO LECTURA a Grafana (SatelliteCore): KPIs de engaste y acondicionado del día y de ayer.

Lee los mismos paneles "stat" que ve planta en Grafana y los vuelca en Reales_Validados.csv, para que la Torre
cuadre con Grafana sin copiar las cifras a mano.

Solo hace dos tipos de llamada (hay una guarda en `_request` que rechaza cualquier otra):
  GET  /api/health, /api/search, /api/dashboards/uid/<uid>
  POST /api/ds/query      (es una consulta de lectura: ejecuta la consulta del panel)
No existe ninguna llamada para crear, modificar ni borrar nada en Grafana.

Credenciales (variables de entorno o .env en la raíz del repo; nunca se imprimen):
  GRAFANA_URL       por defecto http://172.168.60.32:3000
  GRAFANA_TOKEN     token de una service account con rol Viewer (RECOMENDADO)
  GRAFANA_USER / GRAFANA_PASSWORD   alternativa con usuario y contraseña

Uso:
  python -m scm.grafana --probar                       salud + KPIs leídos
  python -m scm.grafana --reales <Reales_Validados.csv> agrega/actualiza hoy y ayer
  python -m scm.grafana --exportar-sql <archivo.md>    documenta la consulta SQL de cada panel (linaje, sin datos)
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import sys
import unicodedata
import urllib.error
import urllib.request
from datetime import date, timedelta
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
URL_DEFECTO = "http://172.168.60.32:3000"
DASHBOARDS = {"engaste-por-personal": "cpjdjt5", "acondicionado": "cp9b825", "acondicionado-detalle": "cpsmx66"}
OPERACIONES = {"ENGASTE": "ENGASTE", "ENGASTES": "ENGASTE", "ACONDICIONADO": "ACONDICIONADO", "ACONDICIONADOS": "ACONDICIONADO",
               "ENROLLADO": "ENROLLADO", "ENSOBRADO": "ENSOBRADO", "ALUPOL": "ALUPOL", "ETIQUETADO": "ETIQUETADO"}
OPERACION_POR_DASHBOARD = {"engaste-por-personal": "ENGASTE", "acondicionado": "ACONDICIONADO", "acondicionado-detalle": None}
DIAS = {"HOY": "hoy", "AYER": "ayer", "MES": "mes"}
GET_PERMITIDOS = ("/api/health", "/api/search", "/api/dashboards/uid/")
POST_PERMITIDOS = ("/api/ds/query",)
COLUMNAS_REALES = ["fecha", "operacion", "cantidad", "fuente", "nota", "eficiencia"]
FUENTE = "Grafana API"


class SinCredenciales(RuntimeError):
    pass


class OperacionNoPermitida(RuntimeError):
    pass


# --------------------------------------------------------------------------- configuración y HTTP

def _cargar_env() -> None:
    env = ROOT / ".env"
    if not env.exists():
        return
    try:
        from dotenv import load_dotenv
        load_dotenv(env, override=False)
        return
    except ImportError:
        pass
    for linea in env.read_text(encoding="utf-8").splitlines():
        linea = linea.strip()
        if linea and not linea.startswith("#") and "=" in linea:
            k, v = linea.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def config() -> dict:
    _cargar_env()
    url = (os.environ.get("GRAFANA_URL") or URL_DEFECTO).rstrip("/")
    token = os.environ.get("GRAFANA_TOKEN", "").strip()
    user, pwd = os.environ.get("GRAFANA_USER", "").strip(), os.environ.get("GRAFANA_PASSWORD", "")
    if token:
        auth = f"Bearer {token}"
    elif user and pwd:
        auth = "Basic " + base64.b64encode(f"{user}:{pwd}".encode()).decode()
    else:
        auth = None
    return {"url": url, "auth": auth}


def _validar(method: str, path: str) -> None:
    m = method.upper()
    ruta = path.split("?", 1)[0]
    if ".." in ruta:
        raise OperacionNoPermitida(f"Ruta no permitida: {ruta}")
    if m == "GET" and ruta.startswith(GET_PERMITIDOS):
        return
    if m == "POST" and ruta in POST_PERMITIDOS:
        return
    raise OperacionNoPermitida(f"El conector de Grafana es de solo lectura: {m} {ruta} no está permitido")


def _request(cfg: dict, method: str, path: str, body: dict | None = None, auth: bool = True, timeout: int = 30):
    """Única salida HTTP del módulo. Rechaza todo lo que no sea lectura."""
    _validar(method, path)
    headers = {"Accept": "application/json", "User-Agent": "scm-torre-control"}
    if auth:
        if not cfg.get("auth"):
            raise SinCredenciales("Faltan credenciales de Grafana: defina GRAFANA_TOKEN (service account Viewer) "
                                  "o GRAFANA_USER y GRAFANA_PASSWORD en el .env del repo")
        headers["Authorization"] = cfg["auth"]
    data = None
    if body is not None:
        data = json.dumps(body).encode()
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(cfg["url"] + path, data=data, headers=headers, method=method.upper())
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode() or "null")
    except urllib.error.HTTPError as e:
        if e.code in (401, 403):
            raise SinCredenciales(f"Grafana rechazó las credenciales ({e.code}); revise GRAFANA_TOKEN o usuario/contraseña") from None
        raise


# --------------------------------------------------------------------------- paneles y valores

def _norm(v) -> str:
    return unicodedata.normalize("NFKD", str(v or "")).encode("ascii", "ignore").decode().upper().strip()


def recorrer_paneles(paneles: list) -> list[dict]:
    """Aplana paneles, incluidos los que están dentro de filas (rows) colapsadas."""
    out = []
    for p in paneles or []:
        hijos = p.get("panels") or []
        if p.get("type") != "row":
            out.append(p)
        out.extend(recorrer_paneles(hijos))
    return out


def clasificar(titulo: str, dashboard: str) -> dict | None:
    """'Engastes Hoy' -> {metrica: unidades, operacion: ENGASTE, dia: hoy}; None si no es un KPI conocido."""
    palabras = _norm(titulo).replace("%", " ").split()
    if not palabras or "AVANCE" in palabras:
        return None
    dia = next((DIAS[w] for w in palabras if w in DIAS), None)
    if dia is None:
        return None
    operacion = next((OPERACIONES[w] for w in palabras if w in OPERACIONES), None)
    metrica = "eficiencia" if "EFICIENCIA" in palabras else "merma" if "MERMA" in palabras else "unidades"
    if operacion is None:
        if metrica == "unidades":
            return None
        operacion = OPERACION_POR_DASHBOARD.get(dashboard)
        if operacion is None:
            return None
    return {"metrica": metrica, "operacion": operacion, "dia": dia}


def _numericos(col) -> list[float]:
    return [float(v) for v in col if isinstance(v, (int, float)) and not isinstance(v, bool)]


def extraer_valor(respuesta: dict, calcs: list[str] | None = None) -> float | None:
    """Valor del stat a partir de la respuesta de /api/ds/query (frames con data.values por columna)."""
    calc = (calcs or ["lastNotNull"])[0]
    valores: list[float] = []
    for res in (respuesta or {}).get("results", {}).values():
        for fr in res.get("frames", []) or []:
            cols = (fr.get("data") or {}).get("values") or []
            campos = (fr.get("schema") or {}).get("fields") or []
            nums = [(i, _numericos(c)) for i, c in enumerate(cols)
                    if (i >= len(campos) or campos[i].get("type") != "time") and _numericos(c)]
            if nums:
                valores.extend(nums[-1][1])
    if not valores:
        return None
    if calc == "sum":
        return sum(valores)
    if calc == "mean":
        return sum(valores) / len(valores)
    if calc == "max":
        return max(valores)
    if calc == "min":
        return min(valores)
    if calc in ("first", "firstNotNull"):
        return valores[0]
    return valores[-1]


def _ds_variable(dash: dict, nombre: str) -> str | None:
    nombre = nombre.strip("${}")
    for v in (dash.get("templating") or {}).get("list", []):
        if v.get("name") == nombre:
            cur = (v.get("current") or {}).get("value")
            return cur if isinstance(cur, str) else None
    return None


def _datasource(objetivo: dict, panel: dict, dash: dict) -> dict | None:
    ds = objetivo.get("datasource") or panel.get("datasource")
    if isinstance(ds, str):
        ds = {"uid": ds}
    if not isinstance(ds, dict) or not ds.get("uid"):
        return None
    uid = ds["uid"]
    if uid.startswith("$"):
        uid = _ds_variable(dash, uid)
        if not uid:
            return None
        ds = {**ds, "uid": uid}
    return ds


def consultar_panel(cfg: dict, panel: dict, dash: dict, desde="now-6h", hasta="now") -> float | None:
    queries = []
    for t in panel.get("targets") or []:
        if t.get("hide"):
            continue
        ds = _datasource(t, panel, dash)
        if ds:
            queries.append({**t, "datasource": ds, "maxDataPoints": 1000, "intervalMs": 60000})
    if not queries:
        return None
    resp = _request(cfg, "POST", "/api/ds/query", {"queries": queries, "from": desde, "to": hasta})
    calcs = ((panel.get("options") or {}).get("reduceOptions") or {}).get("calcs")
    return extraer_valor(resp, calcs)


def dashboard(cfg: dict, uid: str) -> dict:
    return (_request(cfg, "GET", f"/api/dashboards/uid/{uid}") or {}).get("dashboard") or {}


def leer_kpis(cfg: dict | None = None) -> list[dict]:
    cfg = cfg or config()
    out = []
    for nombre, uid in DASHBOARDS.items():
        dash = dashboard(cfg, uid)
        for p in recorrer_paneles(dash.get("panels")):
            if p.get("type") != "stat":
                continue
            c = clasificar(p.get("title", ""), nombre)
            if not c:
                continue
            try:
                valor = consultar_panel(cfg, p, dash)
            except urllib.error.URLError as e:
                print(f"  aviso: panel '{p.get('title')}' sin respuesta ({e})", file=sys.stderr)
                continue
            if valor is not None:
                out.append({**c, "valor": valor, "panel": p.get("title"), "dashboard": nombre})
    return out


# --------------------------------------------------------------------------- salida

def a_reales(kpis: list[dict], hoy: date | None = None) -> pd.DataFrame:
    """Unidades de hoy y ayer -> filas de Reales_Validados (hoy queda como parcial)."""
    hoy = hoy or date.today()
    filas = {}
    for k in kpis:
        if k.get("metrica") != "unidades" or k.get("dia") not in ("hoy", "ayer"):
            continue
        f = hoy if k["dia"] == "hoy" else hoy - timedelta(days=1)
        nota = f"{k['dashboard']} - {k['panel']}" + (" PARCIAL (día en curso)" if k["dia"] == "hoy" else "")
        filas[(f.isoformat(), k["operacion"])] = {"fecha": f.isoformat(), "operacion": k["operacion"],
                                                  "cantidad": int(round(k["valor"])), "fuente": FUENTE, "nota": nota}
    for k in kpis:  # eficiencia del mismo día/operación (Grafana la muestra en % o en fracción)
        clave = None
        if k.get("metrica") == "eficiencia" and k.get("dia") in ("hoy", "ayer"):
            f = hoy if k["dia"] == "hoy" else hoy - timedelta(days=1)
            clave = (f.isoformat(), k["operacion"])
        if clave in filas:
            v = float(k["valor"])
            filas[clave]["eficiencia"] = round(v / 100 if v > 2 else v, 4)
    return pd.DataFrame(list(filas.values()), columns=COLUMNAS_REALES)


def fusionar(existente: pd.DataFrame, nuevo: pd.DataFrame) -> pd.DataFrame:
    """Reemplaza filas fecha+operación cuya fuente empieza por 'Grafana'; las cargadas a mano con otra fuente se respetan."""
    if existente is None or existente.empty:
        return nuevo[COLUMNAS_REALES].reset_index(drop=True)
    ex = existente.copy()
    for c in COLUMNAS_REALES:
        if c not in ex:
            ex[c] = ""
    ex["fecha"] = ex.fecha.astype(str).str[:10]
    ex["operacion"] = ex.operacion.astype(str).str.upper().str.strip()
    manual = ~ex.fuente.fillna("").astype(str).str.strip().str.upper().str.startswith("GRAFANA")
    claves_manual = set(zip(ex.fecha[manual], ex.operacion[manual]))
    claves_nuevas = set(zip(nuevo.fecha, nuevo.operacion))
    queda = ex[manual | ~pd.Series([k in claves_nuevas for k in zip(ex.fecha, ex.operacion)], index=ex.index)]
    agrega = nuevo[[k not in claves_manual for k in zip(nuevo.fecha, nuevo.operacion)]]
    out = pd.concat([queda[COLUMNAS_REALES], agrega[COLUMNAS_REALES]], ignore_index=True)
    return out.sort_values(["fecha", "operacion"]).reset_index(drop=True)


def actualizar_reales(path: str, kpis: list[dict], hoy: date | None = None) -> pd.DataFrame:
    p = Path(path)
    existente = pd.read_csv(p, dtype=str) if p.exists() else pd.DataFrame(columns=COLUMNAS_REALES)
    out = fusionar(existente, a_reales(kpis, hoy))
    out.to_csv(p, index=False, encoding="utf-8")
    return out


def exportar_sql(path: str, cfg: dict | None = None) -> int:
    cfg = cfg or config()
    lineas = ["# Consultas de los paneles de Grafana (linaje SatelliteCore)", "",
              "Generado por `python -m scm.grafana --exportar-sql`. Solo definiciones de consulta, sin datos.", ""]
    n = 0
    for nombre, uid in DASHBOARDS.items():
        dash = dashboard(cfg, uid)
        lineas += [f"## {dash.get('title', nombre)} (`{uid}`)", ""]
        for p in recorrer_paneles(dash.get("panels")):
            for t in p.get("targets") or []:
                consulta = t.get("rawSql") or t.get("expr") or t.get("query") or t.get("rawQuery")
                if not consulta:
                    continue
                ds = _datasource(t, p, dash) or {}
                lineas += [f"### {p.get('title', '(sin título)')} · {t.get('refId', '')}",
                           f"Tipo: {p.get('type')} · datasource: {ds.get('type', '')} {ds.get('uid', '')}", "",
                           "```sql", str(consulta).strip(), "```", ""]
                n += 1
    Path(path).write_text("\n".join(lineas), encoding="utf-8")
    return n


def salud(cfg: dict) -> dict:
    return _request(cfg, "GET", "/api/health", auth=False) or {}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Conector de solo lectura a Grafana")
    ap.add_argument("--probar", action="store_true")
    ap.add_argument("--reales")
    ap.add_argument("--exportar-sql")
    a = ap.parse_args(argv)
    cfg = config()
    try:
        if a.probar:
            try:
                s = salud(cfg)
                print(f"Grafana {cfg['url']}: {s.get('database', '?')} · versión {s.get('version', '?')}")
            except (urllib.error.URLError, OSError) as e:
                print(f"No se pudo contactar a Grafana en {cfg['url']}: {e}", file=sys.stderr)
                return 3
            for k in leer_kpis(cfg):
                print(f"  {k['dashboard']:<22} {k['panel']:<28} {k['operacion']:<14} {k['metrica']:<10} {k['dia']:<5} {k['valor']:,.2f}")
        if a.reales:
            out = actualizar_reales(a.reales, leer_kpis(cfg))
            print(f"OK {a.reales}: {len(out)} filas")
        if a.exportar_sql:
            print(f"OK {a.exportar_sql}: {exportar_sql(a.exportar_sql, cfg)} consultas")
        if not (a.probar or a.reales or a.exportar_sql):
            ap.print_help()
    except SinCredenciales as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 2
    except urllib.error.URLError as e:
        print(f"ERROR: no se pudo contactar a Grafana ({e})", file=sys.stderr)
        return 3
    return 0


if __name__ == "__main__":
    sys.exit(main())
