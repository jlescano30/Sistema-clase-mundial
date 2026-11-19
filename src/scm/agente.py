"""Asistente conversacional de la Torre de Control (Claude + herramientas sobre el Gold).

El gerente pregunta ("¿vamos a cumplir hoy?", "¿qué hacemos?") y el asistente responde con cifras que salen SOLO de las
herramientas (tablas Gold calculadas por scm.monitor / scm.ciclo / scm.asesor). El modelo explica y recomienda; no calcula.

Sin ANTHROPIC_API_KEY (o si la API falla) responde con las respuestas deterministas de faq_asistente.

Uso:  python -m scm.agente "¿Vamos a cumplir la meta esta semana?"
API:  POST /api/asistente {"pregunta": "...", "historial": [...]}
"""
from __future__ import annotations

import json
import os
import re
import sys
import unicodedata
from functools import lru_cache
from pathlib import Path

import pandas as pd

from scm.store import GoldStore, registros

MODELO = os.getenv("SCM_MODELO_IA", "claude-opus-5-5")
MAX_VUELTAS = 8

SISTEMA = """Eres el asistente de la Torre de Control de Producción de Unilene (suturas). Respondes a la Gerencia General y a
jefes de planta sobre la meta al 05/01/2027 del tablero /tablero (Proyecto México 1.ª entrega + nacional + exportación +
imprevistos; engaste descuenta lo que llega engastado de China).
- Para cumplimiento, avance, proyección, cuántas personas faltan o qué hacer, usa PRIMERO como_vamos: trae los mismos números
  que ve el Directorio en el tablero (meta, hecho, ritmo, necesario por día, proyección al cierre, capacidad y acciones). Si
  otra herramienta da una meta o un ritmo distinto, manda como_vamos.

Cómo respondes:
- Primero la conclusión en una frase: si cumplimos o no la meta (del día, de la semana o del hito) y por cuánto.
- Luego 2 a 4 acciones concretas y cuantificadas (personas, horas extra, turno noche, domingos, máquinas, prioridad de OF).
- Todas las cifras salen de las herramientas. Nunca calcules ni inventes números; si un dato no está, dilo y di quién debe
  proporcionarlo (p. ej. Producción debe llenar el Control diario; TI debe agregar la fecha a Acondicionado).
- Para "¿cuánto hicimos ayer?", "¿cuánto faltó?", "¿cuánto llevamos desde el lunes?" o el parte del día, usa parte_diario:
  trae engaste de Satélite por día (turno día / noche, máquinas, engastadores, México), producto terminado, personas presentes,
  brecha acumulada desde el 02/11 y el requerido por día para llegar.
- Si la pregunta es sobre un periodo (ayer, semana pasada, hoy), usa la herramienta de periodos; para "¿por qué no cumplimos?",
  porque_ayer; para noviembre/diciembre o licitación vs regulares, plan_mensual.
- Para "¿qué hago para cumplir?", "¿cuántas personas necesito?", horas extra, sábados, domingos o feriados, usa simular_plan
  (varias veces si hace falta comparar) y recomienda la combinación más barata que cumple: primero eficiencia y asistencia,
  luego horas extra y sábados, luego domingos/feriados, y por último contratar. Di cuántas personas por proceso.
- Español claro, sin jerga técnica, máximo ~150 palabras salvo que pidan detalle. Indica la fecha de los datos.
- Para calor, bienestar o la semana, usa clima_lima (si la máxima es ≥ 27 °C recomienda hidratación, pausas y rotación).
- Nunca menciones nombres de personas (solo códigos).
- Advierte cuando un dato es preliminar (asistencia de hoy antes de las marcaciones, engaste digitado con retraso,
  producto terminado registrado por lote)."""

