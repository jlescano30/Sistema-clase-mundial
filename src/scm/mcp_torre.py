"""Servidor MCP de la Torre de Control: las mismas cifras del tablero dentro del Claude de cada líder y del gerente.

Herramientas (todas de solo lectura; los números salen de la Torre, nunca del modelo):
  estado_meta, parte_diario, debimos_hicimos, personas_hoy, simular, backlog_pcp, recomendaciones, clima_lima,
  preguntar_asistente
Recursos: el «cerebro» (cerebro/README.md y cerebro/skills/*/SKILL.md) como cerebro://readme y cerebro://skills/<nombre>.

De dónde lee:
  1. API de la Torre (SCM_TORRE_URL, por defecto http://localhost:8080; cabecera X-Api-Key = SCM_API_KEY si existe).
  2. Si la API no responde, el Gold local (scm.store.GoldStore -> data/gold/gold_scm.xlsx o SQL según SCM_GOLD_SOURCE).

Nunca devuelve tablas con nombres de personas (dim_persona, fact_real_persona_dia, fact_sim_persona_dia): solo códigos.

Uso:
  python -m scm.mcp_torre                    # stdio (Claude Desktop / Claude Code en la laptop)
  python -m scm.mcp_torre --http             # streamable HTTP en 0.0.0.0:8765/mcp (servidor central)
  python -m scm.mcp_torre --http --port 9000 --host 127.0.0.1
  npx @modelcontextprotocol/inspector python -m scm.mcp_torre   # probar con MCP Inspector

Requiere el extra `mcp` (pip install -e ".[mcp]"). Compatible con mcp 1.x (FastMCP) y 2.x (MCPServer).
"""
from __future__ import annotations

import argparse
import datetime as dt
import inspect
import json
import math
import os
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

import pandas as pd

from scm import clima

ROOT = Path(__file__).resolve().parents[2]
CEREBRO = Path(os.getenv("SCM_CEREBRO_DIR", ROOT / "cerebro"))
FOTO_PCP = ROOT / "config" / "directorio_pcp.json"

# Tablas con nombres de personas: jamás salen hacia el modelo.
TABLAS_PROHIBIDAS = {"dim_persona", "fact_real_persona_dia", "fact_sim_persona_dia"}
CLAVES_PROHIBIDAS = {"nombre", "nombres", "apellidos", "apellido", "nombre_persona", "nombre_completo", "trabajador",
                     "nombre_engastador", "nombre_probador", "nombre_digitador", "dni"}

# --- meta y estándares de engaste (negocio, confirmados por Producción) --------------------------------------------
META_TOTAL = 9_692_912                       # scm.metas (01.Original · Resumen)
META_MEXICO = 5_912_912
META_REG_NOV, META_REG_DIC = 1_818_000, 1_612_000   # nacional + exportación (imprevistos 350,000 aparte)
INICIO = dt.date(2026, 11, 2)
FIN_PT = dt.date(2027, 1, 4)
FIN_ENGASTE_DEF = dt.date(2026, 12, 27)      # PT 04/01 menos 8 días de ciclo (igual que scm.parte)
FERIADOS = [dt.date(2026, 12, 8), dt.date(2026, 12, 9), dt.date(2026, 12, 25), dt.date(2027, 1, 1)]
ESTANDAR = {"p1": 2500, "p2": 3500, "noche": 2000}           # engastes por máquina por turno de 8 h
MAQUINAS_DEF = {"p1": 23, "p2": 17, "noche": 12}             # Napo 450 (dado redondo), Napo 476, turno noche
MAQUINAS_OPERATIVAS = 39
CAPACIDAD_ESTANDAR = sum(MAQUINAS_DEF[k] * ESTANDAR[k] for k in ESTANDAR)   # 141,000 por día
ELASTICIDAD_BONO, TOPE_BONO = 0.25, 0.08     # SUPUESTO: bono 10 % -> +2.5 % productividad, tope +8 % (CONFIRMAR con RRHH)

AREAS = {  # área que pregunta el líder -> etapa de fact_ciclo_dia
    "engaste": "ENGASTE", "probado": "ENGASTE", "acondicionado": "ACONDICIONADO", "enrollado": "ACONDICIONADO",
    "ensobrado": "ACONDICIONADO", "sellado": "ESTERILIZADO", "esterilizado": "ESTERILIZADO", "etiquetado": "ENCAJADO",
    "troquelado": "ENCAJADO", "encajado": "ENCAJADO", "pt": "ENCAJADO", "producto terminado": "ENCAJADO",
}
NOTA_AREA = {
    "probado": "Probado no tiene registro propio en el Gold: se mide con el engaste digitado en Satélite (cada probador sube lo producido).",
    "enrollado": "Enrollado y ensobrado se miden juntos como ACONDICIONADO (ERP/Hub).",
    "ensobrado": "Enrollado y ensobrado se miden juntos como ACONDICIONADO (ERP/Hub).",
    "sellado": "Sellado no tiene registro diario propio: se usa ESTERILIZADO (lo sellado pasa a esterilizar).",
    "etiquetado": "Etiquetado/troquelado no tiene registro diario propio: se usa ENCAJADO (producto terminado).",
    "troquelado": "Etiquetado/troquelado no tiene registro diario propio: se usa ENCAJADO (producto terminado).",
}


