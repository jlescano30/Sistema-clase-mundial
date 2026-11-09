"""Lee data/input/inputs_scm.xlsx -> calcula escenarios -> escribe data/gold/gold_scm.xlsx (lo que lee el dashboard).

Uso: python -m scm.run [--inputs ruta] [--out ruta]
"""
from __future__ import annotations

import argparse
import datetime as dt
import warnings
from pathlib import Path

import pandas as pd

from scm import asesor, capacidad, ciclo, engine, mapping, monitor, parte, semana, simulacion
from scm.excel import read_tables, write_tables

ROOT = Path(__file__).resolve().parents[2]
warnings.filterwarnings("ignore", category=FutureWarning)


def avance_real(prod: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Produccion real (columnas del BD de Power BI / DS_Engaste) -> persona-dia y dia."""
    cols = ["fecha", "cod_persona", "persona", "actividad", "unidades", "merma", "esperada", "horas", "eficiencia"]
    if prod is None or prod.empty:
        return pd.DataFrame(columns=cols), pd.DataFrame(columns=["fecha", "unidades", "merma", "eficiencia"])
    p = prod.copy()
    p["fecha"] = pd.to_datetime(p.Fecha).dt.date
    g = p.groupby(["fecha", "CodPersona", "Persona", "Actividad"]).agg(
        unidades=("Cantidad", "sum"), merma=("Merma", "sum"), esperada=("CantidadEsperada", "sum"),
        segundos=("TiempoSegundos", "sum")).reset_index()
    g["horas"] = g.segundos / 3600
    g["eficiencia"] = (g.unidades / g.esperada).round(3)
    g = g.rename(columns={"CodPersona": "cod_persona", "Persona": "persona", "Actividad": "actividad"})[cols]
    dia = g.groupby("fecha").agg(unidades=("unidades", "sum"), merma=("merma", "sum"), esperada=("esperada", "sum")).reset_index()
    dia["eficiencia"] = (dia.unidades / dia.esperada).round(3)
    # máquinas de engaste en uso y engastadores por día y turno (T2 = inicio 19:00-05:59)
    if "Maquina" in p:
        p = p[p.Actividad.astype(str).str.upper().eq("ENGASTE")].copy()
        hora = pd.to_datetime(p.get("HoraInicioProceso"), errors="coerce").dt.hour
        p["turno"] = ((hora >= 19) | (hora < 6)).map({True: "T2", False: "T1"})
        m = p.groupby("fecha").agg(maquinas=("Maquina", "nunique"), engastadores=("CodPersona", "nunique")).reset_index()
        for t_ in ("T1", "T2"):
            mt = p[p.turno == t_].groupby("fecha").Maquina.nunique().rename(f"maquinas_{t_.lower()}")
            m = m.merge(mt, on="fecha", how="left")
        dia = dia.merge(m, on="fecha", how="left")
    return g, dia.drop(columns="esperada")


def sensibilidad_maquinas(inp, escenario_id: str, maquinas=(25, 30, 35, 40, 45, 50)) -> pd.DataFrame:
    """Producción máxima al hito 1 por número de máquinas operativas (contratando hasta el tope)."""
    hito = engine._d(inp.p["fecha_hito_1"])
    esc = inp.escenarios.set_index("escenario_id").loc[escenario_id].copy()
    esc["escenario_id"] = escenario_id
    original, filas = inp.p["maquinas_engaste"], []
    for m in maquinas:
        inp.p["maquinas_engaste"] = m
        s, _ = engine.simular(inp, esc, int(inp.p["max_nuevos"]), hito)
        filas.append((escenario_id, m, int(s.acumulado.iloc[-1]), bool(s.acumulado.iloc[-1] >= 8_800_000)))
    inp.p["maquinas_engaste"] = original
    return pd.DataFrame(filas, columns=["escenario_id", "maquinas", "max_producible", "llega_con_tope_contratacion"])


def seguimiento(t: dict, inp) -> dict[str, pd.DataFrame]:
    """Tablas de monitoreo diario (personas, plan PCP, real ERP) + alertas por reglas."""
    def vacio(*c):
        return pd.DataFrame(columns=list(c))

    hc = t.get("headcount_dia", vacio("fecha", "proceso_scm", "turno", "rol", "asignados", "presentes", "injustificados", "vacaciones"))
    plan = t.get("plan_pcp_dia", vacio("fecha", "concepto", "tipo", "valor"))
    real = t.get("real_operacion_dia", vacio("fecha", "operacion", "orden_fabricacion", "codsut", "familia", "subfamilia", "calibre", "cantidad"))
    lotes = t.get("lotes_pcp", vacio("orden_fabricacion"))
    for df in (hc, plan, real):
        if len(df):
            df["fecha"] = pd.to_datetime(df.fecha).dt.date

    real_dia = real.groupby(["fecha", "operacion"], as_index=False).cantidad.sum() if len(real) else vacio("fecha", "operacion", "cantidad")
    # cumplimiento de engaste: plan PCP (Total Programado) vs ingresos reales de ENGASTE
    piv = plan.pivot_table(index="fecha", columns="tipo", values="valor", aggfunc="sum") if len(plan) else pd.DataFrame()
    eng = real_dia[real_dia.operacion == "ENGASTE"].set_index("fecha").cantidad if len(real_dia) else pd.Series(dtype=float)
    cump = pd.DataFrame({"plan_engaste": piv.get("total"), "horas_programadas": piv.get("horas_programa"),
                         "horas_instaladas": piv.get("horas_instaladas"), "maquinas_programadas": piv.get("maquinas")}) if len(piv) else pd.DataFrame()
    if len(cump):
        cump["real_engaste"] = eng.reindex(cump.index)
        cump["pct_cumplimiento"] = (cump.real_engaste / cump.plan_engaste).where(cump.plan_engaste > 0)
        cump["pct_carga_instalada"] = (cump.horas_programadas / cump.horas_instaladas).where(cump.horas_instaladas > 0)
        cump = cump.reset_index(names="fecha")
    else:
        cump = vacio("fecha", "plan_engaste", "real_engaste", "pct_cumplimiento", "horas_programadas", "horas_instaladas", "pct_carga_instalada", "maquinas_programadas")

    alertas = []
    if len(hc):
        ult = hc[hc.fecha == hc.fecha.max()]
        for p in mapping.PROCESOS:
            if ult[(ult.proceso_scm == p)].asignados.sum() == 0:
                alertas.append(("ALERTA", f"Nadie asignado a {mapping.ETIQUETAS[p].lower()}",
                                f"El {ult.fecha.iloc[0]} no hay personas en {p} según SatelliteCore. Confirmar si existe el centro de costo o si lo hace otro proceso."))
        e = ult[(ult.proceso_scm == "ENGASTE") & (ult.rol == "OPERADOR")]
        if len(e) and e.presentes.notna().any():
            asg, pres = int(e.asignados.sum()), int(e.presentes.sum())
            alertas.append(("ALERTA" if pres / max(asg, 1) < 0.85 else "DATO", f"Engaste: {pres} de {asg} engastadores presentes ({pres / max(asg, 1):.0%})",
                            f"Faltaron {asg - pres} el {ult.fecha.iloc[0]}. Cada engastador ausente son ~{int(9 * 0.64 * 397):,} suturas/día."))
    if len(cump.dropna(subset=["pct_carga_instalada"])):
        c = cump.dropna(subset=["pct_carga_instalada"])
        c = c[c.plan_engaste > 0]
        if len(c) and c.pct_carga_instalada.mean() > 1.05:
            alertas.append(("ALERTA", f"El PCP programa {c.pct_carga_instalada.mean():.0%} de la capacidad instalada de engaste",
                            f"Promedio {c.horas_programadas.mean():.0f} h programadas vs {c.horas_instaladas.mean():.0f} h instaladas "
                            f"({c.maquinas_programadas.mean():.0f} máquinas). El programa no es alcanzable sin más máquinas/turnos."))
    cr = cump.dropna(subset=["pct_cumplimiento"])
    if len(cr):
        u = cr.iloc[-1]
        alertas.append(("ALERTA" if u.pct_cumplimiento < 0.9 else "DATO", f"Cumplimiento engaste {u.fecha}: {u.pct_cumplimiento:.0%}",
                        f"Real {u.real_engaste:,.0f} vs programado {u.plan_engaste:,.0f}."))
    if len(real_dia):
        r = real_dia[real_dia.operacion == "ENGASTE"]
        r = r[r.fecha >= r.fecha.max() - pd.Timedelta(days=13)]
        if len(r):
            alertas.append(("DATO", f"Engaste real últimos 14 días: {r.cantidad.sum() / max(len(r), 1):,.0f} por día laborado",
                            f"La 1.ª entrega exige ~{8_800_000 / 64:,.0f}/día calendario (8.8 M en 64 días)."))
    lotes_mx = lotes[lotes.get("licitacion_mexico", pd.Series(False, index=lotes.index)).fillna(False).astype(bool)] if len(lotes) else lotes
    return {"fact_headcount_proceso_turno": hc, "fact_plan_engaste_dia": plan, "fact_real_operacion_dia": real_dia,
            "agg_cumplimiento_engaste_dia": cump, "fact_lotes_mexico": lotes_mx,
            "alertas": pd.DataFrame(alertas, columns=["tipo", "titulo", "detalle"])}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--inputs", default=str(ROOT / "data" / "input" / "inputs_scm.xlsx"))
    ap.add_argument("--out", default=str(ROOT / "data" / "gold" / "gold_scm.xlsx"))
    ap.add_argument("--hoy", help="fecha de corte AAAA-MM-DD (por defecto, hoy)")
    a = ap.parse_args()

    t = read_tables(Path(a.inputs))
    inp = engine.Inputs.from_tables(t)
    ev = engine.evaluar(inp)
    res, rec = ev["agg_escenarios"], ev["recomendado"]
    hito = engine._d(inp.p["fecha_hito_1"])

    # detalle persona-dia del escenario recomendado y del plan propuesto (E6)
    detalles = []
    for eid in dict.fromkeys([rec, "E6"]):
        if eid is None or eid not in set(res.escenario_id):
            continue
        esc = inp.escenarios.set_index("escenario_id").loc[eid]
        esc["escenario_id"] = eid
        n = int(res.set_index("escenario_id").loc[eid, "nuevos_a_contratar"])
        _, det = engine.simular(inp, esc, n, hito, detalle_persona=True)
        detalles.append(det)
    persona_dia = pd.concat(detalles, ignore_index=True)

    n_rec = int(res.set_index("escenario_id").loc[rec, "nuevos_a_contratar"]) if rec else 0
    esc_rec = inp.escenarios.set_index("escenario_id").loc[rec] if rec else None
    dim_persona = engine.plantilla(inp, n_rec, esc_rec)
    otros = inp.personal[~engine.engastadores(inp.personal)]
    dim_persona = pd.concat([dim_persona, otros], ignore_index=True)

    demanda = engine.demanda_horas_std(inp)
    real_pd, real_dia = avance_real(t.get("produccion_real"))
    meta = pd.DataFrame([("meta_hito1", monitor.META_TOTAL), ("fecha_hito1", str(hito)), ("generado", dt.datetime.now().strftime("%Y-%m-%d %H:%M")),
                         ("escenario_recomendado", rec or "NINGUNO"), ("maquinas_engaste", inp.p["maquinas_engaste"]),
                         ("fecha_inicio", str(engine._d(inp.p["fecha_inicio"])))], columns=["clave", "valor"])

    seg = seguimiento(t, inp)
    sens = sensibilidad_maquinas(inp, rec or "E6")
    alerta_maq = sens[~sens.llega_con_tope_contratacion]
    if len(alerta_maq):
        seg["alertas"] = pd.concat([seg["alertas"], pd.DataFrame([(
            "ALERTA", f"Con {int(alerta_maq.maquinas.max())} máquinas o menos no se llega al 5/1",
            f"Escenario {rec}: con {int(alerta_maq.maquinas.max())} máquinas el máximo es {alerta_maq.max_producible.iloc[-1]:,.0f} "
            f"aunque se contrate sin límite. El PCP programa {inp.p.get('maquinas_pcp', 25)} máquinas/día: confirmar cuántas están operativas.")],
            columns=["tipo", "titulo", "detalle"])], ignore_index=True)
    recs = pd.concat([seg.pop("alertas"), engine.recomendaciones(inp, res, rec)], ignore_index=True)

    out = Path(a.out)
    gold = {
        "meta": meta, "agg_escenarios": res, "recomendaciones": recs,
        "fact_sim_escenario_dia": ev["fact_sim_escenario_dia"], "fact_sim_persona_dia": persona_dia,
        "dim_persona": dim_persona,
        "fact_demanda": demanda, "fact_real_persona_dia": real_pd, "fact_real_dia": real_dia,
        "dim_tasa_engaste": inp.tasas, "dim_proceso_scm": mapping.tabla_reglas(), "agg_sensibilidad_maquinas": sens, **seg, **monitor.construir(t),
    }
    hoy = engine._d(a.hoy) if a.hoy else dt.date.today()
    if "agg_personal_proceso" in gold:  # torre de control: ciclo de vida + asesor
        gold.update(ciclo.construir(t, hoy))
        if "plan_pcp_of" in t:
            gold["plan_pcp_of"] = t["plan_pcp_of"]
        if "mix_licitacion" in t:
            gold["dim_licitacion_mix"] = t["mix_licitacion"]
        if "reales_validados" in t:
            gold["dim_reales_validados"] = t["reales_validados"]
        if "archivos_entrada" in t:
            gold["dim_archivos_entrada"] = t["archivos_entrada"]
        gold.update(asesor.evaluar(gold, hoy))
        gold.update(semana.construir(t, gold, hoy))  # avance desde el lunes: programado PCP vs real por segmento
        gold.update(capacidad.construir(t, hoy))  # engaste por turno día/noche + programa PCP del mes
        gold.update(parte.construir(gold, hoy))  # parte diario del agente: hicimos / faltó / qué hacer (meta 9,064,608)
        gold.update(simulacion.construir(gold, hoy))  # simulación diaria 02/11–05/01 (actual, plan Excel, 3 turnos)
        if "dim_parte_hoy" in gold and "faq_asistente" in gold:  # la respuesta sirve también sin IA
            ph = gold["dim_parte_hoy"].iloc[0]
            faq = gold["faq_asistente"]
            nuevo = {c: None for c in faq.columns}
            nuevo.update({faq.columns[0]: "¿Cuánto hicimos ayer, cuánto faltó y qué hacemos?",
                          faq.columns[1]: ph.mensaje + "\n" + ph.recomendaciones})
            gold["faq_asistente"] = pd.concat([pd.DataFrame([nuevo]), faq], ignore_index=True)
    write_tables(out, gold)
    print(f"OK {out}")
    print(res[["escenario_id", "nombre", "nuevos_a_contratar", "producido_al_hito1", "cumple", "fecha_fin_8_8M",
               "costo_hora_por_millon", "asignados_necesarios_2027", "recomendado"]].to_string(index=False))


if __name__ == "__main__":
    main()