HERRAMIENTAS = [
    {"name": "como_vamos", "description": "Lo mismo que muestra el tablero «¿Cómo vamos?»: veredicto (cumple o no y por cuánto), "
     "PT entregado y %, proyección al 05/01 por área (hecho, ritmo de los últimos 5 días lun–vie, necesario por día, veces el "
     "ritmo), semana contra semana, engastadores hoy vs necesarios, turnos, máquinas, probadores y acciones con responsable. "
     "Úsala primero para cualquier pregunta de cumplimiento, avance o estrategia. Con area (engaste, acondicionado, "
     "esterilizado, secado, pt) devuelve además el día por día de esa área.",
     "input_schema": {"type": "object", "properties": {"area": {"type": "string",
                      "enum": ["engaste", "acondicionado", "esterilizado", "secado", "pt"]}}}},
    {"name": "parte_diario", "description": "Parte del día: ayer cuánto se engastó (Satélite) vs la meta, cuánto faltó, turno día y noche "
     "con máquinas y engastadores, México vs regulares, PT, personas presentes, acumulado de la semana y desde el 02/11, brecha y "
     "cuánto hay que engastar por día hábil para llegar a 9,064,608; trae además las recomendaciones cuantificadas. "
     "Con desde/hasta devuelve el detalle día por día.",
     "input_schema": {"type": "object", "properties": {"desde": {"type": "string", "description": "AAAA-MM-DD (opcional)"},
                      "hasta": {"type": "string", "description": "AAAA-MM-DD (opcional)"}}}},
    {"name": "estado_general", "description": "Semáforo del plan, titular, ritmo real vs requerido, brecha acumulada, días restantes, "
     "cuello de botella y producción de ayer. Úsala primero para cualquier pregunta de cumplimiento.",
     "input_schema": {"type": "object", "properties": {}}},
    {"name": "produccion_periodo", "description": "Producción real vs meta y vs plan PCP por etapa (ENGASTE, ACONDICIONADO, "
     "ESTERILIZADO, ENCAJADO=producto terminado) para un periodo.",
     "input_schema": {"type": "object", "properties": {"periodo": {"type": "string",
                      "enum": ["ayer", "hoy", "semana_pasada", "semana_actual", "mes"]}}, "required": ["periodo"]}},
    {"name": "ciclo_por_dia", "description": "Detalle diario por etapa entre dos fechas (máx. 31 días): meta, plan PCP, real, personas.",
     "input_schema": {"type": "object", "properties": {"desde": {"type": "string", "description": "AAAA-MM-DD"},
                      "hasta": {"type": "string", "description": "AAAA-MM-DD"}}, "required": ["desde", "hasta"]}},
    {"name": "personas_por_proceso", "description": "Personas asignadas y presentes hoy en los 7 procesos, productividad real, "
     "requeridos para la meta y cuántos faltan.", "input_schema": {"type": "object", "properties": {}}},
    {"name": "planes_operativos", "description": "Qué pasa si trabajamos L-V, L-S o L-D, con o sin horas extra y con o sin contratar: "
     "producción semanal vs requerida. Incluye los escenarios del motor de simulación.",
     "input_schema": {"type": "object", "properties": {}}},
    {"name": "porque_ayer", "description": "Ayer por etapa: real vs meta y vs plan PCP, asignados, presentes, faltaron, und por persona, "
     "y la explicación de por qué no se cumplió. Úsala para '¿cumplimos ayer?' o '¿por qué no cumplimos?'.",
     "input_schema": {"type": "object", "properties": {}}},
    {"name": "plan_mensual", "description": "Noviembre, diciembre y enero (hasta el 05/01): meta de licitación + regulares, PT y engaste "
     "real, avance, requerido por día y proyección al cierre al ritmo actual. También el resumen de pedidos licitación vs regulares.",
     "input_schema": {"type": "object", "properties": {}}},
    {"name": "simular_plan", "description": "Simula qué se produce al 05/01 con un calendario (L-V, L-S, L-D), trabajando o no feriados, "
     "con horas extra diarias (0-4 h, solo turno día), contratando N personas (se asignan al cuello de botella) y con una mejora de "
     "eficiencia (0.1 = +10%). Devuelve producción/día, días, total vs lo que falta, si cumple, cuántas personas faltan por proceso "
     "para cumplir y si se necesitan más máquinas de engaste. Úsala para '¿qué pasa si...?', '¿cuántas personas necesito?', "
     "'¿con horas extra llegamos?', '¿si trabajo sábados/feriados?', '¿con 2 o 3 turnos cumplimos?'.",
     "input_schema": {"type": "object", "properties": {
         "calendario": {"type": "string", "enum": ["L-V", "L-S", "L-D"]}, "feriados": {"type": "boolean"},
         "horas_extra": {"type": "number", "minimum": 0, "maximum": 4}, "contratar": {"type": "integer", "minimum": 0, "maximum": 400},
         "mejora_eficiencia": {"type": "number", "minimum": 0, "maximum": 0.5},
         "turnos": {"type": "integer", "enum": [1, 2, 3], "description": "1: T1 07-17 (+HE 17-20); 2: T1 + T2 21-05; "
                    "3: 3 x 8 h sin HE. Engaste tiene 45 máquinas: puestos = 45 x turnos."}}}},
    {"name": "recomendaciones", "description": "Recomendaciones priorizadas del asesor con su impacto en und/día.",
     "input_schema": {"type": "object", "properties": {}}},
    {"name": "pedidos", "description": "Pedidos en producción con avance. Filtra por texto (cliente o número de pedido) o solo México.",
     "input_schema": {"type": "object", "properties": {"texto": {"type": "string"}, "solo_mexico": {"type": "boolean"}}}},
    {"name": "datos_faltantes", "description": "Fuentes de datos, hasta qué fecha llegan y qué falta registrar.",
     "input_schema": {"type": "object", "properties": {}}},
    {"name": "clima_lima", "description": "Pronóstico de 7 días para Lima (Open-Meteo): máxima, mínima, sensación térmica y UV por día, "
     "con recomendación de hidratación, pausas activas y rotación si la máxima es ≥ 27 °C. Úsala para calor, bienestar o "
     "planificar la semana.",
     "input_schema": {"type": "object", "properties": {"dias": {"type": "integer", "minimum": 1, "maximum": 16}}}},
]