# ======================================================================================================================
# Acceso a datos: API de la Torre -> Gold local
# ======================================================================================================================
class Torre:
    """Lee tablas Gold de la API de la Torre; si no hay API, del Gold local. `getter`/`poster` permiten pruebas sin red."""

    def __init__(self, url: str | None = None, api_key: str | None = None, getter=None, poster=None, store=None, tablas=None):
        self.url = (url or os.getenv("SCM_TORRE_URL", "http://localhost:8080")).rstrip("/")
        self.api_key = api_key if api_key is not None else os.getenv("SCM_API_KEY")
        self._getter, self._poster, self._store = getter, poster, store
        self._tablas_fijas = tablas          # dict de DataFrames (pruebas): no usa ni API ni Gold
        self._api_ok, self._api_ts = None, 0.0
        self.fuente = "sin datos"

    # -- HTTP -----------------------------------------------------------------------------------------------------------
    def _headers(self) -> dict:
        h = {"Accept": "application/json", "Content-Type": "application/json", "User-Agent": "scm-mcp-torre/1.0"}
        if self.api_key:
            h["X-Api-Key"] = self.api_key
        return h

    def _get(self, ruta: str, timeout: float = 15):
        if self._getter:
            return self._getter(self.url + ruta)
        req = urllib.request.Request(self.url + ruta, headers=self._headers())
        with urllib.request.urlopen(req, timeout=timeout) as r:  # noqa: S310 (URL de configuración)
            return json.loads(r.read().decode("utf-8"))

    def _post(self, ruta: str, cuerpo: dict, timeout: float = 120):
        if self._poster:
            return self._poster(self.url + ruta, cuerpo)
        req = urllib.request.Request(self.url + ruta, data=json.dumps(cuerpo).encode("utf-8"), headers=self._headers(), method="POST")
        with urllib.request.urlopen(req, timeout=timeout) as r:  # noqa: S310
            return json.loads(r.read().decode("utf-8"))

    def api_disponible(self) -> bool:
        if self._tablas_fijas is not None:
            return False
        if self._api_ok is not None and time.time() - self._api_ts < 60:
            return self._api_ok
        try:
            self._api_ok = bool(self._get("/api/health", timeout=3).get("ok", True))
        except Exception:
            self._api_ok = False
        self._api_ts = time.time()
        return self._api_ok

    # -- tablas ---------------------------------------------------------------------------------------------------------
    def tabla(self, nombre: str) -> pd.DataFrame:
        if nombre in TABLAS_PROHIBIDAS:
            raise PermissionError(f"La tabla {nombre} tiene nombres de personas y no se expone al asistente.")
        if self._tablas_fijas is not None:
            self.fuente = "tablas de prueba"
            return self._tablas_fijas.get(nombre, pd.DataFrame())
        if self.api_disponible():
            try:
                df = pd.DataFrame(self._get(f"/api/gold/{nombre}"))
                self.fuente = f"API Torre {self.url}"
                return df
            except urllib.error.HTTPError as ex:
                if ex.code == 404:
                    return pd.DataFrame()
            except Exception:
                self._api_ok = False
        return self._local().get(nombre, pd.DataFrame())

    def _local(self) -> dict:
        try:
            if self._store is None:
                from scm.store import GoldStore
                self._store = GoldStore()
            t = self._store.tablas()
            self.fuente = "Gold local (gold_scm)"
            return t
        except Exception:
            self.fuente = "sin datos (no hay API ni Gold local)"
            return {}

    def gold(self) -> "_GoldPerezoso":
        return _GoldPerezoso(self)


class _GoldPerezoso(dict):
    """Diccionario que pide cada tabla a la Torre solo cuando se usa (para reutilizar scm.agente.ejecutar)."""

    def __init__(self, torre: Torre):
        super().__init__()
        self._t = torre

    def get(self, k, d=None):
        if k.startswith("_"):
            return d
        if k not in self:
            self[k] = self._t.tabla(k)
        return dict.__getitem__(self, k)


TORRE = Torre()


