"""Wilson · canal conversacional de la Torre de Control (WhatsApp y Microsoft Teams).

Wilson NO es otro sistema: responde con los MISMOS números del tablero (/api/tablero = Satélite + Kardex en vivo +
Excel de Proceso productivo de SharePoint) y, si la pregunta no es de las frecuentes, con el asistente de la Torre
(scm.agente: Claude con herramientas, o reglas fijas si no hay ANTHROPIC_API_KEY).

  pregunta ──► seguridad (lista blanca, límite, auditoría) ──► respuesta exacta (reglas sobre el tablero)
                                                            └► asistente IA (agente.responder) si no es frecuente

Seguridad (buenas prácticas OWASP LLM):
  · Solo responde a usuarios de la lista blanca: SCM_WILSON_WHATSAPP (teléfonos) y SCM_WILSON_TEAMS (aadObjectId de
    Entra ID). Todo vive en el .env del servidor, nunca en git.
  · Solo lectura: Wilson no escribe en Satélite, el ERP ni SharePoint, y no ejecuta acciones (techo de autonomía L1).
  · Los nombres de personas (responsables de 01.Original) se responden aquí, sin modelo de IA; si la pregunta trae un
    nombre, se reemplaza por [persona] antes de enviarla al modelo.
  · Límite de mensajes por usuario y auditoría (data/wilson/auditoria.jsonl, usuario con hash, sin teléfono).
  · Firmas: WhatsApp = X-Hub-Signature-256 (HMAC con el App Secret); Teams = JWT del Bot Framework (ver api.py).
"""
from __future__ import annotations

import datetime as dt
import hashlib
import hmac
import json
import os
import re
import time
import unicodedata
from collections import defaultdict, deque
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
LIMITE = (int(os.getenv("SCM_WILSON_LIMITE", "30")), 600)   # 30 mensajes cada 10 minutos por usuario
_USO: dict = defaultdict(deque)

AREAS = {  # id del tablero -> (nombre, palabras clave)
    "engaste": ("Engaste", ("engast", "engaste")),
    "acondicionado": ("Acondicionado (enrollado)", ("acondicion", "enroll", "enrrol", "sellad", "ensobr")),
    "esterilizado": ("Esterilizado", ("esteril",)),
    "secado": ("Secado", ("secad",)),
    "pt": ("Producto terminado", ("terminad", "encajad", "almacen", " pt", "entregad")),
}
SOLO_FLUJO = {"ensachetado": ("Ensachetado (mesas 101–103)", ("ensachet", "sachet", "sobre neum", "sobre manual")),
              "programado": ("Programado", ("programad", "programacion")),
              "cc": ("Control de calidad (ingreso)", ("control de calidad", "cuarentena"))}
COMPONENTES = {"mexico": ("mexic", "licitac", "birmex", "impoexpo"), "nov_nac": ("nacional",), "nov_exp": ("export",),
               "dic_nac": ("diciembre",), "imprevistos": ("imprevist", "oportunidad")}
GRUPOS = {"P1_T1": "Planta 1 · turno 1", "P2_T1": "Planta 2 · turno 1", "T2": "Turno 2 (noche)"}
MENU = ("Soy *Wilson*, de la Torre de Control. Pregúntame, por ejemplo:\n"
        "• ¿Cómo vamos con la meta?\n• ¿Cuántos engastes vamos? / ¿cuánto se engastó ayer?\n"
        "• ¿Cuánto acondicionado (enrollado) hicimos?\n• ¿Cuánto PT llevamos de México?\n"
        "• ¿Cuánto engaste de México / exportación / nacional?\n• ¿Cuánto ensachetado hicimos?\n"
        "• Resumen del flujo (todas las etapas por proyecto)\n"
        "• ¿Quién es el líder de engaste noche?\n• ¿Cuántas personas hay hoy en engaste y en acondicionado?\n"
        "• ¿Qué hacemos para cumplir? / dame sugerencias\n"
        "• Ciclo de México (pedido → lote → PCP → dispensado → … → PT)\n"
        "• ¿Cuánto falta lotear de México y por qué? / ¿qué materia prima falta?\n"
        "• Clave 060.841.0882 (todo el ciclo de una clave)\n"
        "Respondo corto. Para ver todo, empieza con «detalle», por ejemplo: detalle engaste.")
RX_CLAVE = re.compile(r"\b(\d{3}\.\d{3}\.\d{4})\b|\bclave\s+([0-9.]{3,12})")
# etapa del flujo por proyecto (Directorio › «Flujo de producción por proyecto»)
FLUJO = {"engaste": "ENGASTE", "acondicionado": "ACONDICIONADO", "esterilizado": "ESTERILIZADO", "secado": "SECADO", "pt": "PT",
         "ensachetado": "ENSACHETADO", "programado": "PROGRAMADO", "cc": "CC"}
PROYECTO = {"MEX": ("mexic", "licitac", "impoexpo", "birmex"), "EXP": ("export", " expo "), "NAC": ("nacional", " nac ")}
NOM_PROY = {"TOT": "Total", "MEX": "México", "EXP": "Exportación", "NAC": "Nacional"}


