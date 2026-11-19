"""Alerta diaria de la Meta 05/01 para la Gerencia (texto corto, listo para WhatsApp / Teams / correo).

Sale de los MISMOS números del tablero (tablero.datos -> «¿Cómo vamos?»), con reglas fijas: no usa IA y no lleva nombres de
personas. El envío por WhatsApp (Meta Cloud API, plantilla aprobada) va aparte; aquí solo se arma el mensaje.

Nivel:  VERDE   la proyección de PT al 05/01 llega a la meta
        AMARILLO llega al 85 % o más
        ROJO    menos del 85 %

Uso:  python -m scm.alertas            (calcula el tablero en vivo e imprime la alerta)
API:  GET /api/alerta                  (usa el último cálculo del tablero, máx. 15 min)
"""
from __future__ import annotations

import datetime as dt
import sys

DIAS = ("lun", "mar", "mié", "jue", "vie", "sáb", "dom")


def _f(v) -> str:
    return "—" if v is None else f"{v:,.0f}"


def _p(v) -> str:
    return "—" if v is None else f"{v:.0%}"


def _dm(s) -> str:
    d = dt.date.fromisoformat(str(s)[:10])
    return f"{DIAS[d.weekday()]} {d:%d/%m}"


def _flecha(v) -> str:
    if v is None:
        return ""
    return f" ({'▲' if v >= 0 else '▼'} {abs(v):.0%} vs semana anterior)"


def alerta(d: dict | None) -> dict:
    """{nivel, titulo, lineas, texto, variables}. variables = parámetros de la plantilla de WhatsApp (en orden)."""
    # sin producción en vivo el tablero cae al último Gold (cifras viejas): una alerta nunca sale con esos números
    if not d or not d.get("como_vamos") or not (d.get("vivo") or {}).get("ok", True):
        return {"nivel": "SIN DATOS", "titulo": "Torre de Control: sin datos en vivo",
                "lineas": ["No se pudo leer producción (red o credenciales). Revisar el servidor de la Torre."],
                "texto": "Torre de Control: sin datos en vivo. Revisar el servidor.", "variables": []}
    cv, m = d["como_vamos"], d.get("meta") or {}
    ver, cap = cv.get("veredicto") or {}, cv.get("capacidad") or {}
    pct_pt = ver.get("pct_pt")
    nivel = "VERDE" if ver.get("cumple") else ("AMARILLO" if (pct_pt or 0) >= 0.85 else "ROJO")
    areas = {a["id"]: a for a in d.get("areas", [])}
    eng = areas.get("engaste") or {}
    u = (eng.get("segmentos") or {}).get("total", {}).get("ultimo") or {}
    comp = {c["id"]: c for c in m.get("componentes", [])}
    mx = comp.get("mexico") or {}
    entregado, total = m.get("entregado"), m.get("total")
    lineas = []
    if u:
        turnos = next((f.get("turnos") for f in reversed(cv.get("dias", [])) if f.get("fecha") == u.get("fecha")), None) or {}
        t1, t2 = turnos.get("T1") or {}, turnos.get("T2") or {}
        pers = f" · engastadores día {_f(t1.get('engastadores'))}, noche {_f(t2.get('engastadores'))}" if turnos else ""
        lineas.append(f"Ayer ({_dm(u['fecha'])}): engaste {_f(u.get('hicimos'))} de {_f(u.get('debimos'))} "
                      f"({_p(u.get('pct'))}){pers}.")
    lineas.append(f"PT entregado: {_f(entregado)} de {_f(total)} ({_p(entregado / total if total else None)})"
                  + (f" · México {_f(mx.get('vamos'))} de {_f(mx.get('meta'))} ({_p(mx.get('pct'))})" if mx else "") + ".")
    if ver.get("mensaje"):
        lineas.append(f"Al ritmo actual llegaríamos al {_p(pct_pt)} de la meta de PT; faltarían {_f(ver.get('faltaria_pt'))}.")
    sem = (cv.get("semanas") or [None])[-1] or {}
    e_sem = (sem.get("etapas") or {}).get("engaste") or {}
    if e_sem.get("prom_lv"):
        lineas.append(f"Engaste esta semana: {_f(e_sem['prom_lv'])} por día lun–vie{_flecha(e_sem.get('var_lv'))}; "
                      f"hace falta {_f(cap.get('necesario_dia'))}.")
    if cap.get("engastadores_necesarios"):
        lineas.append(f"Engastadores con producción: {_f(cap.get('engastadores_hoy'))} por día; hacen falta "
                      f"{_f(cap.get('engastadores_necesarios'))}.")
    acc = ver.get("acciones") or []
    if acc:
        lineas.append(f"Acción prioritaria: {acc[0]['que']} ({acc[0]['quien']}).")
    titulo = {"VERDE": "Vamos a cumplir la meta del 05/01", "AMARILLO": "En riesgo la meta del 05/01",
              "ROJO": "NO vamos a cumplir la meta del 05/01"}[nivel]
    icono = {"VERDE": "🟢", "AMARILLO": "🟡", "ROJO": "🔴"}[nivel]
    hora = (d.get("vivo") or {}).get("hora") or _dm(d.get("hoy"))
    texto = f"{icono} Torre de Control · {titulo} (actualizado {hora})\n" + "\n".join(f"• {x}" for x in lineas)
    variables = [_dm(d.get("hoy")), titulo, _p(entregado / total if total else None), _p(pct_pt),
                 _p(mx.get("pct")), acc[0]["que"] if acc else "—"]
    return {"nivel": nivel, "titulo": titulo, "lineas": lineas, "texto": texto, "variables": variables}


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    from scm import tablero
    from scm.store import GoldStore
    gs = GoldStore()
    print(alerta(tablero.datos(gs.tablas(), gs.generado()))["texto"])