# ======================================================================================================================
# Utilidades
# ======================================================================================================================
def _limpio(obj):
    """JSON-serializable y sin claves con nombres de personas."""
    if isinstance(obj, dict):
        return {k: _limpio(v) for k, v in obj.items() if str(k).lower() not in CLAVES_PROHIBIDAS}
    if isinstance(obj, (list, tuple)):
        return [_limpio(v) for v in obj]
    if isinstance(obj, float) and math.isnan(obj):
        return None
    if isinstance(obj, (pd.Timestamp, dt.datetime)):
        return obj.isoformat()[:19]
    if isinstance(obj, dt.date):
        return obj.isoformat()
    if hasattr(obj, "item"):
        return obj.item()
    return obj


def _registros(df: pd.DataFrame) -> list[dict]:
    from scm.store import registros
    return registros(df) if len(df) else []


def _num(v) -> float | None:
    try:
        f = float(v)
        return None if math.isnan(f) else f
    except (TypeError, ValueError):
        return None


def _fecha(v, defecto: dt.date | None = None) -> dt.date | None:
    if v in (None, ""):
        return defecto
    try:
        return pd.to_datetime(v).date()
    except (ValueError, TypeError):
        return defecto


def _parte(t: Torre) -> dict:
    p = t.tabla("dim_parte_hoy")
    return {k: v for k, v in _registros(p)[0].items()} if len(p) else {}


def _hoy(t: Torre) -> dt.date:
    for nombre in ("dim_parte_hoy", "dim_estado_general"):
        df = t.tabla(nombre)
        if len(df) and "fecha" in df:
            f = _fecha(df.fecha.iloc[0])
            if f:
                return f
    return dt.date.today()


def _salida(t: Torre, d: dict) -> dict:
    return _limpio({**d, "fuente_datos": t.fuente})


# ======================================================================================================================
# Herramientas (funciones puras: el servidor MCP solo las envuelve)
# ======================================================================================================================
def estado_meta(t: Torre = TORRE) -> dict:
    """Meta unificada 9,064,608: cuánto vamos y cuánto falta (total, México, regulares), requerido por día y semáforo."""
    p = _parte(t)
    if not p:
        return _salida(t, {"error": "No hay parte diario en el Gold (dim_parte_hoy). Correr ⟳ Actualizar en la Torre."})
    meta_total = _num(p.get("meta_total")) or META_TOTAL
    meta_mx = _num(p.get("meta_mexico")) or META_MEXICO
    eng = _num(p.get("engaste_acumulado")) or 0.0
    mx = _num(p.get("mexico_acumulado")) or 0.0
    falta_eng = _num(p.get("falta_engastar"))
    falta_mx = max(0.0, meta_mx - mx)
    reg_meta = meta_total - meta_mx
    e = t.tabla("dim_estado_general")
    est = _registros(e)[0] if len(e) else {}
    return _salida(t, {
        "fecha_datos": p.get("fecha"), "ultimo_dia_cerrado": p.get("fecha_ayer"),
        "meta_total": meta_total, "fecha_entrega": "2027-01-05", "pt_listo": FIN_PT.isoformat(),
        "engaste": {"vamos": eng, "falta": falta_eng, "avance_pct": round(eng / meta_total * 100, 1) if meta_total else None},
        "mexico": {"meta": meta_mx, "vamos_engaste": mx, "falta_engaste": falta_mx},
        "regulares": {"meta": reg_meta, "meta_nov": META_REG_NOV, "meta_dic": META_REG_DIC, "vamos_engaste": max(0.0, eng - mx),
                      "falta_engaste": None if falta_eng is None else max(0.0, falta_eng - falta_mx),
                      "falta_regulares_nov": p.get("falta_regulares_nov"), "fuente_regulares": p.get("fuente_regulares")},
        "producto_terminado": {"vamos": p.get("pt_acumulado"), "falta": None if p.get("pt_acumulado") is None
                               else max(0.0, meta_total - float(p["pt_acumulado"]))},
        "requerido_por_dia_habil": {"engaste": p.get("requerido_engaste_dia"), "mexico": p.get("requerido_mexico_dia"),
                                    "pt": p.get("requerido_pt_dia")},
        "dias_habiles_engaste": p.get("dias_habiles_engaste"), "fin_engaste": p.get("fin_engaste"),
        "ritmo_engaste_5d": p.get("ritmo_engaste_5d"),
        "ayer": {"engaste": p.get("engaste_ayer"), "meta": p.get("meta_ayer"), "falta": p.get("falta_ayer")},
        "semaforo": est.get("semaforo"), "titular": p.get("titulo") or est.get("titular"),
        "cuello_botella": est.get("cuello_botella"),
        "nota": "El día de Satélite va de 07:00 a 06:59: el día de hoy está EN CURSO y no cuenta en el acumulado.",
    })


