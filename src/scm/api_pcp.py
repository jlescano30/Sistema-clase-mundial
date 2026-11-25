"""API del PCP en base de datos (/api/pcp/*): registro diario por área, asistencia, máquinas, backlog, programa y metas.

La BD la define SCM_PCP_DB_URL (ver scm/pcp_db.py). Lecturas abiertas; escrituras con la misma dependencia de usuario
que el resto de la app (Entra ID o SCM_API_KEY). La página de registro es dashboard/pcp.html (ruta /pcp).
"""
from __future__ import annotations

import datetime as dt

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field, model_validator
from sqlalchemy.exc import IntegrityError

from scm import pcp_db
from scm.seguridad import usuario

router = APIRouter(prefix="/api/pcp", tags=["pcp"])


def _codigos() -> dict[str, set[str]]:
    c = pcp_db.catalogos()
    return {k: {x["codigo"] for x in c[k]} for k in ("areas", "turnos", "canales", "etapas", "familias", "plantas", "causas",
                                                     "maquinas", "estados_backlog")}


def _validar(**pares) -> None:
    """422 si algún código no existe en su catálogo (antes de que lo rechace la FK)."""
    cods = _codigos()
    for cat, valor in pares.items():
        if valor is not None and valor not in cods[cat]:
            raise HTTPException(422, f"{cat}: '{valor}' no existe; use uno de {sorted(cods[cat])}")


def _guardar(fn, *args, **kw):
    try:
        return fn(*args, **kw)
    except ValueError as ex:
        raise HTTPException(422, str(ex)) from ex
    except IntegrityError as ex:
        raise HTTPException(422, f"Dato rechazado por la base de datos: {str(ex.orig)[:200]}") from ex


# ------------------------------------------------ modelos ------------------------------------------------
class RegistroArea(BaseModel):
    fecha: dt.date
    turno_codigo: str = Field(max_length=10)
    area_codigo: str = Field(max_length=20)
    planta_codigo: str | None = Field("P1", max_length=10)
    debimos: int = Field(ge=0, le=5_000_000)
    hicimos: int = Field(ge=0, le=5_000_000)
    personas_asignadas: int | None = Field(None, ge=0, le=1000)
    personas_presentes: int | None = Field(None, ge=0, le=1000)
    horas: float | None = Field(None, ge=0, le=24)
    merma: int = Field(0, ge=0, le=5_000_000)
    causa_codigo: str | None = Field(None, max_length=20)
    observacion: str | None = Field(None, max_length=500)

    @model_validator(mode="after")
    def _brecha_con_causa(self):
        if self.hicimos < self.debimos and not self.causa_codigo:
            raise ValueError("Hay brecha (hicimos < debimos): indique la causa")
        if self.fecha > dt.date.today() + dt.timedelta(days=1):
            raise ValueError("No se puede registrar producción de días futuros")
        return self


class Asistencia(BaseModel):
    fecha: dt.date
    turno_codigo: str = Field(max_length=10)
    area_codigo: str = Field(max_length=20)
    asignados: int | None = Field(None, ge=0, le=1000)
    asistieron: int = Field(0, ge=0, le=1000)
    vacaciones: int = Field(0, ge=0, le=1000)
    permiso: int = Field(0, ge=0, le=1000)
    descanso_medico: int = Field(0, ge=0, le=1000)
    injustificado: int = Field(0, ge=0, le=1000)
    observacion: str | None = Field(None, max_length=300)

    @model_validator(mode="after")
    def _cuadra(self):
        total = self.asistieron + self.vacaciones + self.permiso + self.descanso_medico + self.injustificado
        if self.asignados is not None and total > self.asignados:
            raise ValueError(f"La suma ({total}) supera a los asignados ({self.asignados})")
        return self


class MaquinaEstado(BaseModel):
    fecha: dt.date
    maquina_codigo: str = Field(pattern=r"^PREE-\d{2,3}$")
    operativa: bool
    motivo: str | None = Field(None, max_length=200)
    horas_paro: float | None = Field(None, ge=0, le=24)

    @model_validator(mode="after")
    def _motivo(self):
        if not self.operativa and not self.motivo:
            raise ValueError("Máquina inoperativa: indique el motivo")
        return self


