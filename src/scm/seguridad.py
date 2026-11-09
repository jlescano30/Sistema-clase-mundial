"""Dependencia de usuario compartida por la API principal (scm.api) y los routers (scm.api_pcp).

El usuario autenticado lo inyecta el proxy de Entra ID (App Proxy / Easy Auth) en la cabecera
X-MS-CLIENT-PRINCIPAL-NAME. Sin proxy (desarrollo) las escrituras exigen SCM_API_KEY si está definida.
Vive aparte para que los routers la importen sin import circular con scm.api.
"""
from __future__ import annotations

import os

from fastapi import Header, HTTPException


def usuario(x_ms_client_principal_name: str | None = Header(None), x_api_key: str | None = Header(None)) -> str:
    if x_ms_client_principal_name:
        return x_ms_client_principal_name
    clave = os.environ.get("SCM_API_KEY")
    if clave and x_api_key != clave:
        raise HTTPException(401, "No autenticado")
    return "desarrollo"