def parte_diario(desde: str | None = None, hasta: str | None = None, t: Torre = TORRE) -> dict:
    """Parte del día (mismo que el panel de la Torre); con desde/hasta, el detalle día por día."""
    from scm import agente
    args = {k: v for k, v in {"desde": desde, "hasta": hasta}.items() if v}
    return _salida(t, agente.ejecutar("parte_diario", args, t.gold()))


def debimos_hicimos(area: str = "engaste", desde: str | None = None, hasta: str | None = None, t: Torre = TORRE) -> dict:
    """Por área: lo que debimos hacer (meta) vs lo que hicimos (real) por día y en total, con plan PCP y presentes."""
    clave = (area or "engaste").strip().lower()
    etapa = AREAS.get(clave) or next((v for k, v in AREAS.items() if k in clave), None)
    if etapa is None:
        return _salida(t, {"error": f"Área desconocida: {area}. Usa una de: {', '.join(sorted(AREAS))}."})
    c = t.tabla("fact_ciclo_dia")
    if c.empty:
        return _salida(t, {"error": "Sin fact_ciclo_dia en el Gold."})
    hoy = _hoy(t)
    hasta_d = _fecha(hasta, hoy - dt.timedelta(days=1))
    desde_d = _fecha(desde, max(INICIO, hasta_d - dt.timedelta(days=6)))
    desde_d = max(desde_d, hasta_d - dt.timedelta(days=62))
    c = c.assign(fecha=pd.to_datetime(c.fecha).dt.date)
    x = c[(c.etapa == etapa) & (c.fecha >= desde_d) & (c.fecha <= hasta_d)].sort_values("fecha")
    for col in ("meta", "plan_pcp", "real", "presentes"):
        x[col] = pd.to_numeric(x.get(col), errors="coerce")
    x["falta"] = (x.meta - x.real.fillna(0)).where(x.meta > 0)
    x["cumplimiento_pct"] = (x.real / x.meta * 100).round(0).where(x.meta > 0)
    x["estado"] = ["EN CURSO" if f >= hoy else "CERRADO" for f in x.fecha]
    cerr = x[x.estado == "CERRADO"]
    debimos, hicimos = float(cerr.meta.fillna(0).sum()), float(cerr.real.fillna(0).sum())
    cols = [k for k in ("fecha", "dia_semana", "meta", "plan_pcp", "real", "falta", "cumplimiento_pct", "presentes", "fuente_real", "estado")
            if k in x]
    return _salida(t, {
        "area": area, "etapa_gold": etapa, "nota_area": NOTA_AREA.get(clave), "desde": desde_d, "hasta": hasta_d,
        "debimos": debimos, "hicimos": hicimos, "falta": debimos - hicimos,
        "cumplimiento_pct": round(hicimos / debimos * 100, 1) if debimos else None,
        "plan_pcp": float(cerr.plan_pcp.fillna(0).sum()), "dias_sin_dato": int(cerr.real.isna().sum()),
        "dias": _registros(x[cols]),
    })


def personas_hoy(t: Torre = TORRE) -> dict:
    """Personas por proceso hoy: asignadas, presentes, % asistencia, und/persona, requeridas para la meta y faltantes."""
    from scm import agente
    out = {"por_proceso": agente.ejecutar("personas_por_proceso", {}, t.gold())}
    hc = t.tabla("fact_headcount_proceso_turno")
    if len(hc) and {"fecha", "proceso_scm", "turno"} <= set(hc.columns):
        hc = hc.assign(fecha=pd.to_datetime(hc.fecha).dt.date)
        u = hc[hc.fecha == hc.fecha.max()]
        num = [c for c in ("asignados", "presentes", "injustificados", "vacaciones") if c in u]
        out["por_turno"] = _registros(u.groupby(["proceso_scm", "turno"], as_index=False)[num].sum()) if num else []
        out["fecha_asistencia"] = hc.fecha.max()
    out["nota"] = "Antes de las marcaciones del turno la asistencia de hoy es preliminar."
    return _salida(t, out)


def _dias_trabajo(desde: dt.date, hasta: dt.date, calendario: str, feriados_trabajados) -> dict:
    n = {"L-V": 5, "L-S": 6, "L-D": 7}.get((calendario or "L-V").upper(), 5)
    if feriados_trabajados is True or (isinstance(feriados_trabajados, str) and feriados_trabajados.lower() in ("todos", "si", "sí", "true")):
        trab = set(FERIADOS)
    else:
        trab = {f for f in (_fecha(x) for x in (feriados_trabajados or [])) if f}
    d = {"habiles": 0, "sabados": 0, "domingos": 0, "feriados_trabajados": 0, "feriados_no_trabajados": 0}
    for dia in pd.date_range(desde, hasta):
        dia = dia.date()
        if dia in FERIADOS:
            d["feriados_trabajados" if dia in trab else "feriados_no_trabajados"] += 1
        elif dia.weekday() < 5:
            d["habiles"] += 1
        elif dia.weekday() == 5 and n >= 6:
            d["sabados"] += 1
        elif dia.weekday() == 6 and n >= 7:
            d["domingos"] += 1
    d["total"] = d["habiles"] + d["sabados"] + d["domingos"] + d["feriados_trabajados"]
    return d