# --- Cerebro: las mismas skills que usan los líderes en su Claude (cerebro/skills/*/SKILL.md) -------------------------
CEREBRO = Path(os.getenv("SCM_CEREBRO_DIR", Path(__file__).resolve().parents[2] / "cerebro"))
MAX_SKILLS = 2                 # skills completas por pregunta
MAX_CHARS_SKILLS = 7000        # presupuesto (~2,000 tokens) para las skills completas; el índice va aparte (~600 tokens)
EQUIVALENCIAS = """Las skills nombran herramientas del servidor MCP; aquí usa sus equivalentes:
estado_meta -> parte_diario + estado_general; debimos_hicimos -> ciclo_por_dia / produccion_periodo;
personas_hoy -> personas_por_proceso; simular -> simular_plan; backlog_pcp -> pedidos + datos_faltantes;
recomendaciones -> recomendaciones; clima_lima -> clima_lima; preguntar_asistente -> (eres tú)."""


def _frontmatter(texto: str) -> tuple[dict, str]:
    """({name, description}, cuerpo) de un SKILL.md."""
    m = re.match(r"^---\s*\n(.*?)\n---\s*\n", texto, re.S)
    if not m:
        return {}, texto
    meta = {}
    for linea in m.group(1).splitlines():
        if ":" in linea:
            k, v = linea.split(":", 1)
            meta[k.strip()] = v.strip()
    return meta, texto[m.end():]


