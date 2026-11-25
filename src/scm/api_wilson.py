"""Canales de Wilson: WhatsApp (Meta Cloud API), Microsoft Teams (Azure Bot / Bot Framework) y prueba web.

Variables del .env del SERVIDOR (nunca en git):
  WhatsApp  SCM_WA_TOKEN (token permanente de usuario del sistema) · SCM_WA_PHONE_ID (phone_number_id)
            SCM_WA_APP_SECRET (firma de los webhooks) · SCM_WA_VERIFY_TOKEN (texto que se pone en Meta al registrar)
            SCM_WILSON_WHATSAPP = teléfonos autorizados con código de país, sin + (51999888777,51911222333)
  Teams     SCM_TEAMS_APP_ID · SCM_TEAMS_APP_SECRET (registro de la app del Azure Bot) · SCM_TEAMS_TENANT_ID (Unilene)
            SCM_WILSON_TEAMS = aadObjectId (Id. de objeto de Entra ID) de los usuarios autorizados
Endpoints (solo estos tres se publican a internet; el resto de la Torre sigue interno):
  GET/POST /api/wilson/whatsapp · POST /api/wilson/teams · POST /api/wilson (prueba, exige la clave de la API)
"""
from __future__ import annotations

import hmac
import os
import time

import requests
from fastapi import APIRouter, BackgroundTasks, Depends, Header, HTTPException, Request
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field

from scm import wilson

router = APIRouter()
WA_API = os.getenv("SCM_WA_API_VERSION", "v21.0")
BOT_OPENID = "https://login.botframework.com/v1/.well-known/openidconfiguration"
BOT_ISSUER = "https://api.botframework.com"
_JWKS: dict = {}
_TOKEN: dict = {}


def _tablero():
    from scm import api
    return api.tablero_actual(15)


def _gold():
    from scm import api
    g = dict(api.gold.tablas())
    g["_generado"] = api.gold.generado()
    return g


# ------------------------------------------------------------------ prueba web
class Consulta(BaseModel):
    pregunta: str = Field(..., max_length=1000)


def _clave(x_api_key: str | None = Header(None)) -> str:
    """La prueba web exige SIEMPRE SCM_API_KEY (no acepta la cabecera del proxy, que desde internet se podría falsificar)."""
    clave = os.getenv("SCM_API_KEY")
    if not clave or not x_api_key or not hmac.compare_digest(x_api_key, clave):
        raise HTTPException(401, "Falta la clave de la API (X-Api-Key)")
    return "web"


@router.post("/api/wilson")
def wilson_web(c: Consulta, user: str = Depends(_clave)):
    """Probar a Wilson sin WhatsApp ni Teams (misma lógica que los canales). Solo red interna."""
    return {"respuesta": wilson.atender("web", user, c.pregunta, _tablero, _gold)}


class ConsultaCanal(BaseModel):
    canal: str = Field(..., pattern="^teams$")
    usuario: str = Field("", max_length=80)
    pregunta: str = Field(..., max_length=1000)


@router.post("/api/wilson/canal")
def wilson_canal(c: ConsultaCanal, _: str = Depends(_clave)):
    """Conector interno de Teams por Socket Mode (scm.wilson_teams_socket, otro contenedor en la red de Docker).
    Exige SCM_API_KEY y aplica la lista blanca, el límite y la auditoría del canal. respuesta None = no autorizado."""
    r = wilson.atender(c.canal, c.usuario, c.pregunta, _tablero, _gold)
    return {"respuesta": wilson.para_teams(r) if r else None}


# ------------------------------------------------------------------ WhatsApp (Meta Cloud API)
@router.get("/api/wilson/whatsapp", response_class=PlainTextResponse)
def whatsapp_verificar(request: Request):
    """Meta llama una vez al registrar el webhook: devolver hub.challenge si el token coincide."""
    p = request.query_params
    if p.get("hub.mode") == "subscribe" and os.getenv("SCM_WA_VERIFY_TOKEN") and \
            p.get("hub.verify_token") == os.getenv("SCM_WA_VERIFY_TOKEN"):
        return p.get("hub.challenge", "")
    raise HTTPException(403, "token de verificación incorrecto")


def _wa_enviar(telefono: str, texto: str) -> None:
    tok, pid = os.getenv("SCM_WA_TOKEN"), os.getenv("SCM_WA_PHONE_ID")
    if not (tok and pid):
        return
    for i in range(0, len(texto), 4000):  # límite de WhatsApp: 4096 caracteres por mensaje
        requests.post(f"https://graph.facebook.com/{WA_API}/{pid}/messages", timeout=20,
                      headers={"Authorization": f"Bearer {tok}"},
                      json={"messaging_product": "whatsapp", "to": telefono, "type": "text",
                            "text": {"preview_url": False, "body": texto[i:i + 4000]}})