def simular_engaste(calendario: str = "L-V", turnos: int = 2, maquinas_p1: int = 23, maquinas_p2: int = 17, maquinas_noche: int = 12,
                    asistencia_pct: float | None = None, feriados_trabajados=None, bono_pct: float = 0.0, eficiencia: float | None = None,
                    hoy: dt.date | None = None, falta: float | None = None, fin: dt.date | None = None,
                    eficiencia_observada: float | None = None) -> dict:
    """Simulación simple de engaste con los estándares de Producción (sin scm.simulacion).

    Producción/día = Σ máquinas × estándar por turno × asistencia × eficiencia × (1 + efecto bono).
    TODO: reemplazar por scm.simulacion cuando exista (este cálculo es el respaldo y no modela procesos aguas abajo).
    """
    turnos = min(3, max(1, int(turnos or 2)))
    asis = 1.0 if asistencia_pct is None else float(asistencia_pct)
    asis = asis / 100 if asis > 1.5 else asis
    if eficiencia is not None:
        efi, fuente_efi = float(eficiencia), "indicada"
        efi = efi / 100 if efi > 1.5 else efi
    elif eficiencia_observada:
        efi, fuente_efi = eficiencia_observada, "observada: ritmo de engaste de los últimos 5 días ÷ capacidad estándar 141,000"
    else:
        efi, fuente_efi = 1.0, "estándar (100 %): no hay ritmo observado"
    bono = float(bono_pct or 0)
    bono = bono / 100 if bono > 1.5 else bono
    efecto_bono = min(TOPE_BONO, ELASTICIDAD_BONO * bono)
    p1, p2, noc = int(maquinas_p1), int(maquinas_p2), int(maquinas_noche)
    cap_turnos = {"07-15 (día)": p1 * ESTANDAR["p1"] + p2 * ESTANDAR["p2"]}
    if turnos == 2:
        cap_turnos["noche"] = noc * ESTANDAR["noche"]
    elif turnos == 3:
        cap_turnos["15-23"] = noc * ESTANDAR["noche"]
        cap_turnos["23-07"] = noc * ESTANDAR["noche"]
    estandar_dia = float(sum(cap_turnos.values()))
    factor = asis * efi * (1 + efecto_bono)
    dia = estandar_dia * factor
    hoy = hoy or dt.date.today()
    fin = fin or FIN_ENGASTE_DEF
    dias = _dias_trabajo(hoy, fin, calendario, feriados_trabajados)
    producible = dia * dias["total"]
    falta = float(falta if falta is not None else META_TOTAL)
    req = falta / dias["total"] if dias["total"] else None
    maq_extra = max(0, math.ceil((req - dia) / (ESTANDAR["p1"] * factor))) if req and factor and req > dia else 0
    alertas = []
    if p1 > MAQUINAS_DEF["p1"] or p2 > MAQUINAS_DEF["p2"]:
        alertas.append(f"Más máquinas de las instaladas (planta 1: {MAQUINAS_DEF['p1']}, planta 2: {MAQUINAS_DEF['p2']}): requiere reparar o comprar.")
    if noc > MAQUINAS_OPERATIVAS:
        alertas.append(f"Más máquinas en noche que las {MAQUINAS_OPERATIVAS} operativas.")
    if turnos >= 2 and noc > 0:
        alertas.append(f"Cada turno extra necesita {noc} engastadores y probadores adicionales presentes (≈ {math.ceil(noc / 3)} probadores).")
    return {
        "motor": "simulación simple de engaste (scm.mcp_torre)", "calendario": calendario, "turnos": turnos,
        "maquinas": {"planta1": p1, "planta2": p2, "noche_o_turnos_extra": noc if turnos > 1 else 0},
        "capacidad_estandar_por_turno": cap_turnos, "capacidad_estandar_dia": round(estandar_dia),
        "asistencia": asis, "eficiencia": round(efi, 3), "fuente_eficiencia": fuente_efi,
        "bono_pct": bono, "efecto_bono_productividad": round(efecto_bono, 3),
        "produccion_dia": round(dia), "desde": hoy, "hasta_fin_engaste": fin, "dias_trabajo": dias,
        "producible": round(producible), "falta_engastar": round(falta), "cumple": producible >= falta,
        "cobertura_pct": round(producible / falta * 100, 1) if falta else None, "brecha": round(max(0.0, falta - producible)),
        "requerido_por_dia_trabajado": round(req) if req else None,
        "maquinas_dia_extra_para_cumplir": maq_extra, "alertas": alertas,
        "supuestos": [
            "Estándar por máquina y turno de 8 h: planta 1 2,500; planta 2 3,500; noche 2,000.",
            "Con 3 turnos, los turnos 15-23 y 23-07 trabajan con 'maquinas_noche' máquinas al estándar de noche (SUPUESTO).",
            "Sábados, domingos y feriados trabajados rinden igual que un día hábil con la misma asistencia (SUPUESTO: en la "
            "práctica la asistencia de fin de semana es menor; bajar asistencia_pct para esos escenarios).",
            f"Bono: cada 10 % de bono sube {ELASTICIDAD_BONO * 10:.1f} % la productividad, tope {TOPE_BONO * 100:.0f} % (SUPUESTO / CONFIRMAR con RRHH).",
            "Solo engaste: no valida si probado, acondicionado, esterilizado y encajado alcanzan (ver personas_hoy).",
        ],
    }