class BacklogDetalle(BaseModel):
    etapa_codigo: str
    canal_codigo: str | None = None          # None = total de la etapa reportado por PCP
    cantidad: int = Field(ge=-10_000_000, le=50_000_000)
    stand_by: int = Field(0, ge=0, le=50_000_000)


class BacklogEstado(BaseModel):
    estado: str
    canal_codigo: str | None = None
    cantidad: int = Field(ge=-10_000_000, le=50_000_000)


class BacklogFoto(BaseModel):
    fecha_corte: dt.date
    detalle: list[BacklogDetalle] = Field(min_length=1, max_length=200)
    estados: list[BacklogEstado] = Field(default_factory=list, max_length=200)
    fuente: str | None = Field(None, max_length=200)
    meta_mes: int | None = Field(None, ge=0)
    falta_engastar: int | None = None
    falta_enrollar: int | None = None
    falta_encajar: int | None = None
    observacion: str | None = Field(None, max_length=500)


class ProgramaFila(BaseModel):
    fecha: dt.date
    etapa_codigo: str
    canal_codigo: str | None = None
    familia_codigo: str | None = None
    cantidad: int | None = Field(None, ge=0, le=10_000_000)
    horas_programadas: float | None = Field(None, ge=0)
    horas_instaladas: float | None = Field(None, ge=0)
    maquinas: int | None = Field(None, ge=0, le=500)

    @model_validator(mode="after")
    def _dim(self):
        if self.canal_codigo and self.familia_codigo:
            raise ValueError("Una fila del programa es por canal o por familia, no ambos")
        return self


class MetaDia(BaseModel):
    fecha: dt.date
    area_codigo: str
    cantidad: int = Field(ge=0, le=10_000_000)


class MetaMes(BaseModel):
    mes: dt.date
    segmento: str = Field(pattern="^(MEXICO|REGULAR|TOTAL)$")
    cantidad: int = Field(ge=0, le=100_000_000)


class PlanCapacidad(BaseModel):
    fecha: dt.date
    planta_codigo: str = "P1"
    turno_codigo: str
    maquinas_planificadas: int = Field(ge=0, le=500)
    operarios_planificados: int = Field(ge=0, le=2000)
    eficiencia_objetivo: float | None = Field(None, ge=0, le=1.5)
    observacion: str | None = Field(None, max_length=300)


# ------------------------------------------------ lecturas ------------------------------------------------
@router.get("/catalogos")
def catalogos():
    return pcp_db.catalogos()


@router.get("/debimos-sugerido")
def debimos_sugerido(fecha: dt.date, turno: str, area: str):
    _validar(turnos=turno, areas=area)
    return pcp_db.debimos_sugerido(fecha, turno, area)


@router.get("/registro")
def listar_registros(fecha: dt.date | None = None, area: str | None = None, desde: dt.date | None = None,
                     hasta: dt.date | None = None):
    return pcp_db.listar_registros(fecha, area, desde, hasta)


@router.get("/asistencia")
def listar_asistencia(fecha: dt.date | None = None):
    return pcp_db.listar_asistencia(fecha)


@router.get("/backlog")
def backlog():
    return pcp_db.backlog_ultimo()


@router.get("/programa")
def programa(fecha: dt.date | None = None, desde: dt.date | None = None, hasta: dt.date | None = None,
             etapa: str | None = None):
    if fecha:
        desde = hasta = fecha
    return pcp_db.programa(desde, hasta, etapa)


@router.get("/maquinas")
def maquinas(fecha: dt.date | None = None):
    return pcp_db.maquinas_dia(fecha)


@router.get("/debimos-hicimos")
def debimos_hicimos(area: str | None = None, desde: dt.date | None = Query(None), hasta: dt.date | None = Query(None)):
    if desde is None and hasta is None:
        hasta = dt.date.today()
        desde = hasta - dt.timedelta(days=13)
    return pcp_db.debimos_hicimos(area, desde, hasta)


@router.get("/avance-meta")
def avance_meta(mes: dt.date | None = None):
    return pcp_db.avance_meta(mes)


@router.get("/plan-capacidad")
def plan_capacidad(desde: dt.date | None = None, hasta: dt.date | None = None):
    return pcp_db.plan_capacidad(desde, hasta)


