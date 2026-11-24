"""API + app web/móvil del Sistema de Producción Clase Mundial.

Desarrollo:  cd src && uvicorn scm.api:app --reload --port 8080   ->  http://localhost:8080
Producción:  contenedor Docker (ver Dockerfile y docs/05_Produccion_Despliegue.md), detrás de Entra ID.

El usuario autenticado lo inyecta el proxy de Entra ID (App Proxy / Easy Auth) en la cabecera
X-MS-CLIENT-PRINCIPAL-NAME. Sin proxy (desarrollo) las escrituras exigen SCM_API_KEY si está definida.
"""
from __future__ import annotations

import datetime as dt
import os
from pathlib import Path

import pandas as pd
from fastapi import Depends, FastAPI, Header, HTTPException, Query
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from scm import mapping
from scm.api_pcp import router as router_pcp
from scm.api_wilson import router as router_wilson
from scm.seguridad import usuario  # dependencia de usuario (compartida con los routers)
from scm.store import CaptureStore, GoldStore, asistencia_ajuste, registro_turno, registros

ROOT = Path(__file__).resolve().parents[2]
WEB = ROOT / "dashboard"

app = FastAPI(title="Sistema de Producción Clase Mundial", version="0.2.0")
gold = GoldStore()
_captura: CaptureStore | None = None
app.include_router(router_pcp)  # PCP en base de datos: /api/pcp/*
app.include_router(router_wilson)  # Wilson: WhatsApp, Teams y prueba web (/api/wilson*)


def captura() -> CaptureStore:
    global _captura
    if _captura is None:
        _captura = CaptureStore()
    return _captura


CAUSAS_MERMA = ["Aguja defectuosa", "Hebra rota", "Engaste flojo", "Sellado defectuoso", "Etiqueta errada", "Contaminación", "Otro"]
CAUSAS_PARO = ["Sin material", "Falla de máquina", "Cambio de calibre (setup)", "Falta de personal", "Calidad / liberación", "Mantenimiento", "Otro"]
ESTADOS = ["ASISTENCIA", "TARDANZA", "FALTA", "PERMISO", "DESCANSO_MEDICO", "VACACIONES", "REASIGNADO"]


class RegistroTurno(BaseModel):
    fecha: dt.date
    turno: str = Field(pattern="^T[12]$")
    proceso: str
    orden_fabricacion: str | None = None
    cod_persona: str | None = None
    maquina: str | None = None
    unidades_buenas: float = Field(ge=0)
    unidades_merma: float = Field(0, ge=0)
    causa_merma: str | None = None
    personas: int | None = Field(None, ge=0)
    minutos_paro: float = Field(0, ge=0)
    causa_paro: str | None = None
    comentario: str | None = Field(None, max_length=400)


class AjusteAsistencia(BaseModel):
    fecha: dt.date
    turno: str = Field(pattern="^T[12]$")
    proceso: str
    cod_persona: str
    estado: str
    motivo: str | None = Field(None, max_length=200)


def _validar_proceso(p: str):
    if p not in mapping.PROCESOS:
        raise HTTPException(422, f"proceso debe ser uno de {mapping.PROCESOS}")


@app.get("/api/health")
def health():
    return {"ok": True, "gold_fuente": gold.fuente, "gold_generado": gold.generado()}


@app.get("/api/gold")
def gold_todo():
    """Todas las tablas Gold con la misma estructura que el Excel (lo que consume el dashboard)."""
    return {k: registros(v) for k, v in gold.tablas().items()}


@app.get("/api/gold/{tabla}")
def gold_tabla(tabla: str):
    t = gold.tablas()
    if tabla not in t:
        raise HTTPException(404, f"Tabla {tabla} no existe")
    return registros(t[tabla])


@app.get("/api/headcount")
def headcount(fecha: dt.date | None = Query(None)):
    hc = gold.tablas().get("fact_headcount_proceso_turno")
    if hc is None or hc.empty:
        return []
    hc = hc.copy()
    hc["fecha"] = hc.fecha.astype(str).str[:10]
    f = str(fecha) if fecha else hc.fecha.max()
    return registros(hc[hc.fecha == f])


@app.get("/api/monitor")
def monitor_vivo():
    """Matriz diaria del Gold + lo que planta registró hoy desde la app (ENCAJADO = producto terminado)."""
    t = gold.tablas()
    m = t.get("fact_monitor_dia")
    if m is None or m.empty:
        return {"dias": [], "personal": [], "pedidos": []}
    m = m.copy()
    m["fecha"] = pd.to_datetime(m.fecha).dt.date
    cap = pd.DataFrame(captura().listar(registro_turno))
    if len(cap):
        cap = cap[cap.proceso == "ENCAJADO"]
        cap["fecha"] = pd.to_datetime(cap.fecha).dt.date
        reg = cap.groupby("fecha").unidades_buenas.sum()
        m["produccion_registrada_app"] = m.fecha.map(reg)
        m["produccion_real"] = m.produccion_registrada_app.combine_first(m.produccion_real)
        m["cumplimiento"] = (m.produccion_real / m.meta_dia).where(m.meta_dia > 0)
        m["brecha"] = (m.meta_dia - m.produccion_real).where(m.produccion_real.notna())
        m["brecha_acumulada"] = m.brecha.fillna(0).cumsum().where(m.produccion_real.notna())
    return {"dias": registros(m), "personal": registros(t.get("agg_personal_proceso", pd.DataFrame())),
            "pedidos": registros(t.get("fact_pedidos", pd.DataFrame())),
            "control": registros(t.get("fact_control_proceso_dia", pd.DataFrame())),
            "fuentes": registros(t.get("dim_fuentes_datos", pd.DataFrame())), "generado": gold.generado()}