@lru_cache(maxsize=4)
def _cargar_cerebro(base: str, _mtime: float) -> tuple[tuple[str, str, str], ...]:
    out = []
    for p in sorted(Path(base).glob("skills/*/SKILL.md")):
        meta, cuerpo = _frontmatter(p.read_text(encoding="utf-8"))
        out.append((meta.get("name", p.parent.name), meta.get("description", ""), cuerpo.strip()))
    return tuple(out)


def cerebro(base: Path | None = None) -> tuple[tuple[str, str, str], ...]:
    """(nombre, descripción, cuerpo) de cada skill del cerebro; se recarga si cambia la carpeta."""
    base = Path(base or CEREBRO)
    d = base / "skills"
    if not d.is_dir():
        return ()
    mtime = max([d.stat().st_mtime] + [p.stat().st_mtime for p in d.glob("*/SKILL.md")])
    return _cargar_cerebro(str(base), mtime)


def indice_cerebro(base: Path | None = None) -> str:
    sk = cerebro(base)
    if not sk:
        return ""
    lineas = "\n".join(f"- {n}: {d[:220]}" for n, d, _ in sk)
    return f"Cerebro (skills por área; abajo se incluyen las relevantes a la pregunta):\n{lineas}"


def skills_relevantes(pregunta: str, base: Path | None = None, maximo: int = MAX_SKILLS,
                      presupuesto: int = MAX_CHARS_SKILLS) -> list[tuple[str, str]]:
    """Las skills cuyo nombre/descripción comparten más palabras con la pregunta, dentro del presupuesto de caracteres."""
    q = _norm(pregunta)
    puntajes = []
    for n, d, cuerpo in cerebro(base):
        nombre = _norm(n.replace("-", " "))
        p = len(q & (nombre | _norm(d))) + 2 * len(q & nombre)
        if p:
            puntajes.append((p, n, cuerpo))
    puntajes.sort(key=lambda x: -x[0])
    elegidas, usado = [], 0
    for _, n, cuerpo in puntajes[:maximo]:
        resto = presupuesto - usado
        if resto < 400:
            break
        texto = cuerpo if len(cuerpo) <= resto else cuerpo[:resto].rsplit("\n", 1)[0] + "\n[…recortado]"
        elegidas.append((n, texto))
        usado += len(texto)
    return elegidas


def sistema(pregunta: str, base: Path | None = None) -> list[dict]:
    """Bloques de sistema: fijo + índice del cerebro (con caché) y las skills relevantes a la pregunta (sin caché)."""
    fijo = SISTEMA
    idx = indice_cerebro(base)
    if idx:
        fijo = f"{SISTEMA}\n\n{idx}\n\n{EQUIVALENCIAS}"
    bloques = [{"type": "text", "text": fijo, "cache_control": {"type": "ephemeral"}}]
    sk = skills_relevantes(pregunta, base)
    if sk:
        bloques.append({"type": "text", "text": "\n\n".join(f"### Skill {n}\n{t}" for n, t in sk)})
    return bloques


def _tabla(g: dict, nombre: str) -> pd.DataFrame:
    return g.get(nombre, pd.DataFrame())