# ------------------------------------------------------------------ utilidades
def _t(s: str) -> str:
    s = unicodedata.normalize("NFKD", str(s or "").lower()).encode("ascii", "ignore").decode()
    return " " + re.sub(r"\s+", " ", s).strip() + " "


def _n(v) -> str:
    return "—" if v is None else f"{float(v):,.0f}"


def _p(v) -> str:
    return "—" if v is None else f"{float(v):.0%}"


def _dm(f) -> str:
    return f"{str(f)[8:10]}/{str(f)[5:7]}" if f else "—"


def _hash(usuario: str) -> str:
    return hashlib.sha256(f"wilson:{usuario}".encode()).hexdigest()[:12]


def lista_blanca(canal: str) -> set[str]:
    var = {"whatsapp": "SCM_WILSON_WHATSAPP", "teams": "SCM_WILSON_TEAMS"}.get(canal, "")
    return {re.sub(r"[^0-9a-z\-]", "", x.strip().lower()) for x in os.getenv(var, "").replace(";", ",").split(",") if x.strip()}


def autorizado(canal: str, usuario: str) -> bool:
    if canal == "web":  # /api/wilson ya exige la clave de la API
        return True
    if canal == "teams" and os.getenv("SCM_WILSON_TEAMS", "").strip() == "*":
        return bool(usuario)   # todo el tenant de Unilene (el conector ya filtra el tenant; quién instala la app lo decide la directiva de Teams)
    return re.sub(r"[^0-9a-z\-]", "", str(usuario or "").lower()) in lista_blanca(canal)


def dentro_del_limite(usuario: str, ahora: float | None = None) -> bool:
    n, ventana = LIMITE
    t = time.time() if ahora is None else ahora
    q = _USO[_hash(usuario)]
    while q and t - q[0] > ventana:
        q.popleft()
    if len(q) >= n:
        return False
    q.append(t)
    return True


def auditar(canal: str, usuario: str, pregunta: str, intencion: str, modo: str, ms: int) -> None:
    try:
        d = Path(os.getenv("SCM_WILSON_LOG", ROOT / "data" / "wilson"))
        d.mkdir(parents=True, exist_ok=True)
        with open(d / "auditoria.jsonl", "a", encoding="utf-8") as f:
            f.write(json.dumps({"ts": dt.datetime.now().isoformat(timespec="seconds"), "canal": canal, "usuario": _hash(usuario),
                                "pregunta": pregunta[:500], "intencion": intencion, "modo": modo, "ms": ms}, ensure_ascii=False) + "\n")
    except OSError:
        pass


def firma_whatsapp_valida(cuerpo: bytes, cabecera: str | None, secreto: str | None) -> bool:
    """X-Hub-Signature-256 = 'sha256=' + HMAC-SHA256(App Secret, cuerpo crudo)."""
    if not secreto or not cabecera or not cabecera.startswith("sha256="):
        return False
    esperado = hmac.new(secreto.encode(), cuerpo, hashlib.sha256).hexdigest()
    return hmac.compare_digest(esperado, cabecera.split("=", 1)[1])


# ------------------------------------------------------------------ responsables (01.Original › Procesos)
def responsables() -> list[dict]:
    try:
        from scm import metas, proceso_productivo as pp
        return metas.responsables(pp.carpeta())
    except Exception:
        return []


def _resp_lideres(q: str, R: list[dict]) -> str | None:
    if not R:
        return "No encuentro la hoja «Procesos» de 01.Original en la carpeta de Proceso productivo."
    sel = [r for r in R if any(k in q for k in _claves_proceso(r["proceso"]))]
    if "noche" in q:
        sel = [r for r in sel if "noche" in _t(r["proceso"])] or sel
    elif " dia " in q or "manana" in q:
        sel = [r for r in sel if "noche" not in _t(r["proceso"])] or sel
    sel = sel or R
    lineas = [f"• {r['proceso']}: *{r['responsable'] or 'sin responsable asignado'}*" for r in sel]
    return "Responsables por proceso (Excel 01.Original › Procesos):\n" + "\n".join(lineas)


def _claves_proceso(nombre: str) -> tuple:
    t = _t(nombre)
    for _, (_, cl) in AREAS.items():
        if any(c.strip() in t for c in cl):
            return tuple(c for c in cl)
    return tuple(w for w in t.split() if len(w) > 3)


# ------------------------------------------------------------------ respuesta corta (por defecto) o detalle
DETALLE = (" detalle", "desglose", "completo", " todo ", "por turno", "por planta", "explica", " mas info", " amplia")


def _detalle(q: str) -> bool:
    """El usuario pide el detalle completo (turnos, plantas, proyectos, fuente)."""
    return any(k in q for k in DETALLE)


def _periodo(q: str) -> str | None:
    """Qué periodo pregunta: ayer, hoy, semana o acumulado; None = no lo dice (se responde ayer + acumulado)."""
    if any(k in q for k in (" ayer", "anoche", "ultimo dia", "dia anterior")):
        return "ayer"
    if any(k in q for k in (" hoy", "ahora", "en curso", "hasta el momento", "esta manana", "este turno")):
        return "hoy"
    if any(k in q for k in ("semana", "7 dias", "siete dias")):
        return "semana"
    if any(k in q for k in ("acumul", "llevamos", "vamos", "total", "desde el", "en lo que va", " mes")):
        return "acum"
    return None