class Pregunta(BaseModel):
    pregunta: str = Field(min_length=2, max_length=1000)
    historial: list[dict] = Field(default_factory=list, max_length=20)


@app.get("/api/torre")
def torre():
    """Torre de control: estado, ciclo de vida, periodos, recomendaciones, planes, personas, pedidos México, fuentes."""
    from scm.reporte_torre import datos_torre
    return datos_torre(gold.tablas(), gold.generado())


@app.get("/api/vivo")
def produccion_vivo(preset: str = Query("ayer", pattern="^(hoy|ayer|hace7|semana|semana_pasada|mes|mes_anterior|rango)$"),
                    desde: dt.date | None = None, hasta: dt.date | None = None):
    """Producción por rango de fechas (SQL en vivo, caché 5 min; sin SQL usa el Gold): procesos, días, turnos, personas."""
    from scm import vivo
    from scm.reporte_torre import historia
    t = gold.tablas()
    est = t.get("dim_estado_general", pd.DataFrame())
    hoy_gold = pd.to_datetime(est.fecha.iloc[0]).date() if len(est) else dt.date.today()
    hist = [] if vivo.sql_configurado() else historia(t, hoy_gold, desde=dt.date(hoy_gold.year - 1, 1, 1))
    return vivo.resumen(t, hist, preset, desde, hasta)


@app.post("/api/asistente")
def asistente(p: Pregunta, user: str = Depends(usuario)):
    """Asistente IA (Claude con herramientas sobre el Gold); sin API key responde el asesor determinista."""
    from scm import agente
    g = dict(gold.tablas())
    g["_generado"] = gold.generado()
    g["_tablero"] = tablero_actual()  # mismos números que /tablero (meta, ritmo, proyección, veredicto y acciones)
    return agente.responder(p.pregunta, p.historial, g)


@app.post("/api/actualizar", status_code=202)
def actualizar(user: str = Depends(usuario)):
    """Botón «Actualizar»: Satélite (SP oficial) + Hub + PCP -> Gold -> HTML, en segundo plano (~1-2 min)."""
    from scm import actualizar as act
    if not act.en_segundo_plano(sin_sharepoint=True):
        return {"estado": "en curso", **act.estado()}
    return {"estado": "iniciado", "usuario": user}


@app.get("/api/actualizar")
def actualizar_estado():
    from scm import actualizar as act
    e = act.estado()
    return {**e, "log": str(e.get("log", ""))[-3000:]}


@app.get("/torre")
def pagina_torre():
    return FileResponse(WEB / "torre.html")


@app.get("/directorio")
def pagina_directorio_vivo():
    """Directorio en vivo: los mismos números del tablero, en cuadros para la Gerencia."""
    return FileResponse(WEB / "directorio_vivo.html")


@app.get("/directorio/plan")
def pagina_directorio():
    f = ROOT / "data" / "gold" / "directorio.html"  # autocontenido: lo regenera cada actualización
    if not f.exists():
        raise HTTPException(404, "Aún no se generó: POST /api/actualizar o python -m scm.directorio")
    return FileResponse(f)


@app.get("/api/ops/hoy")
def ops_hoy(fecha: dt.date | None = None):
    """Seguimiento operativo EN VIVO (consultas sql/ops directas a producción, solo lectura, caché 60 s)."""
    from scm import ops
    try:
        return ops.resumen_hoy(fecha or dt.date.today())
    except Exception as ex:  # BD no disponible: el tablero sigue con el Gold
        raise HTTPException(503, f"Producción en vivo no disponible: {ex}")


@app.get("/favicon.ico", include_in_schema=False)
def favicon():
    return FileResponse(WEB / "img" / "unilene-icono.png", media_type="image/png")


@app.get("/tablero")
def pagina_tablero():
    return FileResponse(WEB / "tablero.html")


_TABLERO: dict = {}  # último cálculo del tablero (lo reutilizan el asistente y las alertas sin volver a consultar)


def tablero_actual(max_min: int = 15) -> dict | None:
    """Último /api/tablero si tiene menos de `max_min` minutos; si no, lo recalcula (lectura en vivo, ~1-2 min)."""
    import time
    if _TABLERO.get("datos") and time.time() - _TABLERO.get("t", 0) < max_min * 60:
        return _TABLERO["datos"]
    try:
        return api_tablero()
    except Exception:  # sin producción en vivo: el asistente sigue con el Gold
        return _TABLERO.get("datos")