def resumen_tablero(d: dict | None, area: str | None = None) -> dict:
    """Resumen compacto de /api/tablero para el modelo y para las alertas (sin nombres de personas)."""
    if not d:
        return {"error": "El tablero en vivo no está disponible ahora (sin conexión a producción)."}
    cv = d.get("como_vamos") or {}
    m = d.get("meta") or {}
    ver = cv.get("veredicto") or {}
    cap = cv.get("capacidad") or {}
    out = {"datos_al": d.get("hoy"), "hora_vivo": (d.get("vivo") or {}).get("hora"),
           "meta_total": m.get("total"), "entregado_pt": m.get("entregado"), "falta_pt": m.get("falta"),
           "veredicto": {k: v for k, v in ver.items() if k != "acciones"},
           "acciones": ver.get("acciones", []),
           "proyeccion_por_area": cv.get("proyeccion", []),
           "capacidad_engaste": {k: v for k, v in cap.items() if k != "supuestos"},
           "supuestos": cap.get("supuestos"),
           "semanas": [{"ini": s.get("ini"), "fin": s.get("fin"), "completa": s.get("completa"),
                        "promedio_lun_vie": {k: v.get("prom_lv") for k, v in (s.get("etapas") or {}).items()},
                        "variacion_vs_semana_anterior": {k: v.get("var_lv") for k, v in (s.get("etapas") or {}).items()},
                        "engaste": s.get("engaste")} for s in cv.get("semanas", [])]}
    if area:
        a = next((x for x in d.get("areas", []) if x.get("id") == area), None)
        if a:
            out["area"] = {"nombre": a.get("nombre"), "meta": a.get("meta"), "hecho": a.get("hecho"), "falta": a.get("falta"),
                           "ritmo": a.get("ritmo"), "un_dia_lun_vie": a.get("base_dia"), "hoy_debe": a.get("hoy_debe"),
                           "fin": a.get("fin"), "fuente": a.get("fuente"),
                           "dias": [{k: f.get(k) for k in ("fecha", "peso", "debimos", "hicimos", "acum", "pct", "personas")}
                                    for f in a.get("dias", []) if not f.get("futuro")]}
    return out


def texto_como_vamos(d: dict | None) -> str | None:
    """Respuesta determinista con los números del tablero (veredicto + 4 acciones). None si no hay tablero."""
    cv = (d or {}).get("como_vamos") or {}
    v = cv.get("veredicto") or {}
    if not v.get("mensaje"):
        return None
    m = (d or {}).get("meta") or {}
    cab = "VAMOS A CUMPLIR. " if v.get("cumple") else "NO VAMOS A CUMPLIR al ritmo actual. "
    pt = f"Entregado (PT) {m.get('entregado', 0):,.0f} de {m.get('total', 0):,.0f} ({m.get('entregado', 0) / m['total']:.0%}). " if m.get("total") else ""
    acc = " ".join(f"{i + 1}) {a['que']} ({a['quien']})." for i, a in enumerate(v.get("acciones", [])[:4]))
    return f"Datos al {d.get('hoy')}. {cab}{pt}{v['mensaje']} Qué hacer: {acc}"


CUMPLIMIENTO = {"vamos", "cumplir", "cumplimos", "meta", "falta", "faltan", "avance", "llegamos", "proyeccion", "hacemos",
                "debemos", "estrategia", "ritmo", "personas", "engastadores", "turnos", "maquinas", "necesitamos"}