def _pie(nombre: str) -> str:
    return f"\n_Escribe «detalle {nombre.split(' (')[0].lower()}» para ver turnos, proyectos y ritmo._"


def _productividad(d: dict, area: str) -> str:
    """Unidades por persona: unidades del día ÷ personas que registraron producción (Satélite). Periodos: Σ und ÷ Σ personas."""
    nombre = AREAS[area][0]
    e = _etapa_flujo(d, FLUJO.get(area))
    hoy = d.get("hoy")
    rows = [r for r in (((e or {}).get("proyectos") or {}).get("TOT") or {}).get("dias", [])
            if len(r) > 3 and r[1] and r[3] and r[0] < hoy]
    if not rows:
        return f"No tengo personas registradas en {nombre.lower()} para calcular la productividad."
    ay = rows[-1]
    lv = [r for r in rows if dt.date.fromisoformat(r[0]).weekday() < 5][-5:]
    p5 = sum(r[1] for r in lv) / sum(r[3] for r in lv) if lv else None
    return (f"Productividad de {nombre.split(' (')[0].lower()} ayer ({_dm(ay[0])}): *{_n(ay[1] / ay[3])}* und por persona "
            f"({_n(ay[1])} ÷ {ay[3]} personas)." + (f" Promedio de los últimos 5 días lun–vie: {_n(p5)}." if p5 else "")
            + _pie(nombre))


def _corta_area(d: dict, area: str, q: str) -> str:
    """Respuesta precisa a lo que se preguntó (1–2 líneas) con los mismos números del tablero."""
    if "productiv" in q or "por persona" in q:
        return _productividad(d, area)
    nombre = AREAS[area][0]
    a = next((x for x in d.get("areas", []) if x.get("id") == area), {}) or {}
    dias, hoy = _dias_area(d, area), d.get("hoy")
    cerr = [f for f in dias if f["fecha"] < hoy and f.get("hicimos") is not None]
    ayer, hoyf = (cerr[-1] if cerr else None), next((f for f in dias if f["fecha"] == hoy), None)
    acum, meta = sum(f.get("hicimos") or 0 for f in dias), a.get("meta")
    D = (d.get("directorio") or {}).get("dias") or []
    per = _periodo(q)
    lin = []
    if per in ("ayer", None) and ayer:
        e = (next((x for x in D if x["fecha"] == ayer["fecha"]), {}).get("etapas") or {}).get(area, {})
        deb = ayer.get("debimos") or e.get("plan")
        lin.append(f"{nombre} ayer ({_dm(ayer['fecha'])}): *{_n(ayer['hicimos'])}*"
                   + (f" de una meta de {_n(deb)} ({_p(ayer['hicimos'] / deb)})" if deb else "")
                   + (f", con {e['personas']} personas" if e.get("personas") else "") + ".")
    if per == "hoy":
        lin.append(f"{nombre} hoy ({_dm(hoy)}): *{_n((hoyf or {}).get('hicimos') or 0)}* hasta ahora"
                   + (f"; la meta del día es {_n(a['hoy_debe'])}" if a.get("hoy_debe") else "") + ".")
    if per == "semana":
        u7 = cerr[-7:]
        h7, d7 = sum(f["hicimos"] or 0 for f in u7), sum(f.get("debimos") or 0 for f in u7)
        if u7:
            lin.append(f"{nombre} últimos 7 días ({_dm(u7[0]['fecha'])}–{_dm(u7[-1]['fecha'])}): *{_n(h7)}*"
                       + (f" de {_n(d7)} ({_p(h7 / d7)})" if d7 else "") + ".")
    if per in ("acum", None):
        falta = max(0, (meta or 0) - acum) if meta else None
        lin.append(f"Desde el 02/11 llevamos *{_n(acum)}*" + (f" de {_n(meta)} ({_p(acum / meta)})" if meta else "")
                   + (f"; faltan {_n(falta)}: hay que hacer {_n(a['base_dia'])} por día lun–vie hasta el {_dm(a.get('fin'))}"
                      if falta and a.get("base_dia") else "") + ".")
    return ("\n".join(lin) or f"No tengo datos de {nombre.lower()} para ese periodo.") + _pie(nombre)


def _corta_area_proyecto(d: dict, etapa: str, proy: str, q: str) -> str:
    e = _etapa_flujo(d, FLUJO.get(etapa))
    if not e:
        return "No tengo el flujo por proyecto en este momento (sin conexión a Satélite)."
    f, per, nom = (e.get("proyectos") or {}).get(proy) or {}, _periodo(q), f"{e['nombre']} · {NOM_PROY[proy]}"
    dias = {x[0]: x for x in f.get("dias") or []}
    ay = (_flujo(d).get("ayer"))
    lin = []
    if per in ("ayer", None):
        m = (dias.get(ay) or [None, None, None])[2]
        lin.append(f"{nom} ayer: *{_n(f.get('real_ayer'))}*" + (f" de una meta de {_n(m)}" if m else "")
                   + (f", con {f['personas_ayer']} personas" if f.get("personas_ayer") else "") + ".")
    if per == "hoy":
        lin.append(f"{nom} hoy: *{_n(f.get('real_hoy') or 0)}* hasta ahora" + (f"; meta del día {_n(f['meta_hoy'])}" if f.get("meta_hoy") else "") + ".")
    if per in ("acum", "semana", None):
        lin.append(f"{nom} desde el {_dm(_flujo(d).get('desde'))}: *{_n(f.get('real_acum'))}*"
                   + (f" de {_n(f['meta'])} ({_p(f.get('avance'))})" if f.get("meta") else "")
                   + (f"; vamos al {_p(f['vs_meta_fecha'])} de lo que tocaba a la fecha" if f.get("vs_meta_fecha") is not None else "") + ".")
    return "\n".join(lin) + f"\n_Escribe «detalle {e['nombre'].lower()} {NOM_PROY[proy].lower()}» para ver más._"