@app.get("/api/alerta")
def api_alerta():
    """Alerta diaria para la Gerencia (nivel, texto corto para WhatsApp/Teams), con los números del tablero."""
    from scm import alertas
    return alertas.alerta(tablero_actual())


@app.get("/api/tablero")
def api_tablero():
    """Meta 05/01: vamos / falta, alerta, flujo, debimos vs hicimos por área, backlog, personas, parte y simulación."""
    import time
    from scm import tablero
    d = tablero.datos(gold.tablas(), gold.generado())
    _TABLERO.update(datos=d, t=time.time())
    return d


@app.get("/api/directorio")
def api_directorio(nuevo: bool = False):
    """Lo que ve el Directorio (subconjunto de /api/tablero; reutiliza el último cálculo de menos de 15 min)."""
    d = api_tablero() if nuevo else tablero_actual(15)
    if not d:
        raise HTTPException(503, "Tablero no disponible")
    cv = d.get("como_vamos") or {}
    return {"hoy": d.get("hoy"), "generado": d.get("generado"), "meta": d.get("meta"), "alerta": d.get("alerta"),
            "vivo": d.get("vivo"), "anomalias": d.get("anomalias", []), "metas_fuente": d.get("metas_fuente"),
            "como_vamos": {k: cv.get(k) for k in ("veredicto", "proyeccion", "capacidad", "fuente")},
            "directorio": d.get("directorio") or {}}


@app.get("/ciclo")
def pagina_ciclo():
    """Ciclo de vida E2E: pedido → loteo → PCP → dispensado → engaste → … → PT, por proyecto y por clave de México."""
    return FileResponse(WEB / "ciclo_e2e.html")


@app.get("/api/ciclo")
def api_ciclo(nuevo: bool = False):
    """Ciclo de vida E2E (mismo cálculo que el Directorio; reutiliza el último tablero de menos de 15 min)."""
    d = api_tablero() if nuevo else tablero_actual(15)
    if not d:
        raise HTTPException(503, "Tablero no disponible")
    return {"hoy": d.get("hoy"), "vivo": d.get("vivo"), **((d.get("directorio") or {}).get("ciclo_e2e") or {})}


@app.get("/api/ciclo/excel")
def api_ciclo_excel():
    from fastapi.responses import Response
    from scm import ciclo_e2e
    c = api_ciclo()
    nombre = f"Ciclo_E2E_Pedido_PT_{c.get('hoy') or dt.date.today()}.xlsx"
    return Response(ciclo_e2e.excel(c), media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f'attachment; filename="{nombre}"'})


@app.get("/monitor")
def pagina_monitor():
    return FileResponse(WEB / "monitor.html")


@app.get("/api/catalogos")
def catalogos():
    return {"procesos": [{"id": p, "nombre": mapping.ETIQUETAS[p].replace("Personas en ", "").capitalize()} for p in mapping.PROCESOS],
            "turnos": [{"id": "T1", "nombre": "T1 07:00-17:00"}, {"id": "T2", "nombre": "T2 19:00-05:00"}],
            "causas_merma": CAUSAS_MERMA, "causas_paro": CAUSAS_PARO, "estados_asistencia": ESTADOS}


@app.post("/api/captura/produccion", status_code=201)
def crear_registro(r: RegistroTurno, user: str = Depends(usuario)):
    _validar_proceso(r.proceso)
    return {"id": captura().insertar(registro_turno, {**r.model_dump(), "usuario": user})}


@app.get("/api/captura/produccion")
def listar_registros(fecha: dt.date | None = None):
    return captura().listar(registro_turno, fecha)


@app.post("/api/captura/asistencia", status_code=201)
def crear_ajuste(a: AjusteAsistencia, user: str = Depends(usuario)):
    _validar_proceso(a.proceso)
    if a.estado not in ESTADOS:
        raise HTTPException(422, f"estado debe ser uno de {ESTADOS}")
    return {"id": captura().insertar(asistencia_ajuste, {**a.model_dump(), "usuario": user})}


@app.get("/api/captura/asistencia")
def listar_ajustes(fecha: dt.date | None = None):
    return captura().listar(asistencia_ajuste, fecha)


@app.get("/")
def inicio():
    return FileResponse(WEB / "index.html")


@app.get("/captura")
def pagina_captura():
    return FileResponse(WEB / "captura.html")


@app.get("/pcp")
def pagina_pcp():
    return FileResponse(WEB / "pcp.html")


app.mount("/static", StaticFiles(directory=WEB), name="static")

# App Angular compilada (web/dist/scm-web/browser), servida en /app con fallback de SPA
ANGULAR = Path(os.environ.get("SCM_WEB_DIST", ROOT / "web" / "dist" / "scm-web" / "browser"))
if ANGULAR.exists():
    @app.get("/app/{ruta:path}")
    def angular(ruta: str = ""):
        f = ANGULAR / ruta
        return FileResponse(f if ruta and f.is_file() else ANGULAR / "index.html")