def _wa_atender(telefono: str, texto: str) -> None:
    r = wilson.atender("whatsapp", telefono, texto, _tablero, _gold)
    if r:
        _wa_enviar(telefono, r)


@router.post("/api/wilson/whatsapp")
async def whatsapp_mensaje(request: Request, tareas: BackgroundTasks):
    cuerpo = await request.body()
    if not wilson.firma_whatsapp_valida(cuerpo, request.headers.get("X-Hub-Signature-256"), os.getenv("SCM_WA_APP_SECRET")):
        raise HTTPException(401, "firma inválida")
    data = await request.json()
    for e in data.get("entry", []):
        for ch in e.get("changes", []):
            for m in (ch.get("value") or {}).get("messages", []) or []:
                if m.get("type") == "text":   # solo texto: audio, imágenes y archivos se ignoran
                    tareas.add_task(_wa_atender, m.get("from", ""), (m.get("text") or {}).get("body", ""))
    return {"ok": True}   # Meta exige respuesta rápida; Wilson contesta en segundo plano


# ------------------------------------------------------------------ Microsoft Teams (Bot Framework)
def validar_jwt_teams(autorizacion: str | None, service_url: str | None) -> dict:
    """Valida el JWT que el Bot Connector de Microsoft pone en Authorization. Lanza HTTPException si no es válido."""
    import jwt
    app_id = os.getenv("SCM_TEAMS_APP_ID")
    if not app_id or not autorizacion or not autorizacion.startswith("Bearer "):
        raise HTTPException(401, "sin token")
    if not _JWKS.get("cliente") or time.time() - _JWKS.get("t", 0) > 86400:
        uri = requests.get(BOT_OPENID, timeout=15).json()["jwks_uri"]
        _JWKS.update(cliente=jwt.PyJWKClient(uri), t=time.time())
    tok = autorizacion.split(" ", 1)[1]
    try:
        clave = _JWKS["cliente"].get_signing_key_from_jwt(tok)
        claims = jwt.decode(tok, clave.key, algorithms=["RS256"], audience=app_id, issuer=BOT_ISSUER, leeway=300)
    except Exception as ex:
        raise HTTPException(401, f"token inválido: {str(ex)[:80]}")
    if service_url and claims.get("serviceurl") and claims["serviceurl"].rstrip("/") != service_url.rstrip("/"):
        raise HTTPException(401, "serviceUrl no coincide")
    return claims


def _bot_token() -> str:
    if _TOKEN.get("v") and _TOKEN.get("hasta", 0) > time.time() + 60:
        return _TOKEN["v"]
    ten = os.getenv("SCM_TEAMS_TENANT_ID") or os.getenv("SCM_TENANT_ID") or "botframework.com"
    r = requests.post(f"https://login.microsoftonline.com/{ten}/oauth2/v2.0/token", timeout=20, data={
        "grant_type": "client_credentials", "client_id": os.getenv("SCM_TEAMS_APP_ID"),
        "client_secret": os.getenv("SCM_TEAMS_APP_SECRET"), "scope": "https://api.botframework.com/.default"}).json()
    _TOKEN.update(v=r["access_token"], hasta=time.time() + int(r.get("expires_in", 3600)))
    return _TOKEN["v"]


def _teams_atender(act: dict) -> None:
    de = act.get("from") or {}
    ten = ((act.get("channelData") or {}).get("tenant") or {}).get("id") or (act.get("conversation") or {}).get("tenantId")
    if os.getenv("SCM_TEAMS_TENANT_ID") and ten and ten != os.getenv("SCM_TEAMS_TENANT_ID"):
        return   # solo usuarios del tenant de Unilene
    texto = (act.get("text") or "").replace("<at>Wilson</at>", "").strip()
    r = wilson.atender("teams", de.get("aadObjectId", ""), texto, _tablero, _gold)
    if not r:
        r = "No estás autorizado para consultar la Torre de Control. Pide acceso a Data & Analytics."
    url = act["serviceUrl"].rstrip("/") + f"/v3/conversations/{act['conversation']['id']}/activities/{act['id']}"
    requests.post(url, timeout=20, headers={"Authorization": f"Bearer {_bot_token()}"},
                  json={"type": "message", "text": wilson.para_teams(r), "textFormat": "markdown", "replyToId": act["id"]})


@router.post("/api/wilson/teams")
async def teams_mensaje(request: Request, tareas: BackgroundTasks):
    act = await request.json()
    validar_jwt_teams(request.headers.get("Authorization"), act.get("serviceUrl"))
    if act.get("type") == "message" and act.get("text"):
        tareas.add_task(_teams_atender, act)
    return {}