def _corta_personas(d: dict) -> str:
    D = (d.get("directorio") or {}).get("dias") or []
    f = next((x for x in reversed(D) if any((e or {}).get("personas") for e in x.get("etapas", {}).values())), None)
    if not f:
        return "No tengo la asistencia de hoy (sin conexión a Satélite)."
    nom = dict((k, v[0].split(" (")[0]) for k, v in AREAS.items())
    return (f"Personas que marcaron el {_dm(f['fecha'])}: "
            + " · ".join(f"{nom[k]} *{e['personas']}*" for k, e in f["etapas"].items() if e.get("personas"))
            + ".\n_Escribe «detalle personas» para ver turnos y quiénes registraron producción._")


def _corta_cumplir(d: dict) -> str | None:
    v = ((d.get("como_vamos") or {}).get("veredicto")) or {}
    m = d.get("meta") or {}
    if not v.get("mensaje") or not m.get("total"):
        return None
    eng = next((a for a in d.get("areas", []) if a.get("id") == "engaste"), {}) or {}
    return ((f"*Sí vamos a cumplir.* " if v.get("cumple") else "*Al ritmo actual no llegamos.* ")
            + f"Entregado a PT {_n(m.get('entregado'))} de {_n(m['total'])} ({_p(m.get('entregado', 0) / m['total'])}). "
            + (f"Engaste debe hacer {_n(eng['base_dia'])} por día lun–vie hasta el {_dm(eng.get('fin'))} y el ritmo es {_n(eng.get('ritmo'))}."
               if eng.get("base_dia") and eng.get("ritmo") else v["mensaje"])
            + "\n_Escribe «detalle cómo vamos» para ver las acciones y quién responde._")


# ------------------------------------------------------------------ respuestas exactas sobre el tablero
def _dias_area(d: dict, area: str) -> list[dict]:
    a = next((x for x in d.get("areas", []) if x.get("id") == area), None)
    return [f for f in (a or {}).get("dias", []) if not f.get("futuro")]


def _resp_area(d: dict, area: str, q: str) -> str:
    nombre = AREAS[area][0]
    a = next((x for x in d.get("areas", []) if x.get("id") == area), {}) or {}
    dias = _dias_area(d, area)
    hoy = d.get("hoy")
    cerr = [f for f in dias if f["fecha"] < hoy and f.get("hicimos") is not None]
    ayer = cerr[-1] if cerr else None
    hoyf = next((f for f in dias if f["fecha"] == hoy), None)
    acum = sum(f.get("hicimos") or 0 for f in dias)
    D = (d.get("directorio") or {}).get("dias") or []
    pr = next((p for p in ((d.get("como_vamos") or {}).get("proyeccion") or []) if p.get("id") == area), {})
    out = [f"*{nombre}* · datos al {_dm(hoy)} (Satélite en vivo {(d.get('vivo') or {}).get('hora', '')})"]
    out.append(f"• Acumulado desde el 02/11: *{_n(acum)}* de {_n(a.get('meta'))} ({_p(acum / a['meta'] if a.get('meta') else None)})")
    if ayer:
        dd = next((x for x in D if x["fecha"] == ayer["fecha"]), {})
        e = (dd.get("etapas") or {}).get(area, {})
        pers = f" con {e['personas']} personas" if e.get("personas") else ""
        plan = f" · plan {_n(e.get('plan'))} ({_p(e.get('pct'))})" if e.get("plan") else ""
        out.append(f"• Último día cerrado ({_dm(ayer['fecha'])}): *{_n(ayer['hicimos'])}*{pers}{plan}")
        if area == "engaste" and dd.get("engaste"):
            g = dd["engaste"]
            for k, n in GRUPOS.items():
                x = g.get(k) or {}
                if x.get("cantidad"):
                    out.append(f"   – {n}: {_n(x['cantidad'])} · {x.get('engastadores', '—')} engastadores · {x.get('maquinas', '—')} máquinas")
    if hoyf and hoyf.get("hicimos"):
        out.append(f"• Hoy en curso ({_dm(hoy)}): {_n(hoyf['hicimos'])} hasta ahora (el digitador se carga con retraso)")
    if pr:
        out.append(f"• Ritmo {_n(pr.get('ritmo'))}/día lun–vie · se necesita {_n(pr.get('necesario'))}/día · "
                   f"llegaríamos al {_p(pr.get('pct'))} de la meta")
    et = _etapa_flujo(d, FLUJO.get(area))
    if et:
        pp_ = et.get("proyectos") or {}
        out.append("• Por proyecto desde el 01/11: " + " · ".join(
            f"{NOM_PROY[p]} {_n((pp_.get(p) or {}).get('real_acum'))}" for p in ("MEX", "EXP", "NAC")))
    if area == "engaste":
        out.append("Fuente: digitador de engaste de Satélite, día de 07:00 a 06:59 (mismo SP del Listado de engastes).")
    return "\n".join(out)