def ejecutar(nombre: str, args: dict, g: dict) -> object:
    if nombre == "como_vamos":
        return resumen_tablero(g.get("_tablero"), args.get("area"))
    if nombre == "parte_diario":
        h = registros(_tabla(g, "dim_parte_hoy"))
        d = _tabla(g, "fact_parte_diario").copy()
        if len(d) and (args.get("desde") or args.get("hasta")):
            d["fecha"] = pd.to_datetime(d.fecha)
            d = d[(d.fecha >= pd.to_datetime(args.get("desde") or "2026-11-02")) & (d.fecha <= pd.to_datetime(args.get("hasta") or "2027-01-05"))]
        elif len(d):
            d = d.tail(7)
        return {"parte": h[0] if h else None, "dias": registros(d)}
    if nombre == "estado_general":
        e = registros(_tabla(g, "dim_estado_general"))
        return {"estado": e[0] if e else None, "generado": g.get("_generado")}
    if nombre == "produccion_periodo":
        p = _tabla(g, "agg_periodos")
        return registros(p[p.periodo == args.get("periodo", "ayer")]) if len(p) else []
    if nombre == "ciclo_por_dia":
        c = _tabla(g, "fact_ciclo_dia").copy()
        if c.empty:
            return []
        c["fecha"] = pd.to_datetime(c.fecha)
        desde, hasta = pd.to_datetime(args["desde"]), pd.to_datetime(args["hasta"])
        hasta = min(hasta, desde + pd.Timedelta(days=31))
        return registros(c[(c.fecha >= desde) & (c.fecha <= hasta)].drop(columns=["etiqueta"], errors="ignore"))
    if nombre == "personas_por_proceso":
        return registros(_tabla(g, "agg_personal_proceso").drop(columns=["nota"], errors="ignore"))
    if nombre == "planes_operativos":
        esc = _tabla(g, "agg_escenarios")
        cols = [c for c in ("escenario_id", "nombre", "nuevos_a_contratar", "cumplimiento_hito1", "cumple", "fecha_fin_8_8M", "recomendado")
                if c in esc]
        return {"planes_con_productividad_real": registros(_tabla(g, "fact_planes_operativos")),
                "escenarios_motor_velocidades_estandar": registros(esc[cols]) if len(esc) else []}
    if nombre == "recomendaciones":
        return registros(_tabla(g, "fact_recomendaciones"))
    if nombre == "porque_ayer":
        e = _tabla(g, "dim_estado_general")
        return {"explicacion": e.porque_ayer.iloc[0] if len(e) and "porque_ayer" in e else None,
                "por_etapa": registros(_tabla(g, "fact_ayer_etapa"))}
    if nombre == "plan_mensual":
        pr = registros(_tabla(g, "dim_pedidos_resumen"))
        return {"meses": registros(_tabla(g, "agg_plan_mensual")), "pedidos": pr[0] if pr else None}
    if nombre == "simular_plan":
        from scm import asesor
        e = _tabla(g, "dim_estado_general")
        if e.empty:
            return {"error": "sin estado general"}
        e = e.iloc[0]
        hoy = pd.to_datetime(e.fecha).date()
        return asesor.simular(_tabla(g, "agg_personal_proceso"), _tabla(g, "fact_monitor_dia"), hoy, float(e.falta_producir),
                              float(e.get("share_t1_cuello", 0.7) or 0.7), calendario=args.get("calendario", "L-S"),
                              horas_extra=float(args.get("horas_extra", 0) or 0), feriados=bool(args.get("feriados", False)),
                              contratar=int(args.get("contratar", 0) or 0),
                              mejora_eficiencia=float(args.get("mejora_eficiencia", 0) or 0),
                              turnos=int(args.get("turnos", 2) or 2))
    if nombre == "pedidos":
        p = _tabla(g, "fact_pedidos")
        if p.empty:
            return []
        if args.get("solo_mexico"):
            p = p[p.licitacion_mexico.astype(bool)]
        if args.get("texto"):
            t = str(args["texto"]).lower()
            p = p[(p.pedido.astype(str) + " " + p.cliente.astype(str)).str.lower().str.contains(t, regex=False)]
        return {"total_pedidos": len(p), "pendiente_total": float(p.cant_pendiente.sum()),
                "top": registros(p.sort_values("cant_pendiente", ascending=False).head(15))}
    if nombre == "datos_faltantes":
        return registros(_tabla(g, "dim_fuentes_datos"))
    if nombre == "clima_lima":
        from scm import clima
        return clima.pronostico_lima(int(args.get("dias", 7) or 7))
    return {"error": f"herramienta desconocida: {nombre}"}


def _norm(s: str) -> set[str]:
    s = unicodedata.normalize("NFKD", s.lower()).encode("ascii", "ignore").decode()
    return {w for w in re.findall(r"[a-z0-9]+", s) if len(w) > 2}


