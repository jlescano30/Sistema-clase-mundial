"""Wilson en Microsoft Teams por Socket Mode (Teams SDK de Python, preview).

Por qué así:
  · Socket Mode: el contenedor ABRE una conexión de salida (WebSocket, 443) hacia Teams. No se publica nada a internet,
    no hace falta DNS ni certificado ni abrir puertos de entrada.
  · Este proceso NO calcula nada ni toca bases de datos: recibe la pregunta, se la pasa a la Torre por la red interna de
    Docker (POST /api/wilson/canal con SCM_API_KEY) y devuelve la respuesta. Lista blanca, límite y auditoría los aplica
    la Torre (scm.wilson.atender), igual que en la web y WhatsApp. Por eso este contenedor no recibe las credenciales
    de SQL Server ni de SharePoint.

Variables (docker-compose las toma del .env del servidor; nunca en git):
  CLIENT_ID      = SCM_TEAMS_APP_ID      (Bot ID / App ID del registro de Entra)
  CLIENT_SECRET  = SCM_TEAMS_APP_SECRET
  TENANT_ID      = SCM_TEAMS_TENANT_ID   (Unilene; además filtra: solo responde a usuarios de este tenant)
  SCM_API_KEY    = clave interna de la Torre · SCM_TORRE_API = http://api:8080

Uso:
  python -m scm.wilson_teams_socket --probar   valida credenciales (token de Entra) y la conexión con la Torre, y sale
  python -m scm.wilson_teams_socket            conecta el socket (amer, emea, apac) y atiende mensajes
Requisitos de red (solo salida, 443): login.microsoftonline.com · *.botapi.skype.com · *.service.signalr.net
  (permitir WebSocket) · smba.trafficmanager.net.
"""
from __future__ import annotations

import asyncio
import logging
import os
import sys

import requests

log = logging.getLogger("wilson.teams")
NO_AUTORIZADO = "No estás autorizado para consultar la Torre de Control. Pide acceso a Data & Analytics."
ERROR = "No pude consultar la Torre de Control en este momento. Intenta en unos minutos."
_TAREAS: set = set()


def _torre() -> str:
    return os.getenv("SCM_TORRE_API", "http://api:8080").rstrip("/")


def consultar_torre(usuario: str, pregunta: str, timeout: int = 90) -> str:
    """Pregunta a la Torre por la red interna. Devuelve el texto listo para Teams."""
    r = requests.post(f"{_torre()}/api/wilson/canal", timeout=timeout,
                      headers={"X-Api-Key": os.getenv("SCM_API_KEY", "")},
                      json={"canal": "teams", "usuario": usuario or "", "pregunta": (pregunta or "")[:1000]})
    r.raise_for_status()
    return r.json().get("respuesta") or NO_AUTORIZADO


def tenant_valido(tenant: str | None) -> bool:
    """Solo personas del tenant de Unilene (si TENANT_ID está definido)."""
    esperado = os.getenv("TENANT_ID")
    return not esperado or not tenant or tenant == esperado


def probar() -> int:
    """Valida sin abrir el socket: 1) token de Entra con el Bot ID y el secreto, 2) Torre alcanzable con la clave."""
    ok = True
    cid, sec, ten = os.getenv("CLIENT_ID"), os.getenv("CLIENT_SECRET"), os.getenv("TENANT_ID")
    faltan = [n for n, v in (("CLIENT_ID", cid), ("CLIENT_SECRET", sec), ("TENANT_ID", ten), ("SCM_API_KEY", os.getenv("SCM_API_KEY"))) if not v]
    if faltan:
        print("FALTA en el .env:", ", ".join(faltan))
        return 2
    try:
        t = requests.post(f"https://login.microsoftonline.com/{ten}/oauth2/v2.0/token", timeout=20, data={
            "grant_type": "client_credentials", "client_id": cid, "client_secret": sec,
            "scope": "https://api.botframework.com/.default"}).json()
        if t.get("access_token"):
            print(f"OK  credenciales del bot: token de Entra emitido (vence en {t.get('expires_in')} s)")
        else:
            ok = False
            print(f"ERROR credenciales: {t.get('error')} · {str(t.get('error_description', ''))[:160]}")
    except Exception as ex:
        ok = False
        print(f"ERROR sin salida a login.microsoftonline.com: {ex}")
    try:
        h = requests.get(f"{_torre()}/api/health", timeout=15)
        print(f"OK  Torre alcanzable ({_torre()}/api/health → {h.status_code})")
        r = requests.post(f"{_torre()}/api/wilson/canal", timeout=60, headers={"X-Api-Key": os.getenv("SCM_API_KEY", "")},
                          json={"canal": "teams", "usuario": "prueba-conexion", "pregunta": "menu"})
        if r.status_code == 401:
            ok = False
            print("ERROR la Torre rechazó SCM_API_KEY (debe ser la misma en los dos contenedores)")
        else:
            print(f"OK  endpoint interno de Wilson responde ({r.status_code})")
    except Exception as ex:
        ok = False
        print(f"ERROR no llego a la Torre en {_torre()}: {ex}")
    for host in ("https://login.botframework.com", "https://smba.trafficmanager.net"):
        try:
            requests.get(host, timeout=10)
            print(f"OK  salida a {host}")
        except Exception as ex:
            print(f"AVISO sin salida a {host}: {str(ex)[:100]}")
    print("Listo: ya puede conectarse el socket." if ok else "Corrige los errores antes de conectar el socket.")
    return 0 if ok else 1


def main() -> None:
    from microsoft_teams.api import MessageActivity
    from microsoft_teams.api.activities.typing import TypingActivityInput
    from microsoft_teams.apps import ActivityContext, App

    app = App(socket_mode=True)   # CLIENT_ID / CLIENT_SECRET / TENANT_ID desde el entorno

    async def _responder(ctx: ActivityContext[MessageActivity], usuario: str, texto: str) -> None:
        try:
            resp = await asyncio.to_thread(consultar_torre, usuario, texto)
        except Exception as ex:
            log.warning("Torre no respondió: %s", str(ex)[:200])
            resp = ERROR
        await ctx.send(resp)

    @app.on_message
    async def mensaje(ctx: ActivityContext[MessageActivity]) -> None:
        act = ctx.activity
        conv = act.conversation
        tenant = (getattr(conv, "tenant_id", None)
                  or getattr(getattr(act.channel_data, "tenant", None) or object(), "id", None))
        if not tenant_valido(tenant):
            return   # fuera de Unilene: silencio
        texto = (act.strip_mentions_text().text if hasattr(act, "strip_mentions_text") else act.text) or ""
        usuario = getattr(act.from_, "aad_object_id", None) or ""
        await ctx.send(TypingActivityInput())
        # se responde en segundo plano: el socket exige acusar el mensaje en < 25 s y una pregunta abierta puede tardar
        t = asyncio.create_task(_responder(ctx, usuario, texto.strip()))
        _TAREAS.add(t)
        t.add_done_callback(_TAREAS.discard)

    sm = app.socket_mode
    if sm is not None:
        for ev in ("ready", "disconnected", "reconnected"):
            sm.events.on(ev, lambda *a, _ev=ev: log.info("socket %s %s", _ev, a[0] if a else ""))
    log.info("Wilson Teams (Socket Mode) conectando · Torre en %s", _torre())
    asyncio.run(app.start())


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
    sys.exit(probar()) if "--probar" in sys.argv else main()