def _flujo(d: dict) -> dict:
    return (d.get("directorio") or {}).get("flujo") or {}


def _etapa_flujo(d: dict, eid: str | None) -> dict | None:
    return next((e for e in _flujo(d).get("etapas", []) if e.get("id") == eid), None) if eid else None


def _resp_area_proyecto(d: dict, etapa: str, proy: str) -> str:
    e = _etapa_flujo(d, FLUJO.get(etapa))
    if not e:
        return "No tengo el flujo por proyecto en este momento (sin conexión a Satélite)."
    f = (e.get("proyectos") or {}).get(proy) or {}
    out = [f"*{e['nombre']} · {NOM_PROY[proy]}* · del {_dm(_flujo(d).get('desde'))} al {_dm(d.get('hoy'))}",
           f"• Acumulado: *{_n(f.get('real_acum'))}*" + (f" de {_n(f['meta'])} ({_p(f.get('avance'))})" if f.get("meta") else "")]
    if f.get("meta_acum"):
        out.append(f"• A la fecha debíamos llevar {_n(f['meta_acum'])} → vamos al *{_p(f.get('vs_meta_fecha'))}*")
    out.append(f"• Ayer: {_n(f.get('real_ayer'))} · hoy hasta ahora: {_n(f.get('real_hoy'))}"
               + (f" · meta de hoy {_n(f['meta_hoy'])}" if f.get("meta_hoy") else ""))
    if f.get("personas_ayer") or f.get("personas_hoy"):
        out.append(f"• Personas que registraron: ayer {f.get('personas_ayer') or 0} · hoy {f.get('personas_hoy') or 0}")
    if proy != "TOT":
        otros = " · ".join(f"{NOM_PROY[p]} {_n(((e.get('proyectos') or {}).get(p) or {}).get('real_acum'))}"
                           for p in ("MEX", "EXP", "NAC") if p != proy)
        out.append(f"• Los otros proyectos: {otros}")
    out.append(f"Fuente: {e.get('fuente')}. Proyecto con la regla de Satélite (lista 86 / OF PE / resto).")
    return "\n".join(out)


def _resp_flujo(d: dict) -> str:
    F = _flujo(d)
    if not F.get("etapas"):
        return "No tengo el flujo por proyecto en este momento (sin conexión a Satélite)."
    lin = [f"*Flujo de producción* · del {_dm(F.get('desde'))} al {_dm(d.get('hoy'))} (acumulado total · México / Exportación / Nacional)"]
    for e in F["etapas"]:
        p = e.get("proyectos") or {}
        t = p.get("TOT") or {}
        av = f" ({_p(t.get('vs_meta_fecha'))} de lo que tocaba a la fecha)" if t.get("vs_meta_fecha") is not None else ""
        lin.append(f"• {e['nombre']}: *{_n(t.get('real_acum'))}*{av} · "
                   + " / ".join(_n((p.get(k) or {}).get("real_acum")) for k in ("MEX", "EXP", "NAC")))
    return "\n".join(lin)


def _ciclo(d: dict) -> dict:
    return (d.get("directorio") or {}).get("ciclo_e2e") or {}


SIN_CICLO = "No tengo el ciclo de pedidos en este momento (sin conexión al ERP / Satélite). Intenta en unos minutos."


def _resp_ciclo(d: dict, proy: str) -> str:
    C = _ciclo(d)
    pr = next((p for p in C.get("proyectos", []) if p["id"] == proy), None)
    if not C.get("ok") or not pr:
        return SIN_CICLO
    lin = [f"*Ciclo de vida · {pr['nombre']}* (pedido → PT, acumulado de los pedidos en curso al {_dm(C.get('hoy'))})"]
    for e in pr["etapas"]:
        extra = "" if e.get("falta") is None else (f" ({_p(e['pct'])}" + (f", falta {_n(e['falta'])})" if e["falta"] else ")"))
        lin.append(f"• {e['nombre']}: *{_n(e['uds'])}*{extra}" + (f" · {e['ofs']} OF" if e.get("ofs") else ""))
    dn = sorted([x for x in pr["donde"] if x["ofs"] and x["id"] != "PT"], key=lambda x: -x["ofs"])[:3]
    if dn:
        lin.append("OF en proceso hoy (etapa más avanzada): " + " · ".join(f"{x['nombre']} {x['ofs']}" for x in dn))
    lin.append("Detalle por clave y por qué no se lotea: /ciclo de la Torre.")
    return "\n".join(lin)


