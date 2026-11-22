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
COMPONENTES = {"mexico": ("mexic", "licitac", "birmex", "impoexpo"), "nov_nac": ("nacional",), "nov_exp": ("export",),
               "dic_nac": ("diciembre",), "imprevistos": ("imprevist", "oportunidad")}
GRUPOS = {"P1_T1": "Planta 1 · turno 1", "P2_T1": "Planta 2 · turno 1", "T2": "Turno 2 (noche)"}
MENU = ("Soy *Wilson*, de la Torre de Control. Pregúntame, por ejemplo:\n"
        "• ¿Cómo vamos con la meta?\n• ¿Cuántos engastes vamos? / ¿cuánto se engastó ayer?\n"
        "• ¿Cuánto acondicionado (enrollado) hicimos?\n• ¿Cuánto PT llevamos de México?\n"
        "• ¿Quién es el líder de engaste noche?\n• ¿Cuántas personas hay hoy en engaste?\n• ¿Qué hacemos para cumplir?")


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
    if area == "engaste":
        out.append("Fuente: digitador de engaste de Satélite, día de 07:00 a 06:59 (mismo SP del Listado de engastes).")
    return "\n".join(out)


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
    return f"Personas que marcaron en el reloj · {_dm(f['fecha'])}:\n" + "\n".join(lin) + (f"\nEngaste por turno: {det}" if det else "")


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
            not any(k in q for k in ("necesit", "falta", "requier")):
        return "personas", None
    for c, cl in COMPONENTES.items():
        if any(k in q for k in cl):
            return "componentes", c
    for a, (_, cl) in AREAS.items():
        if any(k in q for k in cl):
            return "area", a
    if any(k in q for k in CUMPLIR):
        return "cumplir", None
    return "ia", None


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
    if it == "area":
        return _resp_area(d, arg, q), it, "reglas"
    if it == "componentes":
        return _resp_componentes(d, q), it, "reglas"
    if it == "personas":
        return _resp_personas(d), it, "reglas"
    if it == "maquinas":
        return _resp_maquinas(d), it, "reglas"
    from scm import agente
    if it == "cumplir":
        t = agente.texto_como_vamos(d)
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
    return texto


def para_teams(texto: str) -> str:
    """WhatsApp usa *negrita*; Teams (markdown) usa **negrita** y necesita doble salto de línea."""
    return re.sub(r"\*([^*\n]+)\*", r"**\1**", texto).replace("\n", "\n\n")
