"""Descarga los Excel/CSV de SharePoint y OneDrive por Microsoft Graph (SOLO LECTURA) y convierte las pestañas en tablas.

Fuentes (en .env; se acepta el link tal como se copia del navegador o "unidad|ruta"):
  SCM_SP_PCP_URL     UNIFICADO PCP.xlsm   (OneDrive de desarrollotic, carpeta Compartido_Produccion)
  SCM_SP_CUADRO_URL  cuadro_margenes_mexico ok.xlsx (sitio ProyectoLicitacin-Mxico)
  SCM_SP_HUB_URL     carpeta Hub de Datos > Documentos > Datos e IA  (se baja con subcarpetas)
  SCM_SP_ARCHIVOS    (opcional) más archivos: "unidad|ruta;unidad|ruta" (unidad = sitio:host:/sites/x | usuario:upn | drive:id)

Dos formas de autenticarse (SCM_SP_MODO):
  usuario  Inicias sesión UNA vez con tu cuenta (código en https://microsoft.com/devicelogin); ves lo mismo que ves en
           el navegador. Necesita SCM_TENANT_ID y SCM_CLIENT_ID; NO necesita secreto. En la app de Entra:
           Autenticación > "Permitir flujos de clientes públicos" = Sí; permisos delegados Files.Read.All y
           Sites.Read.All. El token se guarda en ~/.scm/msal_cache.json (fuera del repo).
  app      Sin persona (para el servidor y el job cada 30 min). Necesita además SCM_CLIENT_SECRET (el VALOR del
           secreto, no su ID). Permiso de aplicación Sites.Selected + concesión de lectura a cada sitio (HubdeDatos,
           ProyectoLicitacin-Mxico y el OneDrive de desarrollotic) o, más amplio, Files.Read.All.
  Si no se indica: app cuando hay secreto, usuario cuando no.
  El "ID de objeto" de la app NO se usa para conectarse (sirve solo para administrarla en Entra).

Solo descarga lo que cambió (fecha de modificación en SharePoint); escribe de forma atómica (.parcial -> final).

  python -m scm.sharepoint --login            # modo usuario: inicia sesión y guarda el token
  python -m scm.sharepoint --probar           # muestra cada fuente con su fecha en SharePoint, sin descargar
  python -m scm.sharepoint --todo             # descarga PCP, cuadro y Hub + todas las pestañas a data/bronze/sharepoint
  python -m scm.sharepoint --resolver "<link>"  # traduce un link a "unidad|ruta"
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import re
import sys
import urllib.parse
from pathlib import Path

GRAPH = "https://graph.microsoft.com/v1.0"
ROOT = Path(__file__).resolve().parents[2]
DATOS_DEFECTO = ROOT.parent / "Sistema Produccion Clase Mundial" / "Proyecto Mexico"
HUB_DESTINO = ROOT / "data" / "sharepoint" / "hub"
CACHE = Path.home() / ".scm" / "msal_cache.json"
SCOPES_USUARIO = ["Files.Read.All", "Sites.Read.All"]


def _cargar_env() -> None:
    env = ROOT / ".env"
    if env.exists():
        for linea in env.read_text(encoding="utf-8-sig").splitlines():
            if "=" in linea and not linea.lstrip().startswith("#"):
                k, v = linea.split("=", 1)
                v = v.split(" #", 1)[0].strip().strip('"').strip("'")
                if v:
                    os.environ.setdefault(k.strip(), v)


def modo() -> str:
    m = os.environ.get("SCM_SP_MODO", "").strip().lower()
    return m if m in ("app", "usuario") else ("app" if os.environ.get("SCM_CLIENT_SECRET") else "usuario")


def fuentes() -> list[tuple[str, str, str]]:
    """(nombre, link o unidad|ruta, tipo archivo|carpeta)."""
    out = [(n, os.environ[k], t) for n, k, t in (("PCP", "SCM_SP_PCP_URL", "archivo"),
                                                  ("Cuadro licitación", "SCM_SP_CUADRO_URL", "archivo"),
                                                  ("Hub de Datos", "SCM_SP_HUB_URL", "carpeta")) if os.environ.get(k)]
    for x in filter(None, (s.strip() for s in os.environ.get("SCM_SP_ARCHIVOS", "").split(";"))):
        out.append((x.rsplit("/", 1)[-1], x, "archivo"))
    return out


def configurado() -> bool:
    _cargar_env()
    base = os.environ.get("SCM_TENANT_ID") and os.environ.get("SCM_CLIENT_ID") and fuentes()
    return bool(base and (modo() == "usuario" or os.environ.get("SCM_CLIENT_SECRET")))


# ------------------------------------------------------------------ token
def _token(interactivo: bool = False) -> str:
    import msal
    tenant, cid = os.environ["SCM_TENANT_ID"], os.environ["SCM_CLIENT_ID"]
    autoridad = f"https://login.microsoftonline.com/{tenant}"
    if modo() == "app":
        app = msal.ConfidentialClientApplication(cid, client_credential=os.environ["SCM_CLIENT_SECRET"], authority=autoridad)
        tok = app.acquire_token_for_client(scopes=["https://graph.microsoft.com/.default"])
    else:
        cache = msal.SerializableTokenCache()
        if CACHE.exists():
            cache.deserialize(CACHE.read_text(encoding="utf-8"))
        app = msal.PublicClientApplication(cid, authority=autoridad, token_cache=cache)
        cuentas = app.get_accounts()
        tok = app.acquire_token_silent(SCOPES_USUARIO, account=cuentas[0]) if cuentas else None
        if not tok:
            if not interactivo:
                raise RuntimeError("Sin sesión de SharePoint: ejecute  python -m scm.sharepoint --login")
            flujo = app.initiate_device_flow(scopes=SCOPES_USUARIO)
            if "user_code" not in flujo:
                raise RuntimeError(f"No se pudo iniciar el login: {flujo.get('error_description', flujo)}")
            print(flujo["message"], flush=True)  # "Abra https://microsoft.com/devicelogin e ingrese el código XXXX"
            tok = app.acquire_token_by_device_flow(flujo)
        if cache.has_state_changed:
            CACHE.parent.mkdir(parents=True, exist_ok=True)
            CACHE.write_text(cache.serialize(), encoding="utf-8")
            try:
                os.chmod(CACHE, 0o600)
            except OSError:
                pass
    if not tok or "access_token" not in tok:
        raise RuntimeError(f"Microsoft no entregó token: {(tok or {}).get('error')} {(tok or {}).get('error_description', '')[:300]}")
    return tok["access_token"]


def _get(url: str, tok: str, stream: bool = False):
    import requests
    r = requests.get(url, headers={"Authorization": f"Bearer {tok}"}, timeout=180, stream=stream)
    if r.status_code >= 400:
        pista = {401: "token inválido o vencido", 403: "la app/usuario no tiene permiso sobre ese sitio o archivo",
                 404: "no existe la ruta o no es visible con este permiso"}.get(r.status_code, "")
        raise RuntimeError(f"Graph {r.status_code} ({pista}) en {url.split('?')[0][-100:]}: {r.text[:200]}")
    return r


# ------------------------------------------------------------------ links -> drive + ruta
def _q(ruta: str) -> str:
    return urllib.parse.quote(ruta.strip("/"))


def _base_sitio(host: str, sitio: str, tok: str, cache={}) -> str:
    clave = (host, sitio)
    if clave not in cache:
        s = _get(f"{GRAPH}/sites/{host}:/sites/{sitio}", tok).json()
        cache[clave] = f"{GRAPH}/sites/{s['id']}/drive"
    return cache[clave]


def _upn_de_personal(seg: str) -> str:
    """desarrollotic_unilene_com -> desarrollotic@unilene.com (convención de OneDrive)."""
    partes = seg.split("_")
    return f"{'_'.join(partes[:-2])}@{partes[-2]}.{partes[-1]}" if len(partes) >= 3 else seg


def ubicar(ref: str, tok: str) -> tuple[str, str | None, dict | None]:
    """Link o 'unidad|ruta' -> (base del drive, ruta dentro del drive | None, driveItem si vino por /shares)."""
    ref = ref.strip()
    if "|" in ref and not ref.lower().startswith("http"):
        unidad, _, ruta = ref.partition("|")
        tipo, _, valor = unidad.partition(":")
        if tipo == "usuario":
            return f"{GRAPH}/users/{urllib.parse.quote(valor)}/drive", ruta.strip("/"), None
        if tipo == "sitio":
            host, _, sitio = valor.partition(":")
            return _base_sitio(host, sitio.split("/sites/")[-1].strip("/"), tok), ruta.strip("/"), None
        if tipo == "drive":
            return f"{GRAPH}/drives/{valor}", ruta.strip("/"), None
        raise ValueError(f"Unidad desconocida '{unidad}' (use sitio:, usuario: o drive:)")
    u = urllib.parse.urlparse(ref)
    qs = urllib.parse.parse_qs(u.query)
    camino = urllib.parse.unquote(qs["id"][0]) if "id" in qs else urllib.parse.unquote(u.path)
    # OneDrive personal con ruta directa: /personal/<upn_>/Documents/<ruta>
    m = re.match(r"^/personal/([^/]+)/Documents/(.+)$", camino)
    if m:
        return f"{GRAPH}/users/{urllib.parse.quote(_upn_de_personal(m.group(1)))}/drive", m.group(2), None
    # Biblioteca de un sitio: /sites/<sitio>/Shared Documents/<ruta>  (AllItems.aspx?id=... o ruta directa)
    m = re.match(r"^/sites/([^/]+)/(Shared Documents|Documentos compartidos|Documents)/?(.*)$", camino)
    if m:
        return _base_sitio(u.netloc, m.group(1), tok), m.group(3), None
    # Cualquier otro link de compartir (:x:/s/..., Doc.aspx?sourcedoc=...): se resuelve con /shares
    cod = "u!" + base64.urlsafe_b64encode(ref.encode()).decode().rstrip("=")
    it = _get(f"{GRAPH}/shares/{cod}/driveItem?$select=id,name,size,lastModifiedDateTime,parentReference,folder,file", tok).json()
    return f"{GRAPH}/drives/{it['parentReference']['driveId']}", None, it


def _item(base: str, ruta: str | None, item: dict | None, tok: str) -> dict:
    if item is not None:
        return item
    sel = "$select=id,name,size,lastModifiedDateTime,folder,file,parentReference"
    url = f"{base}/root?{sel}" if not ruta else f"{base}/root:/{_q(ruta)}?{sel}"
    return _get(url, tok).json()


def resolver(link: str) -> dict:
    tok = _token()
    base, ruta, it = ubicar(link, tok)
    it = _item(base, ruta, it, tok)
    pr = it.get("parentReference", {})
    ruta_p = pr.get("path", "").split("root:", 1)[-1].strip("/")
    completa = f"{ruta_p}/{it['name']}".strip("/")
    return {"nombre": it["name"], "drive_id": pr.get("driveId"), "ruta": completa,
            "modificado": it.get("lastModifiedDateTime"), "configurar": f"drive:{pr.get('driveId')}|{completa}"}


# ------------------------------------------------------------------ descarga incremental
def _bajar(base: str, it: dict, local: Path, tok: str) -> None:
    local.parent.mkdir(parents=True, exist_ok=True)
    tmp = local.with_name(local.name + ".parcial")
    with _get(f"{base}/items/{it['id']}/content", tok, stream=True) as r, open(tmp, "wb") as f:
        for parte in r.iter_content(1 << 20):
            f.write(parte)
    tmp.replace(local)  # atómico: el pipeline nunca lee un archivo a medio bajar


def _hijos(base: str, item_id: str, tok: str):
    url = f"{base}/items/{item_id}/children?$select=id,name,size,lastModifiedDateTime,folder,file&$top=200"
    while url:
        j = _get(url, tok).json()
        yield from j.get("value", [])
        url = j.get("@odata.nextLink")


def sincronizar(destino_archivos: Path, destino_hub: Path, solo_probar: bool = False, tok: str | None = None) -> list[dict]:
    estado_f = destino_hub.parent / ".sharepoint_estado.json"
    estado = json.loads(estado_f.read_text(encoding="utf-8")) if estado_f.exists() else {}
    tok = tok or _token()
    res = []

    def procesar(nombre, base, it, local: Path):
        clave = f"{base}|{it['id']}"
        cambio = estado.get(clave) != it["lastModifiedDateTime"] or not local.exists()
        accion = "probar" if solo_probar else ("descargado" if cambio else "sin cambios")
        if cambio and not solo_probar:
            _bajar(base, it, local, tok)
            estado[clave] = it["lastModifiedDateTime"]
        res.append({"fuente": nombre, "archivo": str(local.relative_to(local.parents[1])) if len(local.parents) > 1 else local.name,
                    "local": str(local), "modificado_sharepoint": it["lastModifiedDateTime"],
                    "mb": round(it.get("size", 0) / 1e6, 2), "accion": accion})

    for nombre, ref, tipo in fuentes():
        try:
            base, ruta, it = ubicar(ref, tok)
            it = _item(base, ruta, it, tok)
        except Exception as e:
            res.append({"fuente": nombre, "archivo": "-", "local": "", "modificado_sharepoint": "", "mb": 0, "accion": f"ERROR: {e}"})
            continue
        if "folder" in it:  # carpeta: recorre subcarpetas (Datos e IA > Comercial / Logistica / Produccion)
            pila = [(it["id"], destino_hub)]
            while pila:
                fid, carpeta = pila.pop()
                for h in _hijos(base, fid, tok):
                    if "folder" in h:
                        pila.append((h["id"], carpeta / h["name"]))
                    else:
                        procesar(nombre, base, h, carpeta / h["name"])
        else:
            procesar(nombre, base, it, destino_archivos / it["name"])
    if not solo_probar:
        estado_f.parent.mkdir(parents=True, exist_ok=True)
        estado_f.write_text(json.dumps(estado, indent=1), encoding="utf-8")
    return res


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--destino", default=None, help="carpeta para PCP y cuadro (por defecto SCM_DATOS o Proyecto Mexico)")
    ap.add_argument("--hub-destino", default=None, help="carpeta local para el Hub (por defecto data/sharepoint/hub)")
    ap.add_argument("--login", action="store_true")
    ap.add_argument("--probar", action="store_true")
    ap.add_argument("--todo", action="store_true", help="descarga y convierte todas las pestañas de PCP y cuadro")
    ap.add_argument("--resolver")
    a = ap.parse_args(argv)
    _cargar_env()
    faltan = [k for k in ("SCM_TENANT_ID", "SCM_CLIENT_ID") if not os.environ.get(k)]
    if modo() == "app" and not os.environ.get("SCM_CLIENT_SECRET"):
        faltan.append("SCM_CLIENT_SECRET")
    if faltan:
        print(f"SharePoint sin configurar: complete {', '.join(faltan)} en {ROOT / '.env'}")
        return 2
    print(f"Modo: {modo()}  (tenant {os.environ['SCM_TENANT_ID'][:8]}…, app {os.environ['SCM_CLIENT_ID'][:8]}…)")
    if a.login:
        _token(interactivo=True)
        print("Sesión guardada en", CACHE)
        return 0
    if a.resolver:
        print(json.dumps(resolver(a.resolver), indent=1, ensure_ascii=False))
        return 0
    if not fuentes():
        print("No hay fuentes: complete SCM_SP_PCP_URL, SCM_SP_CUADRO_URL y/o SCM_SP_HUB_URL en .env")
        return 2
    destino = Path(a.destino or os.environ.get("SCM_DATOS") or DATOS_DEFECTO)
    hub_dest = Path(a.hub_destino or os.environ.get("SCM_SP_HUB_DESTINO") or HUB_DESTINO)
    tok = _token(interactivo=modo() == "usuario" and sys.stdin.isatty())
    filas = sincronizar(destino, hub_dest, solo_probar=a.probar or not a.todo, tok=tok)
    errores = 0
    for f in filas:
        errores += f["accion"].startswith("ERROR")
        print(f"{f['accion'][:110]:14} {f['modificado_sharepoint'][:19]:19} {f['mb']:>8} MB  {f['fuente']}: {f['archivo']}")
    if a.todo:
        from scm import hojas
        for f in filas:
            if f["fuente"] in ("PCP", "Cuadro licitación") and f["local"].lower().endswith((".xlsx", ".xlsm")) \
                    and (f["accion"] == "descargado" or not (hojas.DESTINO / hojas._slug(Path(f["local"]).stem)).exists()):
                idx = hojas.exportar(f["local"])
                print(f"  pestañas -> tablas: {Path(f['local']).name}: {len(idx)} hojas en {hojas.DESTINO / hojas._slug(Path(f['local']).stem)}")
        print(f"Hub local: {hub_dest}  (use  --hub \"{hub_dest / 'Produccion'}\"  en scm.ingest)")
    return 1 if errores else 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