def _resp_loteo(d: dict, proy: str) -> str:
    C = _ciclo(d)
    if not C.get("ok"):
        return SIN_CICLO
    M = C.get("mexico")
    if proy == "MEX" and M:
        e = M["estados"]
        lin = [f"*México · loteo de la 1.ª entrega* ({M['claves']} claves, requerido {_n(M['requerido'])})",
               f"• Loteado: *{_n(M['loteado'])}* · pendiente de lotear *{_n(M['pendiente_lotear'])}*",
               f"• Claves: {e['Lote total']} con lote total · {e['Lote parcial']} parcial · {e['Sin lote']} sin lote",
               f"• Por qué: falta cargar como pedido {_n(M['sin_pedido'])} (simulación del {M.get('carga_simulacion') or '—'}: "
               f"{_n(M['sim_loteable'])} se podrían lotear con el stock, {_n(M['sim_pendiente'])} sin materia prima) "
               f"y {_n(M['pedido_sin_lote'])} ya pedidos sin lote ({M['lineas_falta_mp']} líneas a las que les falta MP)."]
        top, vistos = [], set()
        for f in sorted([f for f in C.get("faltantes", []) if f["origen"] == "PEDIDO"], key=lambda f: -f["deficit"]):
            if f["componente"] not in vistos:
                vistos.add(f["componente"])
                top.append(f"• {f['componente_desc'] or f['componente']}: faltan {_n(f['deficit'])} → {f['situacion']}")
            if len(top) == 4:
                break
        if top:
            lin.append("Materia prima que más falta:\n" + "\n".join(top))
        lin.append(f"Análisis de MP del ERP (RptMex) del {M.get('carga_rptmex') or '—'}. Detalle por clave: /ciclo.")
        return "\n".join(lin)
    pr = next((p for p in C.get("proyectos", []) if p["id"] == proy), None)
    if not pr:
        return SIN_CICLO
    lo = next((e for e in pr["etapas"] if e["id"] == "LOTEADO"), {})
    sl = [x for x in C.get("sin_lote", []) if x["proyecto"] == proy][:3]
    lin = [f"*{pr['nombre']} · loteo*: loteado {_n(lo.get('uds'))} de {_n(lo.get('base'))} pedidos ({_p(lo.get('pct'))}); "
           f"sin lote {_n(lo.get('falta'))} en {lo.get('lineas_sin_lote', 0)} líneas."]
    lin += [f"• {x['pedido']} L{x['linea']} {x.get('codsut') or x['item']}: {_n(x['pedida'])} (requerido {x.get('fecha_requerida') or '—'})"
            for x in sl]
    lin.append("El análisis de materia prima por línea solo está disponible para México.")
    return "\n".join(lin)


def _resp_clave(d: dict, clave: str) -> str:
    C = _ciclo(d)
    lista = (C.get("mexico") or {}).get("lista", [])
    if not lista:
        return SIN_CICLO
    c = next((x for x in lista if x["clave"] == clave), None) or next((x for x in lista if x["clave"].endswith(clave)), None)
    if not c:
        return f"No encuentro la clave {clave} en la 1.ª entrega de México (RptMex_ClaveFinal)."
    return "\n".join([
        f"*Clave {c['clave']}* · {c.get('codsut') or c['item']} · {c['estado']}",
        f"• Requerido {_n(c['requerido'])} · pedido {_n(c['pedido'])} · loteado {_n(c['loteado'])} ({c['lotes']} lotes)",
        f"• Programado {_n(c['programado'])} · dispensado {_n(c['dispensado'])} · engastado {_n(c['engaste'])}",
        f"• Acondicionado {_n(c['acondicionado'])}" + (f" (ensachetado {_n(c['ensachetado'])})" if c.get("ensachetado") else "")
        + f" · esterilizado {_n(c['esterilizado'])} · control de calidad {_n(c['cc'])}",
        f"• Entregado a PT *{_n(c['pt'])}* · falta {_n(c['falta_pt'])} para la 1.ª entrega",
        f"• {c['causa']}"])


def _resp_sugerencias(d: dict) -> str:
    from scm import agente
    base = agente.texto_como_vamos(d) or ""
    recs = [r for r in (d.get("recomendaciones") or []) if r][:4]
    atras = sorted([(e["proyectos"]["TOT"]["vs_meta_fecha"], e["nombre"]) for e in _flujo(d).get("etapas", [])
                    if ((e.get("proyectos") or {}).get("TOT") or {}).get("vs_meta_fecha") is not None])
    lin = [base] if base else []
    if atras:
        lin.append("Etapas más atrasadas contra lo que tocaba a la fecha: " + " · ".join(f"{n} {_p(v)}" for v, n in atras[:3]))
    if recs:
        lin.append("Sugerencias de la Torre:\n" + "\n".join(f"• {r}" for r in recs))
    return "\n".join(lin) or "No tengo sugerencias en este momento (sin conexión a Satélite)."


def _resp_componentes(d: dict, q: str) -> str:
    m = d.get("meta") or {}
    comp = m.get("componentes") or []
    sel = [c for c in comp if any(k in q for k in COMPONENTES.get(c["id"], ()))] or comp
    lineas = [f"• {c['nombre']}: vamos *{_n(c['vamos'])}* de {_n(c['meta'])} ({_p(c.get('pct'))}) · falta {_n(c.get('falta'))}"
              for c in sel]
    return (f"PT entregado a almacén por proyecto · datos al {_dm(d.get('hoy'))}:\n" + "\n".join(lineas)
            + f"\nTotal: {_n(m.get('entregado'))} de {_n(m.get('total'))} ({_p((m.get('entregado') or 0) / m['total'] if m.get('total') else None)}).")