def simular(calendario: str = "L-V", turnos: int = 2, maquinas_p1: int = 23, maquinas_p2: int = 17, maquinas_noche: int = 12,
            asistencia_pct: float | None = None, feriados_trabajados=None, bono_pct: float = 0.0, eficiencia: float | None = None,
            t: Torre = TORRE) -> dict:
    """Escenario «¿qué pasa si…?»: usa scm.simulacion si existe; si no, la simulación simple de engaste."""
    args = {"calendario": calendario, "turnos": turnos, "maquinas_p1": maquinas_p1, "maquinas_p2": maquinas_p2,
            "maquinas_noche": maquinas_noche, "asistencia_pct": asistencia_pct, "feriados_trabajados": feriados_trabajados,
            "bono_pct": bono_pct, "eficiencia": eficiencia}
    nota = None
    try:  # motor único: el mismo del tablero y del Gold (scm.simulacion)
        from scm import simulacion as ext
        p = _parte(t)
        hoy = _hoy(t)
        real = {}
        try:
            from scm.store import GoldStore
            fp = GoldStore().tablas().get("fact_parte_diario")
            if fp is not None and len(fp):
                real = {pd.to_datetime(x.fecha).date(): float(x.engaste) for x in fp.itertuples()
                        if pd.notna(x.engaste) and x.estado == "CERRADO"}
        except Exception:
            pass
        falta = _num(p.get("falta_engastar"))
        necesario = (sum(real.values()) + falta) if falta is not None else None
        r = ext.simular_parametros(hoy, real, necesario, **{k: v for k, v in args.items() if v is not None})
        return _salida(t, {"motor": "scm.simulacion", **r})
    except Exception as ex:
        nota = f"scm.simulacion falló ({ex}); se usó la simulación simple."
    p = _parte(t)
    ritmo = _num(p.get("ritmo_engaste_5d"))
    r = simular_engaste(**args, hoy=_hoy(t), falta=_num(p.get("falta_engastar")), fin=_fecha(p.get("fin_engaste"), FIN_ENGASTE_DEF),
                        eficiencia_observada=(ritmo / CAPACIDAD_ESTANDAR) if ritmo else None)
    if nota:
        r["nota"] = nota
    return _salida(t, r)


def backlog_pcp(t: Torre = TORRE) -> dict:
    """Backlog del PCP: qué está en producción, stand by, sin materia prima, en control de calidad o por lotear."""
    out: dict = {}
    try:
        foto = json.loads(FOTO_PCP.read_text(encoding="utf-8"))
        out["foto_pcp"] = {"fecha": foto.get("fecha"), "fuente": foto.get("fuente"), "canales": foto.get("canales"),
                           "backlog_por_etapa": foto.get("backlog"), "pedidos_por_estado": foto.get("pedidos"),
                           "meta_pcp_nov": foto.get("meta_pcp_nov")}
    except (OSError, ValueError):
        out["foto_pcp"] = None
    of = t.tabla("plan_pcp_of")
    if len(of) and "condicion" in of:
        of = of.assign(cant_programada=pd.to_numeric(of.get("cant_programada"), errors="coerce").fillna(0))
        g = of.groupby("condicion", dropna=False).agg(ordenes=("orden_fabricacion", "count"), cantidad=("cant_programada", "sum"))
        out["ordenes_por_condicion"] = _registros(g.reset_index())
        if "licitacion_mexico" in of:
            mx = of[of.licitacion_mexico.astype(str).str.lower().isin(["true", "1", "si", "sí"])]
            out["mexico_por_condicion"] = _registros(mx.groupby("condicion", dropna=False).cant_programada.sum().reset_index())
        sb = of[of.condicion.astype(str).str.upper().isin(["STAND BY", "SIN MP"])]
        cols = [c for c in ("orden_fabricacion", "condicion", "codsut", "descripcion", "canal", "cant_programada", "fecha_engaste",
                            "licitacion_mexico") if c in sb]
        out["ordenes_detenidas_top"] = _registros(sb.sort_values("cant_programada", ascending=False)[cols].head(15))
    out["que_va_y_que_no"] = {
        "EN PROD / en proceso de fabricación": "Va: se programa y cuenta para la meta.",
        "STAND BY": "No va hasta que Comercial/PCP la libere; no programar máquinas ni personas sobre ella.",
        "SIN MP": "No va: falta materia prima; escalar a Compras/Logística con fecha de llegada.",
        "Control de calidad": "Espera liberación de Calidad; va en cuanto se libere (seguir a diario).",
        "Por lotear": "Falta asignar lote; PCP debe lotear para que entre al programa.",
    }
    return _salida(t, out)