@router.get("/resumen")
def resumen():
    eng = pcp_db.motor()
    return {"bd": eng.url.render_as_string(hide_password=True).split("@")[-1], "conteos": pcp_db.conteos(eng)}


# ------------------------------------------------ escrituras ------------------------------------------------
@router.post("/registro", status_code=201)
def crear_registro(r: RegistroArea, user: str = Depends(usuario)):
    _validar(turnos=r.turno_codigo, areas=r.area_codigo, plantas=r.planta_codigo, causas=r.causa_codigo)
    return {"id": _guardar(pcp_db.registrar_area_dia, {**r.model_dump(), "fuente": "APP"}, user), "usuario": user}


@router.post("/asistencia", status_code=201)
def crear_asistencia(a: Asistencia, user: str = Depends(usuario)):
    _validar(turnos=a.turno_codigo, areas=a.area_codigo)
    return {"id": _guardar(pcp_db.registrar_asistencia, a.model_dump(), user), "usuario": user}


@router.post("/maquinas/estado", status_code=201)
def crear_estado_maquina(m: MaquinaEstado, user: str = Depends(usuario)):
    _validar(maquinas=m.maquina_codigo)
    _guardar(pcp_db.registrar_maquina_estado, m.model_dump(), user)
    return {"ok": True, "usuario": user}


@router.post("/backlog", status_code=201)
def crear_backlog(b: BacklogFoto, user: str = Depends(usuario)):
    for d in b.detalle:
        _validar(etapas=d.etapa_codigo, canales=d.canal_codigo)
    for e in b.estados:
        _validar(estados_backlog=e.estado, canales=e.canal_codigo)
    cab = b.model_dump(exclude={"fecha_corte", "detalle", "estados"})
    foto = _guardar(pcp_db.registrar_backlog_foto, b.fecha_corte, [d.model_dump() for d in b.detalle],
                    [e.model_dump() for e in b.estados], user, **cab)
    return {"foto_id": foto, "usuario": user}


@router.post("/programa", status_code=201)
def crear_programa(filas: list[ProgramaFila], user: str = Depends(usuario)):
    if not filas or len(filas) > 2000:
        raise HTTPException(422, "Envíe entre 1 y 2000 filas")
    for f in filas:
        _validar(etapas=f.etapa_codigo, canales=f.canal_codigo, familias=f.familia_codigo)
    return {"filas": _guardar(pcp_db.registrar_programa, [f.model_dump() for f in filas], user), "usuario": user}


class AnularPrograma(BaseModel):
    fecha: dt.date
    etapa_codigo: str | None = None
    canal_codigo: str | None = None
    familia_codigo: str | None = None
    motivo: str | None = Field(None, max_length=200)


@router.post("/programa/anular")
def anular_programa(a: AnularPrograma, user: str = Depends(usuario)):
    """Anula (borrado LÓGICO, nunca físico) el programa de una fecha, de una etapa o de una celda. Queda quién y cuándo."""
    _validar(etapas=a.etapa_codigo, canales=a.canal_codigo, familias=a.familia_codigo)
    n = _guardar(pcp_db.anular_programa, a.fecha, a.etapa_codigo, a.canal_codigo, a.familia_codigo, user)
    return {"anuladas": n, "usuario": user}


@router.post("/meta-dia", status_code=201)
def crear_meta_dia(m: MetaDia, user: str = Depends(usuario)):
    _validar(areas=m.area_codigo)
    _guardar(pcp_db.registrar_meta_dia, m.fecha, m.area_codigo, m.cantidad, user)
    return {"ok": True}


@router.post("/meta-mes", status_code=201)
def crear_meta_mes(m: MetaMes, user: str = Depends(usuario)):
    _guardar(pcp_db.registrar_meta_mes, m.mes, m.segmento, m.cantidad, user)
    return {"ok": True}


@router.post("/plan-capacidad", status_code=201)
def crear_plan_capacidad(p: PlanCapacidad, user: str = Depends(usuario)):
    _validar(plantas=p.planta_codigo, turnos=p.turno_codigo)
    _guardar(pcp_db.registrar_plan_capacidad, p.model_dump(), user)
    return {"ok": True}