def _resp_personas(d: dict) -> str:
    D = (d.get("directorio") or {}).get("dias") or []
    f = next((x for x in reversed(D) if any((e or {}).get("personas") for e in x.get("etapas", {}).values())), None)
    if not f:
        return "No tengo la asistencia de hoy (sin conexión a Satélite)."
    nom = dict((k, v[0]) for k, v in AREAS.items())
    lin = [f"• {nom[k]}: *{e['personas']}* asistieron" + (f" de {e['programados']} programados" if e.get("programados") else "")
           for k, e in f["etapas"].items() if e.get("personas")]
    g = f.get("engaste") or {}
    det = " · ".join(f"{GRUPOS[k]} {(g.get(k) or {}).get('asistieron') or 0}" for k in GRUPOS)
    reg = []
    for e in _flujo(d).get("etapas", []):
        t = (e.get("proyectos") or {}).get("TOT") or {}
        if e["id"] in ("ENGASTE", "ACONDICIONADO") and (t.get("personas_hoy") or t.get("personas_ayer")):
            reg.append(f"• {e['nombre']}: hoy {t.get('personas_hoy') or 0} · ayer {t.get('personas_ayer') or 0}")
    return (f"Personas que marcaron en el reloj · {_dm(f['fecha'])}:\n" + "\n".join(lin) + (f"\nEngaste por turno: {det}" if det else "")
            + ("\nPersonas que registraron producción en Satélite (digitador):\n" + "\n".join(reg) if reg else ""))


def _resp_maquinas(d: dict) -> str:
    D = (d.get("directorio") or {}).get("dias") or []
    f = next((x for x in reversed(D) if (x.get("maquinas") or {}).get("T1") and not x.get("en_curso")), None)
    if not f:
        return "No tengo el uso de máquinas (sin conexión a Satélite)."
    m = f["maquinas"]
    n = {"T1": "Engaste turno 1", "T2": "Engaste turno 2", "esterilizado": "Esterilizadores", "secado": "Secadores"}
    lin = [f"• {n[k]}: {x['usadas']} de {x['operativas']} usadas · {x['paradas']} paradas" for k, x in m.items() if k in n]
    return f"Máquinas con producción · {_dm(f['fecha'])}:\n" + "\n".join(lin)


CUMPLIR = ("cumpl", "meta", "vamos", "falta", "llegam", "proyecc", "hacemos", "hacer para", "estrateg", "alerta", "avance")


def intencion(pregunta: str) -> tuple[str, str | None]:
    q = _t(pregunta)
    if q.strip() in ("", "hola", "menu", "ayuda", "help", "inicio", "buenos dias", "buenas tardes", "buenas noches") \
            or any(k in q for k in (" ayuda ", " menu ", " que puedes ")):
        return "menu", None
    if any(k in q for k in ("lider", "responsable", "encargad", "jefe", "quien es", "quien ve", "a cargo")):
        return "lideres", None
    if any(k in q for k in (" maquina", "inoperativ", "parada")):
        return "maquinas", None
    if any(k in q for k in ("persona", "asistenc", "operari", "trabajador", "cuantos hay", "gente")) and \
            not any(k in q for k in ("necesit", "falta", "requier", "productiv", "por persona")):
        return "personas", None
    m = RX_CLAVE.search(q)
    if m:
        return "clave", (m.group(1) or m.group(2)).strip(".")
    proy0 = next((p for p, cl in PROYECTO.items() if any(k in q for k in cl)), None)
    if any(k in q for k in ("lotea", "lotiz", "loteo", "lotear", "sin lote", "materia prima", " mp ", "faltante", "falta mp")):
        return "loteo", proy0 or "MEX"
    if any(k in q for k in ("ciclo", "embudo", " e2e", "end to end", "pedido", "dispens", "trazab")):
        return "ciclo", proy0 or "TOT"
    if any(k in q for k in ("flujo", "resumen", "todas las etapas", "todo el proceso", "panorama")):
        return "flujo", None
    if any(k in q for k in ("sugerenc", "recomend", "consejo", "que hacemos", "que hago", "que debemos", "como mejorar")):
        return "sugerencias", None
    etapa = next((a for a, (_, cl) in {**SOLO_FLUJO, **AREAS}.items() if any(k in q for k in cl)), None)
    proy = next((p for p, cl in PROYECTO.items() if any(k in q for k in cl)), None)
    if etapa and (proy or etapa in SOLO_FLUJO) and not (etapa == "pt" and proy):
        return "area_proyecto", f"{etapa}|{proy or 'TOT'}"
    for c, cl in COMPONENTES.items():
        if any(k in q for k in cl):
            return "componentes", c
    for a, (_, cl) in AREAS.items():
        if any(k in q for k in cl):
            return "area", a
    if "productiv" in q or "por persona" in q:
        return "area", "engaste"   # sin etapa: el cuello de botella
    if any(k in q for k in CUMPLIR):
        return "cumplir", None
    return "ia", None