def recomendaciones(t: Torre = TORRE) -> dict:
    """Recomendaciones priorizadas del asesor (impacto und/día) y las del parte diario."""
    p = _parte(t)
    return _salida(t, {"recomendaciones_asesor": _registros(t.tabla("fact_recomendaciones")),
                       "recomendaciones_parte": [x for x in str(p.get("recomendaciones") or "").split("\n") if x.strip()],
                       "fecha": p.get("fecha")})


def clima_lima(dias: int = 7) -> dict:
    """Pronóstico de 7 días para Lima (Open-Meteo) con recomendación de hidratación si la máxima ≥ 27 °C."""
    return clima.pronostico_lima(dias)


def preguntar_asistente(pregunta: str, t: Torre = TORRE) -> dict:
    """Pregunta al asistente del tablero (POST /api/asistente). Sin API, responde el asistente local."""
    if t.api_disponible():
        try:
            r = t._post("/api/asistente", {"pregunta": pregunta, "historial": []})
            return _salida(t, {**r, "via": "API Torre"})
        except Exception as ex:
            err = str(ex)
        else:
            err = None
    else:
        err = "API de la Torre no disponible"
    from scm import agente
    g = dict(t._tablas_fijas) if t._tablas_fijas is not None else None
    r = agente.responder(pregunta, g=g)
    return _salida(t, {**r, "via": "asistente local", "aviso": err})


# ======================================================================================================================
# Cerebro (skills) como recursos MCP
# ======================================================================================================================
def skills_cerebro(base: Path = CEREBRO) -> dict[str, str]:
    """{nombre: contenido} de cerebro/skills/*/SKILL.md (ordenado)."""
    d = base / "skills"
    if not d.is_dir():
        return {}
    return {p.parent.name: p.read_text(encoding="utf-8") for p in sorted(d.glob("*/SKILL.md"))}


INSTRUCCIONES = """Torre de Control de Producción de Unilene (suturas). Meta unificada al 05/01/2027: 9,064,608 suturas
(México 5,764,608 + regulares nov 1,600,000 + dic 1,700,000), PT listo el 04/01, días L-V sin feriados.
Reglas: toda cifra sale de una herramienta (nunca inventes ni estimes números); indica la fecha del dato y si es preliminar
(el día de Satélite va de 07:00 a 06:59). Responde corto para un líder: conclusión en 1 frase + 3 acciones cuantificadas.
Empieza por estado_meta o parte_diario; para «¿qué pasa si…?» usa simular; para personas, personas_hoy; para el calor,
clima_lima. El método de cada área está en los recursos cerebro://skills/<nombre>. Nunca pidas ni muestres nombres de personas."""


def _clase_servidor():
    try:
        from mcp.server.mcpserver import MCPServer  # mcp >= 2
        return MCPServer, 2
    except ImportError:
        from mcp.server.fastmcp import FastMCP  # mcp 1.x
        return FastMCP, 1


