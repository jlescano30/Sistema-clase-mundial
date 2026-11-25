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
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, RedirectResponse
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
app.add_middleware(GZipMiddleware, minimum_size=2000)  # /api/tablero pasa de ~1,7 MB a ~150 KB por la red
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


# Una sola Torre: las páginas anteriores redirigen a la Torre de control (su código sigue en el repo hasta aprobar
# su retiro: torre.html, directorio_vivo.html, index.html). Las versiones viejas quedan en /legado/* por si se necesitan.
@app.get("/torre")
def pagina_torre():
    return RedirectResponse("/", status_code=307)


@app.get("/directorio")
def pagina_directorio_vivo():
    """El Directorio ahora es la «Vista Directorio» dentro de la Torre."""
    return RedirectResponse("/#/directorio", status_code=307)


@app.get("/directorio/plan")
def pagina_directorio():
    return RedirectResponse("/#/directorio", status_code=307)


@app.get("/legado/{pagina}", include_in_schema=False)
def pagina_legado(pagina: str):
    """Páginas anteriores, solo para consulta mientras se aprueba su retiro."""
    f = {"torre": WEB / "torre.html", "directorio": WEB / "directorio_vivo.html", "menu": WEB / "index.html",
         "detalle": WEB / "tablero.html", "plan": ROOT / "data" / "gold" / "directorio.html"}.get(pagina)
    if not f or not f.exists():
        raise HTTPException(404, "Página no disponible")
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
    """La Torre de control (pantalla principal). La vista detallada anterior quedó en /detalle."""
    return FileResponse(WEB / "control.html")


@app.get("/detalle")
def pagina_detalle():
    """La vista detallada anterior: su contenido ya está en las cajas de la Torre (queda en /legado/detalle)."""
    return RedirectResponse("/", status_code=307)


_TABLERO: dict = {}  # último cálculo del tablero (lo reutilizan el asistente y las alertas sin volver a consultar)
# El cálculo se guarda también en disco (data/ es un volumen compartido): lo ven los 2 workers de uvicorn y el job, y
# sobrevive a un reinicio del contenedor. Las páginas abren al instante con el último cálculo y, si tiene más de
# FRESCO_MIN minutos, se recalcula en segundo plano (un solo cálculo a la vez gracias al candado en disco).
CACHE_TABLERO = ROOT / "data" / "gold" / "tablero_vivo.json"
CANDADO_TABLERO = ROOT / "data" / ".tablero.lock"
FRESCO_MIN = int(os.environ.get("SCM_TABLERO_FRESCO_MIN", "5"))
MAX_VIEJO_H = 6  # si producción no responde, se muestra el último dato bueno hasta este límite (con aviso)


def _tablero_disco() -> None:
    """Carga en memoria el cálculo guardado en disco si es más nuevo que el que tiene este worker."""
    import json
    try:
        m = CACHE_TABLERO.stat().st_mtime
        if m > _TABLERO.get("t", 0):
            _TABLERO.update(datos=json.loads(CACHE_TABLERO.read_text(encoding="utf-8")), t=m)
    except (OSError, ValueError):
        pass


def _candado() -> bool:
    import time
    CANDADO_TABLERO.parent.mkdir(parents=True, exist_ok=True)
    try:
        if CANDADO_TABLERO.exists() and time.time() - CANDADO_TABLERO.stat().st_mtime > 15 * 60:
            CANDADO_TABLERO.unlink()  # de un cálculo que murió
        os.close(os.open(CANDADO_TABLERO, os.O_CREAT | os.O_EXCL | os.O_WRONLY))
        return True
    except OSError:
        return False


def calcular_tablero() -> dict:
    """Recalcula el tablero (lectura en vivo), lo deja en memoria y en disco. Lo usan la API y el job."""
    from scm import tablero
    return guardar_tablero(tablero.datos(gold.tablas(), gold.generado()))


def guardar_tablero(datos: dict) -> dict:
    """Deja un cálculo del tablero en memoria y en disco (también lo llama el job al final de cada corrida)."""
    import json
    import time
    from fastapi.encoders import jsonable_encoder
    from scm.tablero import sin_nan
    d = sin_nan(jsonable_encoder(sin_nan(datos)))  # la respuesta JSON de FastAPI rechaza NaN (error 500)
    _tablero_disco()
    previo = _TABLERO.get("datos") or {}
    if (d.get("vivo") or {}).get("ok"):
        d["vivo"]["t_bueno"] = time.time()
    elif (previo.get("vivo") or {}).get("ok") and time.time() - (previo["vivo"].get("t_bueno") or 0) < MAX_VIEJO_H * 3600:
        # la lectura en vivo falló: no se reemplaza un dato bueno por «sin conexión»; se avisa y se reintenta en FRESCO_MIN
        err = (d.get("vivo") or {}).get("error") or "error desconocido"
        d = {**previo, "vivo": {**previo["vivo"], "aviso": f"La lectura de las {dt.datetime.now():%H:%M} falló ({err[:120]}); "
                                                            f"se muestran los datos de las {previo['vivo'].get('hora', '')}"}}
    _TABLERO.update(datos=d, t=time.time())
    try:
        CACHE_TABLERO.parent.mkdir(parents=True, exist_ok=True)
        tmp = CACHE_TABLERO.with_suffix(f".{os.getpid()}.tmp")
        tmp.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, CACHE_TABLERO)
    except OSError:
        pass
    return d


def _recalcular_en_fondo() -> None:
    import threading
    if not _candado():
        return  # otro worker / el job ya está calculando

    def run():
        try:
            calcular_tablero()
        except Exception:
            pass
        finally:
            CANDADO_TABLERO.unlink(missing_ok=True)
    threading.Thread(target=run, daemon=True).start()