_CAJA = {"engaste": "engaste", "acondicionado": "acondicionado", "ensachetado": "acondicionado", "esterilizado": "esterilizado",
         "secado": "esterilizado", "pt": "almacen", "cc": "calidad", "programado": "pcp"}


def enlace(pregunta: str) -> str:
    """Caja de la Torre donde se ve lo que respondió Wilson (ruta con #, p. ej. «#/engaste»)."""
    it, arg = intencion(pregunta)
    if it in ("area", "area_proyecto"):
        etapa, _, proy = str(arg).partition("|")
        return f"#/{_CAJA.get(etapa, 'produccion')}" + (f"?p={proy}" if proy and proy != "TOT" else "")
    return {"loteo": "#/loteo", "clave": "#/pedidos", "ciclo": "#/flujo", "flujo": "#/produccion", "personas": "#/produccion",
            "maquinas": "#/engaste", "componentes": "#/almacen", "cumplir": "#/directorio",
            "sugerencias": "#/directorio"}.get(it, "#/inicio")


def ver_en_torre(pregunta: str) -> str:
    """Línea final para Teams/WhatsApp: «Ver en la Torre: <url>» (solo si SCM_TORRE_URL está definido)."""
    base = os.environ.get("SCM_TORRE_URL", "").rstrip("/")
    return f"\n\nVer en la Torre: {base}/{enlace(pregunta)}" if base else ""


def responder(pregunta: str, d: dict | None, g: dict | None = None) -> tuple[str, str, str]:
    """(texto, intención, modo). d = /api/tablero (tablero_actual)."""
    it, arg = intencion(pregunta)
    if it == "menu":
        return MENU, it, "reglas"
    q = _t(pregunta)
    if it == "lideres":
        return _resp_lideres(q, responsables()), it, "reglas"
    if not d:
        return "La Torre no tiene conexión con Satélite en este momento. Intenta en unos minutos.", it, "reglas"
    det = _detalle(q)   # por defecto la respuesta corta; «detalle …» trae todo
    if it == "area":
        return (_resp_area(d, arg, q) if det else _corta_area(d, arg, q)), it, "reglas"
    if it == "componentes":
        return _resp_componentes(d, q), it, "reglas"
    if it == "personas":
        return (_resp_personas(d) if det else _corta_personas(d)), it, "reglas"
    if it == "area_proyecto":
        return (_resp_area_proyecto(d, *arg.split("|")) if det else _corta_area_proyecto(d, *arg.split("|"), q)), it, "reglas"
    if it == "flujo":
        return _resp_flujo(d), it, "reglas"
    if it == "ciclo":
        return _resp_ciclo(d, arg), it, "reglas"
    if it == "loteo":
        return _resp_loteo(d, arg), it, "reglas"
    if it == "clave":
        return _resp_clave(d, arg), it, "reglas"
    if it == "sugerencias":
        return _resp_sugerencias(d), it, "reglas"
    if it == "maquinas":
        return _resp_maquinas(d), it, "reglas"
    from scm import agente
    if it == "cumplir":
        t = agente.texto_como_vamos(d) if det else (_corta_cumplir(d) or agente.texto_como_vamos(d))
        if t:
            return t, it, "reglas"
    # pregunta abierta: asistente de la Torre (IA con herramientas o reglas), sin nombres de personas
    limpia = pregunta
    for r in responsables():
        for nombre in re.split(r"[,/]| y ", r.get("responsable") or ""):
            nombre = nombre.strip()
            if len(nombre) > 3:
                limpia = re.sub(re.escape(nombre), "[persona]", limpia, flags=re.I)
    g = dict(g or {})
    g["_tablero"] = d
    out = agente.responder(limpia, None, g)
    return out["respuesta"], "ia", out.get("modo", "reglas")


def atender(canal: str, usuario: str, pregunta: str, d_fn, g_fn=None) -> str | None:
    """Punto único de entrada de los canales. None = no responder (usuario no autorizado: silencio, sin filtrar datos)."""
    t0 = time.time()
    pregunta = (pregunta or "").strip()[:1000]
    if not autorizado(canal, usuario):
        auditar(canal, usuario, pregunta, "no_autorizado", "-", 0)
        return None
    if not dentro_del_limite(usuario):
        auditar(canal, usuario, pregunta, "limite", "-", 0)
        return "Llegaste al límite de consultas por ahora. Intenta en unos minutos."
    it = intencion(pregunta)[0]
    d = d_fn() if it not in ("menu", "lideres") else None
    texto, it, modo = responder(pregunta, d, g_fn() if (g_fn and it == "ia") else None)
    auditar(canal, usuario, pregunta, it, modo, int((time.time() - t0) * 1000))
    return texto + (ver_en_torre(pregunta) if it not in ("menu", "lideres") else "")


def para_teams(texto: str) -> str:
    """WhatsApp usa *negrita*; Teams (markdown) usa **negrita** y necesita doble salto de línea."""
    return re.sub(r"\*([^*\n]+)\*", r"**\1**", texto).replace("\n", "\n\n")