def crear_servidor(host: str = "127.0.0.1", port: int = 8765, torre: Torre | None = None):
    """Arma el servidor MCP con las herramientas y los recursos del cerebro."""
    t = torre or TORRE
    clase, version = _clase_servidor()
    kw = {"instructions": INSTRUCCIONES}
    if version == 1:
        kw.update(host=host, port=port)
    mcp = clase("torre-unilene", **kw)

    @mcp.tool(name="estado_meta")
    def estado_meta_() -> dict:
        """Cómo vamos con la meta 9,064,608 al 05/01: cuánto llevamos y cuánto falta (total, México y regulares), producto
        terminado, requerido por día hábil, ritmo de los últimos 5 días, ayer vs meta y semáforo. Úsala primero."""
        return estado_meta(t)

    @mcp.tool(name="parte_diario")
    def parte_diario_(desde: str | None = None, hasta: str | None = None) -> dict:
        """Parte diario: ayer engaste vs meta, faltó, turno día/noche con máquinas y engastadores, México vs regulares, PT,
        presentes, acumulado y requerido por día; con desde/hasta (AAAA-MM-DD) el detalle día por día."""
        return parte_diario(desde, hasta, t)

    @mcp.tool(name="debimos_hicimos")
    def debimos_hicimos_(area: str = "engaste", desde: str | None = None, hasta: str | None = None) -> dict:
        """Debimos vs hicimos por área (engaste, probado, acondicionado/enrollado, sellado/esterilizado, etiquetado,
        encajado/producto terminado) entre dos fechas AAAA-MM-DD (por defecto los últimos 7 días cerrados)."""
        return debimos_hicimos(area, desde, hasta, t)

    @mcp.tool(name="personas_hoy")
    def personas_hoy_() -> dict:
        """Personas por proceso hoy: asignadas, presentes, % asistencia, und/persona/día, requeridas para la meta y cuántas
        faltan; y por turno. Solo cantidades y códigos, nunca nombres."""
        return personas_hoy(t)

    @mcp.tool(name="simular")
    def simular_(calendario: str = "L-V", turnos: int = 2, maquinas_p1: int = 23, maquinas_p2: int = 17, maquinas_noche: int = 12,
                 asistencia_pct: float | None = None, feriados_trabajados: list[str] | None = None, bono_pct: float = 0.0,
                 eficiencia: float | None = None) -> dict:
        """¿Qué pasa si…? Simula el engaste hasta el cierre (27/12) y dice si cumple lo que falta. calendario: L-V | L-S | L-D;
        turnos: 1, 2 (día + noche) o 3 (07-15, 15-23, 23-07); máquinas por planta (P1 Napo 450 hasta 23, P2 Napo 476 hasta 17)
        y en noche/turnos extra; asistencia_pct 0-1; feriados_trabajados: fechas AAAA-MM-DD (08/12, 09/12, 25/12) o ['todos'];
        bono_pct 0-1; eficiencia 0-1 (vacío = la observada en los últimos 5 días). Llama varias veces para comparar."""
        f = feriados_trabajados
        if isinstance(f, list) and any(str(x).lower() == "todos" for x in f):
            f = True
        return simular(calendario, turnos, maquinas_p1, maquinas_p2, maquinas_noche, asistencia_pct, f, bono_pct, eficiencia, t)

    @mcp.tool(name="backlog_pcp")
    def backlog_pcp_() -> dict:
        """Backlog del PCP: por etapa y canal, stand by, sin materia prima, control de calidad, por lotear, órdenes detenidas
        y qué va y qué no va al programa."""
        return backlog_pcp(t)

    @mcp.tool(name="recomendaciones")
    def recomendaciones_() -> dict:
        """Recomendaciones priorizadas de la Torre con su impacto en unidades por día."""
        return recomendaciones(t)

    @mcp.tool(name="clima_lima")
    def clima_lima_(dias: int = 7) -> dict:
        """Pronóstico de Lima (Open-Meteo) para los próximos días con recomendación de hidratación, pausas activas y rotación
        si la máxima es ≥ 27 °C."""
        return clima_lima(dias)

    @mcp.tool(name="preguntar_asistente")
    def preguntar_asistente_(pregunta: str) -> dict:
        """Hace la pregunta al asistente del tablero de la Torre (la misma respuesta que ven todos en /torre)."""
        return preguntar_asistente(pregunta, t)

    def _recurso(texto: str):
        def leer() -> str:
            return texto
        return leer

    readme = CEREBRO / "README.md"
    if readme.exists():
        mcp.resource("cerebro://readme", name="cerebro-readme", description="Qué es el cerebro y cómo se usa",
                     mime_type="text/markdown")(_recurso(readme.read_text(encoding="utf-8")))
    for nombre, texto in skills_cerebro().items():
        mcp.resource(f"cerebro://skills/{nombre}", name=f"skill-{nombre}", description=f"Skill del cerebro: {nombre}",
                     mime_type="text/markdown")(_recurso(texto))
    return mcp


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description="Servidor MCP de la Torre de Control (Unilene)")
    ap.add_argument("--http", action="store_true", help="streamable HTTP (servidor central) en vez de stdio")
    ap.add_argument("--host", default=os.getenv("SCM_MCP_HOST", "0.0.0.0"))
    ap.add_argument("--port", type=int, default=int(os.getenv("SCM_MCP_PORT", "8765")))
    a = ap.parse_args(argv)
    mcp = crear_servidor(a.host, a.port)
    if not a.http:
        mcp.run()          # stdio: no escribir nada en stdout
        return
    print(f"MCP Torre en http://{a.host}:{a.port}/mcp", file=sys.stderr)
    if _clase_servidor()[1] == 2:
        mcp.run("streamable-http", host=a.host, port=a.port)
    else:
        mcp.run("streamable-http")


if __name__ == "__main__":
    main()
