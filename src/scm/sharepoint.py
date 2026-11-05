"""Lee los Excel de SharePoint / OneDrive DIRECTO por Microsoft Graph (sin descargar a mano). SOLO LECTURA.

Credencial: una app de Microsoft Entra (no un usuario/contraseña): SCM_TENANT_ID, SCM_CLIENT_ID, SCM_CLIENT_SECRET.
  Permiso recomendado: Sites.Selected (solo los sitios autorizados, lectura). Para un archivo en el OneDrive de
  una persona haría falta Files.Read.All (todos los OneDrive): mejor mover ese archivo al sitio del equipo.

Archivos (SCM_SP_ARCHIVOS, separados por ';'; cada uno  <unidad>|<ruta dentro de la biblioteca>):
  sitio:unilene.sharepoint.com:/sites/<sitio>|Torre de control/Seguimiento operativo/cuadro_margenes_mexico ok.xlsx
  usuario:desarrollotic@unilene.com|Compartido_Produccion/UNIFICADO PCP.xlsm

Solo descarga si el archivo cambió (fecha de modificación de SharePoint), así puede correr cada 5-30 min.

  python -m scm.sharepoint --probar                   # lista los archivos y su fecha, no descarga
  python -m scm.sharepoint --destino /datos           # descarga los que cambiaron
  python -m scm.sharepoint --resolver "<link de compartir>"   # muestra la unidad/ruta para configurar
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import sys
import urllib.parse
from pathlib import Path

GRAPH = "https://graph.microsoft.com/v1.0"


def _cargar_env() -> None:
    env = Path(__file__).resolve().parents[2] / ".env"
    if env.exists():
        for linea in env.read_text(encoding="utf-8").splitlines():
            if "=" in linea and not linea.lstrip().startswith("#"):
                k, v = linea.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"'))


def configurado() -> bool:
    _cargar_env()
    return all(os.environ.get(k) for k in ("SCM_TENANT_ID", "SCM_CLIENT_ID", "SCM_CLIENT_SECRET", "SCM_SP_ARCHIVOS"))


def _token() -> str:
    import msal
    app = msal.ConfidentialClientApplication(
        os.environ["SCM_CLIENT_ID"], client_credential=os.environ["SCM_CLIENT_SECRET"],
        authority=f"https://login.microsoftonline.com/{os.environ['SCM_TENANT_ID']}")
    tok = app.acquire_token_for_client(scopes=["https://graph.microsoft.com/.default"])
    if "access_token" not in tok:
        raise RuntimeError(f"Graph no entregó token: {tok.get('error')} {tok.get('error_description', '')[:200]}")
    return tok["access_token"]


def _get(url: str, tok: str, stream: bool = False):
    import requests
    r = requests.get(url, headers={"Authorization": f"Bearer {tok}"}, timeout=120, stream=stream)
    if r.status_code >= 400:
        raise RuntimeError(f"Graph {r.status_code} en {url.split('?')[0][-90:]}: {r.text[:200]}")
    return r


def archivos() -> list[tuple[str, str]]:
    out = []
    for item in filter(None, (x.strip() for x in os.environ.get("SCM_SP_ARCHIVOS", "").split(";"))):
        unidad, _, ruta = item.partition("|")
        if not ruta:
            raise ValueError(f"SCM_SP_ARCHIVOS mal formado (falta '|'): {item}")
        out.append((unidad.strip(), ruta.strip().strip("/")))
    return out


_drives: dict = {}


def _drive_base(unidad: str, tok: str) -> str:
    """'sitio:host:/sites/x' -> /drives/{id} (biblioteca por defecto); 'usuario:upn' -> /users/{upn}/drive."""
    if unidad in _drives:
        return _drives[unidad]
    tipo, _, valor = unidad.partition(":")
    if tipo == "usuario":
        base = f"{GRAPH}/users/{urllib.parse.quote(valor)}/drive"
    elif tipo == "sitio":
        sitio = _get(f"{GRAPH}/sites/{valor}", tok).json()
        base = f"{GRAPH}/sites/{sitio['id']}/drive"
    elif tipo == "drive":
        base = f"{GRAPH}/drives/{valor}"
    else:
        raise ValueError(f"Unidad desconocida '{unidad}' (use sitio:, usuario: o drive:)")
    _drives[unidad] = base
    return base


def metadatos(unidad: str, ruta: str, tok: str) -> dict:
    base = _drive_base(unidad, tok)
    return _get(f"{base}/root:/{urllib.parse.quote(ruta)}?$select=name,size,lastModifiedDateTime,eTag,id", tok).json()


def sincronizar(destino: Path, solo_probar: bool = False) -> list[dict]:
    destino.mkdir(parents=True, exist_ok=True)
    estado_f = destino / ".sharepoint_estado.json"
    estado = json.loads(estado_f.read_text(encoding="utf-8")) if estado_f.exists() else {}
    tok = _token()
    res = []
    for unidad, ruta in archivos():
        m = metadatos(unidad, ruta, tok)
        local = destino / m["name"]
        cambio = estado.get(ruta) != m["lastModifiedDateTime"] or not local.exists()
        fila = {"archivo": m["name"], "modificado_sharepoint": m["lastModifiedDateTime"], "mb": round(m["size"] / 1e6, 2),
                "accion": "probar" if solo_probar else ("descargado" if cambio else "sin cambios")}
        if cambio and not solo_probar:
            base = _drive_base(unidad, tok)
            tmp = local.with_suffix(local.suffix + ".parcial")
            with _get(f"{base}/items/{m['id']}/content", tok, stream=True) as r, open(tmp, "wb") as f:
                for parte in r.iter_content(1 << 20):
                    f.write(parte)
            tmp.replace(local)  # atómico: el pipeline nunca lee un archivo a medio bajar
            estado[ruta] = m["lastModifiedDateTime"]
        res.append(fila)
    if not solo_probar:
        estado_f.write_text(json.dumps(estado, indent=1), encoding="utf-8")
    return res


def resolver(link: str) -> dict:
    """Link de compartir -> unidad y ruta (requiere permiso de lectura sobre ese archivo)."""
    tok = _token()
    cod = "u!" + base64.urlsafe_b64encode(link.encode()).decode().rstrip("=")
    it = _get(f"{GRAPH}/shares/{cod}/driveItem?$select=name,parentReference", tok).json()
    pr = it["parentReference"]
    ruta = pr.get("path", "").split("root:", 1)[-1].strip("/")
    return {"drive_id": pr.get("driveId"), "ruta": f"{ruta}/{it['name']}".strip("/"),
            "configurar": f"drive:{pr.get('driveId')}|{ruta}/{it['name']}".replace("|/", "|")}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--destino", default=os.environ.get("SCM_DATOS", "/datos"))
    ap.add_argument("--probar", action="store_true")
    ap.add_argument("--resolver")
    a = ap.parse_args(argv)
    _cargar_env()
    if a.resolver:
        print(json.dumps(resolver(a.resolver), indent=1, ensure_ascii=False))
        return 0
    if not configurado():
        print("SharePoint sin configurar (SCM_TENANT_ID, SCM_CLIENT_ID, SCM_CLIENT_SECRET, SCM_SP_ARCHIVOS en .env)")
        return 0
    for f in sincronizar(Path(a.destino), a.probar):
        print(f"{f['accion']:12} {f['modificado_sharepoint']}  {f['mb']:>7} MB  {f['archivo']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