REFRESCO_MIN = int(os.environ.get("SCM_TABLERO_REFRESCO_MIN", "10"))


@app.on_event("startup")
def _refresco_periodico() -> None:
    """Recalcula el tablero cada REFRESCO_MIN minutos aunque nadie tenga la página abierta (0 = apagado).

    Corre en cada worker, pero el candado en disco deja calcular a uno solo; si la caché ya es más nueva que el
    intervalo (la recalculó el job, otro worker o el botón Actualizar), no hace nada."""
    import threading
    import time
    if REFRESCO_MIN <= 0 or os.environ.get("PYTEST_CURRENT_TEST"):
        return

    def bucle():
        time.sleep(30)  # deja arrancar la app
        while True:
            try:
                _tablero_disco()
                if time.time() - _TABLERO.get("t", 0) >= (REFRESCO_MIN - 0.5) * 60 and _candado():
                    try:
                        calcular_tablero()
                    finally:
                        CANDADO_TABLERO.unlink(missing_ok=True)
            except Exception as ex:  # nunca tumba la API
                print(f"[refresco] {ex}")
            time.sleep(60)
    threading.Thread(target=bucle, daemon=True, name="refresco-tablero").start()


def tablero_actual(max_min: int = 15) -> dict | None:
    """Último cálculo del tablero, al instante. Si tiene más de FRESCO_MIN minutos se recalcula en segundo plano;
    solo si no hay ninguno (primera vez) se espera el cálculo. `max_min` se conserva por compatibilidad."""
    import time
    _tablero_disco()
    if _TABLERO.get("datos"):
        if time.time() - _TABLERO.get("t", 0) > min(max_min, FRESCO_MIN) * 60:
            _recalcular_en_fondo()
        return _TABLERO["datos"]
    try:
        return api_tablero(nuevo=True)
    except Exception:  # sin producción en vivo: el asistente sigue con el Gold
        return _TABLERO.get("datos")


@app.get("/api/alerta")
def api_alerta():
    """Alerta diaria para la Gerencia (nivel, texto corto para WhatsApp/Teams), con los números del tablero."""
    from scm import alertas
    return alertas.alerta(tablero_actual())


# Lo que la portada y la Vista Directorio NO usan (tablas por OF, por línea y por hora): va solo en /api/tablero.
_PESADO = ("areas", "ciclo", "seguimiento", "backlog_pedidos", "engaste_hora")
_PESADO_DIR = ("simulador", "dias")
_PESADO_CE = ("ofs", "sin_lote", "pedidos", "faltantes")


def resumen(d: dict) -> dict:
    """El tablero sin las tablas de detalle (< 200 KB): portada, Vista Directorio y semáforos. Mismos números."""
    r = {k: v for k, v in d.items() if k not in _PESADO}
    dr = dict(r.get("directorio") or {})
    for k in _PESADO_DIR:
        dr.pop(k, None)
    ce = dict(dr.get("ciclo_e2e") or {})
    for k in _PESADO_CE:
        ce.pop(k, None)
    if isinstance(ce.get("mexico"), dict):
        ce["mexico"] = {k: v for k, v in ce["mexico"].items() if k != "lista"}
    dr["ciclo_e2e"] = ce
    r["directorio"] = dr
    r["resumen"] = True
    return r


@app.get("/api/resumen")
def api_resumen():
    """Portada de la Torre: el último cálculo sin el detalle por OF (abre al instante; el detalle llega con /api/tablero)."""
    return resumen(tablero_actual())


@app.get("/api/tablero")
def api_tablero(nuevo: bool = False):
    """Meta 05/01: vamos / falta, alerta, flujo, debimos vs hicimos por área, backlog, personas, parte y simulación.

    Sin `nuevo`: el último cálculo al instante (y se refresca en segundo plano si está viejo).
    nuevo=1 (botón «Actualizar»): recalcula ahora con producción en vivo (~30 s) y espera el resultado."""
    import time
    if not nuevo:
        return tablero_actual()
    pedido, espera = time.time(), time.time() + 180
    tengo = _candado()
    while not tengo and time.time() < espera:  # ya hay un cálculo en curso: se espera ese mismo en vez de lanzar otro
        time.sleep(1)
        _tablero_disco()
        if _TABLERO.get("t", 0) >= pedido - 60:  # terminó un cálculo que empezó hace poco: sirve
            return _TABLERO["datos"]
        tengo = _candado()
    try:
        return calcular_tablero()
    finally:
        if tengo:
            CANDADO_TABLERO.unlink(missing_ok=True)


@app.get("/api/directorio")
def api_directorio(nuevo: bool = False):
    """Lo que ve el Directorio (subconjunto de /api/tablero; reutiliza el último cálculo de menos de 15 min)."""
    d = api_tablero(nuevo=True) if nuevo else tablero_actual(15)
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
    d = api_tablero(nuevo=True) if nuevo else tablero_actual(15)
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
    """Pantalla principal: Torre de control (meta, flujo E2E y detalle por área con un clic)."""
    return FileResponse(WEB / "control.html")


@app.get("/control")
def pagina_control():
    return FileResponse(WEB / "control.html")


@app.get("/menu")
def pagina_menu():
    """Menú anterior: redirige a la Torre (queda en /legado/menu)."""
    return RedirectResponse("/", status_code=307)


@app.post("/api/pregunta")
def api_pregunta(p: Pregunta):
    """Asistente de la Torre en la web (solo lectura, mismas respuestas que Wilson en Teams/WhatsApp; sin clave)."""
    from scm import wilson
    texto, intencion, modo = wilson.responder(p.pregunta[:500], tablero_actual(), dict(gold.tablas()))
    return {"respuesta": texto, "intencion": intencion, "modo": modo, "enlace": wilson.enlace(p.pregunta[:500])}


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