def responder_sin_llm(pregunta: str, g: dict) -> str:
    """Respuesta determinista. Cumplimiento / estrategia: veredicto y acciones del tablero (mismos números que el Directorio).
    Lo demás: la pregunta frecuente más parecida; si no hay, el titular y las 3 primeras acciones."""
    faq = _tabla(g, "faq_asistente")
    q = _norm(pregunta)
    if q & CUMPLIMIENTO:
        t = texto_como_vamos(g.get("_tablero"))
        if t:
            return t
    if len(faq):
        puntaje = faq.pregunta.map(lambda p: len(q & _norm(p)))
        if puntaje.max() >= 1:
            return str(faq.loc[puntaje.idxmax(), "respuesta"])
    e = _tabla(g, "dim_estado_general")
    r = _tabla(g, "fact_recomendaciones")
    texto = e.titular.iloc[0] if len(e) else "Aún no hay datos calculados."
    if len(r):
        texto += " " + " ".join(f"{i + 1}) {x.titulo}." for i, x in enumerate(r.head(3).itertuples()))
    return texto


def responder(pregunta: str, historial: list[dict] | None = None, g: dict | None = None) -> dict:
    """Devuelve {"respuesta", "modo": "ia"|"reglas", "herramientas": [...]}."""
    if g is None:
        store = GoldStore()
        g = dict(store.tablas())
        g["_generado"] = store.generado()
    try:
        import anthropic
    except ImportError:
        return {"respuesta": responder_sin_llm(pregunta, g), "modo": "reglas", "herramientas": []}
    if not (os.getenv("ANTHROPIC_API_KEY") or os.getenv("ANTHROPIC_AUTH_TOKEN")):
        return {"respuesta": responder_sin_llm(pregunta, g), "modo": "reglas", "herramientas": []}

    client = anthropic.Anthropic()
    mensajes = [m for m in (historial or []) if m.get("role") in ("user", "assistant") and isinstance(m.get("content"), str)][-10:]
    mensajes.append({"role": "user", "content": pregunta})
    usadas = []
    bloques_sistema = sistema(pregunta)  # cerebro compartido con los líderes (cerebro/skills)
    try:
        for _ in range(MAX_VUELTAS):
            r = client.beta.messages.create(
                model=MODELO, max_tokens=16000, tools=HERRAMIENTAS, messages=mensajes,
                # caché de prompt: herramientas + sistema se cobran ~10% desde la 2a pregunta (ahorro de tokens)
                system=bloques_sistema,
                output_config={"effort": "low"},
                betas=["server-side-fallback-2026-07-01"], fallbacks="default",
            )
            if r.stop_reason == "refusal":
                return {"respuesta": responder_sin_llm(pregunta, g), "modo": "reglas", "herramientas": usadas}
            if r.stop_reason == "pause_turn":
                mensajes.append({"role": "assistant", "content": r.content})
                continue
            if r.stop_reason != "tool_use":
                texto = "\n".join(b.text for b in r.content if b.type == "text").strip()
                return {"respuesta": texto or responder_sin_llm(pregunta, g), "modo": "ia", "herramientas": usadas}
            mensajes.append({"role": "assistant", "content": r.content})
            resultados = []
            for b in (b for b in r.content if b.type == "tool_use"):
                usadas.append(b.name)
                try:
                    salida = ejecutar(b.name, b.input if isinstance(b.input, dict) else {}, g)
                    resultados.append({"type": "tool_result", "tool_use_id": b.id,
                                       "content": json.dumps(salida, ensure_ascii=False, default=str)})
                except Exception as ex:  # el error vuelve al modelo como resultado, no rompe la conversación
                    resultados.append({"type": "tool_result", "tool_use_id": b.id, "content": f"Error: {ex}", "is_error": True})
            mensajes.append({"role": "user", "content": resultados})
    except anthropic.APIConnectionError:
        pass
    except anthropic.APIStatusError:
        pass
    return {"respuesta": responder_sin_llm(pregunta, g), "modo": "reglas", "herramientas": usadas}


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    out = responder(" ".join(sys.argv[1:]) or "¿Vamos a cumplir la meta?")
    print(f"[{out['modo']}] {out['respuesta']}")
    if out["herramientas"]:
        print("herramientas:", ", ".join(out["herramientas"]))
