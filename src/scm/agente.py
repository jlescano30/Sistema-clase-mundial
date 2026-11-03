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

import pandas as pd

from scm.store import GoldStore, registros

MODELO = os.getenv("SCM_MODELO_IA", "claude-opus-5-5")
MAX_VUELTAS = 8

SISTEMA = """Eres el asistente de la Torre de Control de Producción de Unilene (suturas). Respondes a la Gerencia General y a
jefes de planta sobre la licitación México (1.ª entrega 5.5 M de suturas al 05/01/2027) y los pedidos regulares.

Cómo respondes:
- Primero la conclusión en una frase: si cumplimos o no la meta (del día, de la semana o del hito) y por cuánto.
- Luego 2 a 4 acciones concretas y cuantificadas (personas, horas extra, turno noche, domingos, máquinas, prioridad de OF).
- Todas las cifras salen de las herramientas. Nunca calcules ni inventes números; si un dato no está, dilo y di quién debe
  proporcionarlo (p. ej. Producción debe llenar el Control diario; TI debe agregar la fecha a Acondicionado).
- Si la pregunta es sobre un periodo (ayer, semana pasada, hoy), usa la herramienta de periodos.
- Español claro, sin jerga técnica, máximo ~150 palabras salvo que pidan detalle. Indica la fecha de los datos.
- Advierte cuando un dato es preliminar (asistencia de hoy antes de las marcaciones, engaste digitado con retraso,
  producto terminado registrado por lote)."""

HERRAMIENTAS = [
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
    {"name": "recomendaciones", "description": "Recomendaciones priorizadas del asesor con su impacto en und/día.",
     "input_schema": {"type": "object", "properties": {}}},
    {"name": "pedidos", "description": "Pedidos en producción con avance. Filtra por texto (cliente o número de pedido) o solo México.",
     "input_schema": {"type": "object", "properties": {"texto": {"type": "string"}, "solo_mexico": {"type": "boolean"}}}},
    {"name": "datos_faltantes", "description": "Fuentes de datos, hasta qué fecha llegan y qué falta registrar.",
     "input_schema": {"type": "object", "properties": {}}},
]


def _tabla(g: dict, nombre: str) -> pd.DataFrame:
    return g.get(nombre, pd.DataFrame())


def ejecutar(nombre: str, args: dict, g: dict) -> object:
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
    return {"error": f"herramienta desconocida: {nombre}"}


def _norm(s: str) -> set[str]:
    s = unicodedata.normalize("NFKD", s.lower()).encode("ascii", "ignore").decode()
    return {w for w in re.findall(r"[a-z0-9]+", s) if len(w) > 2}


def responder_sin_llm(pregunta: str, g: dict) -> str:
    """Respuesta determinista: la pregunta frecuente más parecida; si no hay, el titular y las 3 primeras acciones."""
    faq = _tabla(g, "faq_asistente")
    q = _norm(pregunta)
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
    try:
        for _ in range(MAX_VUELTAS):
            r = client.beta.messages.create(
                model=MODELO, max_tokens=16000, system=SISTEMA, tools=HERRAMIENTAS, messages=mensajes,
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
