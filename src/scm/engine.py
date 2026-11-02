"""Motor de simulacion del Sistema de Produccion Clase Mundial (proceso cuello de botella: ENGASTE).

Todo es determinista: valor esperado = horas x asistencia x eficiencia / horas-std-por-unidad.
La IA (agente) solo explica estos resultados; no calcula numeros.
"""
from __future__ import annotations

import datetime as dt
import math
from dataclasses import dataclass, field

import pandas as pd

DIAS = {"L-V": 5, "L-S": 6, "L-D": 7}


def _d(x) -> dt.date:
    return pd.to_datetime(x).date()


@dataclass
class Inputs:
    p: dict
    turnos: pd.DataFrame
    escenarios: pd.DataFrame
    feriados: set
    metas: pd.DataFrame
    mix: pd.DataFrame
    tasas: pd.DataFrame
    personal: pd.DataFrame
    curva: list
    prod_real: pd.DataFrame = field(default_factory=pd.DataFrame)

    @classmethod
    def from_tables(cls, t: dict[str, pd.DataFrame]) -> "Inputs":
        p = dict(zip(t["cfg_parametros"].parametro, t["cfg_parametros"].valor))
        return cls(
            p=p, turnos=t["cfg_turnos"], escenarios=t["cfg_escenarios"],
            feriados={_d(x) for x in t["cal_feriados"].fecha},
            metas=t["meta_entregas"], mix=t["mix_licitacion"], tasas=t["tasa_engaste"],
            personal=t["personal"], curva=list(t["curva_aprendizaje"].sort_values("semana").pct_de_eficiencia),
            prod_real=t.get("produccion_real", pd.DataFrame()),
        )

    def horas(self, turno: str) -> float:
        return float(self.turnos.set_index("turno").loc[turno, "horas_efectivas"])


# ---------------------------------------------------------------- tasas
def hh_std_por_unidad(inp: Inputs, entrega: str) -> float:
    """Horas-hombre ESTANDAR por unidad para el mix de una entrega (eficiencia 100%)."""
    mix = inp.mix[inp.mix.entrega.astype(str) == entrega]
    t = mix.merge(inp.tasas, on=["familia", "calibre"], how="left")
    t["seg_por_unidad"] = t["seg_por_unidad"].fillna(t["seg_por_unidad"].median())
    return float((t.unidades * t.seg_por_unidad).sum() / t.unidades.sum() / 3600)


def demanda_horas_std(inp: Inputs) -> pd.DataFrame:
    """Cada meta -> horas estandar requeridas, por fecha limite."""
    hh_normal = 1 / float(inp.p["und_hora_std_normal"])
    rows = []
    for _, m in inp.metas.iterrows():
        f = _d(m.fecha_limite)
        if m.tipo == "NORMAL":
            hh = hh_normal
        else:
            entrega = "1A_2027-01-05" if m.entrega.startswith("1A") else str(f.year)
            hh = hh_std_por_unidad(inp, entrega)
        rows.append((f, m.tipo, m.entrega, float(m.unidades), hh, float(m.unidades) * hh))
    # normales 2027-2028 (parametro) a fin de cada mes
    for anio in (2027, 2028):
        for mes in range(1, 13):
            f = (dt.date(anio + (mes == 12), mes % 12 + 1, 1) - dt.timedelta(days=1))
            u = float(inp.p[f"normal_mensual_{anio}"])
            rows.append((f, "NORMAL", f"Normal {anio}-{mes:02d}", u, hh_normal, u * hh_normal))
    return pd.DataFrame(rows, columns=["fecha_limite", "tipo", "entrega", "unidades", "hh_std_unidad", "hh_std"]).sort_values("fecha_limite")


# ---------------------------------------------------------------- calendario
def laborable(d: dt.date, esc, feriados: set) -> bool:
    if d.weekday() >= DIAS[esc.dias]:
        return False
    if d in feriados and not int(esc.trabaja_feriados):
        return False
    return True


# ---------------------------------------------------------------- plantilla
def engastadores(personal: pd.DataFrame) -> pd.Series:
    """Operadores de maquina de engaste (excluye probadores, lideres y soporte)."""
    rol = personal["rol"] if "rol" in personal else pd.Series("OPERADOR", index=personal.index)
    return (personal.proceso == "ENGASTE") & (rol.fillna("OPERADOR") == "OPERADOR")


def plantilla(inp: Inputs, nuevos: int, esc=None) -> pd.DataFrame:
    """Personal de ENGASTE actual + `nuevos` contratados (se reparten para llenar maquinas por turno)."""
    maq = int(inp.p["maquinas_engaste"])
    asis = float(esc.asistencia) if esc is not None else float(inp.p["asistencia_esperada"])
    if esc is not None and esc.dias == "L-D" and int(inp.p.get("descanso_rotativo", 1)):
        asis *= 6 / 7  # 1 de cada 7 asignados esta de descanso cada dia
    eng = inp.personal[engastadores(inp.personal)].copy()
    eng["fecha_ingreso"] = pd.NaT
    tope = math.ceil(maq / asis)  # asignados por turno que llenan las maquinas con la presencia esperada
    n = {"T1": int((eng.turno == "T1").sum()), "T2": int((eng.turno == "T2").sum())}
    filas = []
    for i in range(nuevos):
        turno = "T1" if n["T1"] <= n["T2"] else "T2"
        if n[turno] >= tope:
            turno = "T2" if turno == "T1" else "T1"
        n[turno] += 1
        filas.append({"cod_persona": f"NUEVO-{i + 1:03d}", "nombre": f"Operario nuevo {i + 1:03d}", "proceso": "ENGASTE",
                      "rol": "OPERADOR", "turno": turno, "tipo": "NUEVO", "fecha_ingreso": pd.Timestamp(inp.p["fecha_ingreso_nuevos"]),
                      "hace_horas_extra": 0, "eficiencia_hist": None})
    eng = pd.concat([eng, pd.DataFrame(filas)], ignore_index=True) if filas else eng
    # quienes hacen HE: primero los de mayor eficiencia historica del T1
    t1 = eng[eng.turno == "T1"].sort_values("eficiencia_hist", ascending=False)
    he = t1.index[: math.ceil(len(t1) * float(inp.p["pct_t1_horas_extra"]))]
    eng["hace_horas_extra"] = 0
    eng.loc[he, "hace_horas_extra"] = 1
    eng = eng.reset_index(drop=True)
    # descanso rotativo (solo aplica cuando la planta trabaja L-D): repartido parejo por turno
    eng["dia_descanso"] = eng.groupby("turno").cumcount() % 7
    return eng


# ---------------------------------------------------------------- simulacion
def simular(inp: Inputs, esc, nuevos: int, hasta: dt.date, detalle_persona=False):
    """Devuelve (serie diaria, detalle persona-dia opcional). Unidades = horas efectivas / hh_std x eficiencia."""
    inicio = _d(inp.p["fecha_inicio"])
    maq = int(inp.p["maquinas_engaste"])
    efic_base = float(esc.eficiencia)
    asis = float(esc.asistencia)
    hh1 = hh_std_por_unidad(inp, "1A_2027-01-05")
    hh_norm = 1 / float(inp.p["und_hora_std_normal"])
    # mezcla de la fase 1: 5.5M licitacion + 3.3M normal -> hh promedio ponderado
    hh_fase1 = (5.5e6 * hh1 + 3.3e6 * hh_norm) / 8.8e6
    gente = plantilla(inp, nuevos, esc)
    media_hist = float(inp.personal.loc[engastadores(inp.personal), "eficiencia_hist"].mean() or efic_base)
    h = {t: inp.horas(t) for t in ("T1", "HE", "T2")}
    rotativo = esc.dias == "L-D" and int(inp.p.get("descanso_rotativo", 1))
    dias, personas = [], []
    d = inicio
    while d <= hasta:
        lab = laborable(d, esc, inp.feriados)
        dom, fer = d.weekday() == 6, d in inp.feriados
        tot_u = tot_h = tot_pag = 0.0
        presentes = {"T1": 0.0, "T2": 0.0}
        for _, g in gente.iterrows():
            activo = pd.isna(g.fecha_ingreso) or d >= g.fecha_ingreso.date()
            if not (lab and activo) or (rotativo and d.weekday() == g.dia_descanso):
                continue
            if g.tipo == "NUEVO":
                sem = (d - g.fecha_ingreso.date()).days // 7
                factor = inp.curva[min(sem, len(inp.curva) - 1)]
            else:
                rel = (g.eficiencia_hist / media_hist) if pd.notna(g.eficiencia_hist) and media_hist else 1.0
                factor = min(max(rel, 0.6), 1.4)
            presentes[g.turno] += asis
            horas = h[g.turno] + (h["HE"] if (int(esc.horas_extra) and g.hace_horas_extra) else 0)
            horas_he = horas - h[g.turno]
            horas_ef = horas * asis
            u = horas_ef * efic_base * factor / hh_fase1
            # con descanso rotativo el domingo es dia normal; sin el, trabajar domingo es trabajar el descanso (+recargo)
            recargo = (float(inp.p["recargo_domingo"]) if dom and not rotativo else 0) + (float(inp.p["recargo_feriado"]) if fer else 0)
            pagadas = asis * (h[g.turno] * (1 + recargo) + horas_he * (1 + float(inp.p["recargo_he"]) + recargo))
            tot_u, tot_h, tot_pag = tot_u + u, tot_h + horas_ef, tot_pag + pagadas
            if detalle_persona:
                personas.append((d, esc.escenario_id, g.cod_persona, g.nombre, g.turno, g.tipo, round(horas_ef, 2), round(factor * efic_base, 3), round(u)))
        # tope de maquinas: presentes por turno <= maquinas (el exceso no produce)
        exceso = sum(max(0.0, presentes[t] - maq) for t in presentes)
        if exceso and (presentes["T1"] + presentes["T2"]):
            tot_u *= 1 - exceso / (presentes["T1"] + presentes["T2"])
        dias.append((d, esc.escenario_id, int(lab), round(presentes["T1"], 1), round(presentes["T2"], 1), round(tot_h, 1), round(tot_u), round(tot_pag, 1)))
        d += dt.timedelta(days=1)
    serie = pd.DataFrame(dias, columns=["fecha", "escenario_id", "laborable", "presentes_t1", "presentes_t2", "horas_efectivas", "unidades", "horas_pagadas"])
    serie["acumulado"] = serie.unidades.cumsum()
    det = pd.DataFrame(personas, columns=["fecha", "escenario_id", "cod_persona", "nombre", "turno", "tipo", "horas_efectivas", "eficiencia", "unidades"]) if detalle_persona else None
    return serie, det


def resolver_escenario(inp: Inputs, esc, meta=8_800_000):
    """Minimo de contrataciones para llegar a `meta` al hito 1. Busqueda binaria (la produccion crece con N)."""
    hito = _d(inp.p["fecha_hito_1"])
    if not int(esc.contratar):
        s, _ = simular(inp, esc, 0, hito)
        return 0, s, s.acumulado.iloc[-1] >= meta
    lo, hi = 0, int(inp.p["max_nuevos"])
    s_hi, _ = simular(inp, esc, hi, hito)
    if s_hi.acumulado.iloc[-1] < meta:
        return hi, s_hi, False
    while lo < hi:
        mid = (lo + hi) // 2
        s, _ = simular(inp, esc, mid, hito)
        if s.acumulado.iloc[-1] >= meta:
            hi = mid
        else:
            lo = mid + 1
    s, _ = simular(inp, esc, lo, hito)
    return lo, s, True


def fecha_fin(serie: pd.DataFrame, meta: float):
    ok = serie[serie.acumulado >= meta]
    return ok.fecha.iloc[0] if len(ok) else None


def requerimiento_anual(inp: Inputs, esc, anio: int) -> dict:
    """Personas presentes promedio en engaste para sostener la demanda de un anio (licitacion + normal)."""
    dem = demanda_horas_std(inp)
    dem = dem[~dem.entrega.astype(str).str.startswith("1A")]  # la 1.a entrega se fabrica antes del 5/1 (hito 1)
    hh = dem[[_d(f).year == anio for f in dem.fecha_limite]].hh_std.sum()
    dias = sum(laborable(dt.date(anio, 1, 1) + dt.timedelta(i), esc, inp.feriados) for i in range(365))
    if esc.dias == "L-D" and int(inp.p.get("descanso_rotativo", 1)):
        dias *= 6 / 7  # cada persona descansa 1 de cada 7 dias
    h_persona = inp.horas("T1") + (inp.horas("HE") * float(inp.p["pct_t1_horas_extra"]) / 2 if int(esc.horas_extra) else 0)
    presentes = hh / float(esc.eficiencia) / (dias * h_persona)
    return {"presentes": presentes, "asignados": presentes / float(esc.asistencia), "dias": dias}


def evaluar(inp: Inputs) -> dict[str, pd.DataFrame]:
    hito = _d(inp.p["fecha_hito_1"])
    meta = 8_800_000
    actuales = int(engastadores(inp.personal).sum())
    resumen, series = [], []
    for _, esc in inp.escenarios[inp.escenarios.activo == 1].iterrows():
        n, serie, ok = resolver_escenario(inp, esc, meta)
        # extender la serie con la misma plantilla para estimar fecha de fin si no llega
        larga, _ = simular(inp, esc, n, hito + dt.timedelta(days=150))
        fin = fecha_fin(larga, meta)
        r27, r28 = requerimiento_anual(inp, esc, 2027), requerimiento_anual(inp, esc, 2028)
        costo = serie.horas_pagadas.sum() + n * float(inp.p["horas_induccion_nuevo"])
        resumen.append({
            "escenario_id": esc.escenario_id, "nombre": esc.nombre, "dias": esc.dias,
            "trabaja_feriados": int(esc.trabaja_feriados), "horas_extra": int(esc.horas_extra),
            "eficiencia": float(esc.eficiencia), "asistencia": float(esc.asistencia),
            "dias_laborables_hito1": int(serie.laborable.sum()),
            "engaste_actuales": actuales, "nuevos_a_contratar": n, "engaste_total": actuales + n,
            "producido_al_hito1": int(serie.acumulado.iloc[-1]), "meta_hito1": meta,
            "cumplimiento_hito1": round(serie.acumulado.iloc[-1] / meta, 3), "cumple": bool(ok),
            "fecha_fin_8_8M": fin, "horas_pagadas_hito1": round(costo),
            "costo_hora_por_millon": round(costo / (serie.acumulado.iloc[-1] / 1e6)),
            "asignados_necesarios_2027": round(r27["asignados"]), "asignados_necesarios_2028": round(r28["asignados"]),
        })
        series.append(serie)
    res = pd.DataFrame(resumen)
    # Un escenario que supone mejoras (eficiencia/asistencia sobre la base) es meta, no recomendacion.
    res["supone_mejora"] = (res.eficiencia > float(inp.p["eficiencia_base"]) + 1e-9) | (res.asistencia > float(inp.p["asistencia_esperada"]) + 1e-9)
    factibles = res[res.cumple & ~res.supone_mejora & (res.nuevos_a_contratar < int(inp.p["max_nuevos"]))]
    rec_id = None
    if len(factibles):
        # entre los que cuestan hasta `tolerancia_costo` sobre el mas barato, el que menos contrata (menor riesgo de reclutamiento)
        tope = factibles.costo_hora_por_millon.min() * (1 + float(inp.p.get("tolerancia_costo", 0.03)))
        rec_id = factibles[factibles.costo_hora_por_millon <= tope].sort_values(["nuevos_a_contratar", "costo_hora_por_millon"]).escenario_id.iloc[0]
    res["recomendado"] = res.escenario_id == rec_id
    return {"agg_escenarios": res, "fact_sim_escenario_dia": pd.concat(series, ignore_index=True), "recomendado": rec_id}


def recomendaciones(inp: Inputs, res: pd.DataFrame, rec_id) -> pd.DataFrame:
    """Texto para comite/dashboard/agente, generado desde los numeros (sin LLM)."""
    out = []
    e0 = res[res.escenario_id == "E0"]
    if len(e0) and not e0.cumple.iloc[0]:
        r = e0.iloc[0]
        out.append(("ALERTA", "Sin contratar no se llega al 5 de enero",
                    f"Con {r.engaste_actuales} engastadores, L-S, se fabrican {r.producido_al_hito1:,.0f} de 8.8M "
                    f"({r.cumplimiento_hito1:.0%}). Fin estimado: {r.fecha_fin_8_8M or 'después de mayo 2027'}."))
    if rec_id:
        r = res[res.escenario_id == rec_id].iloc[0]
        out.append(("RECOMENDACION", f"Escenario recomendado: {r.nombre}",
                    f"Contratar {r.nuevos_a_contratar} engastadores (total {r.engaste_total}) desde {inp.p['fecha_ingreso_nuevos']}. "
                    f"Llega a {r.producido_al_hito1:,.0f} al 5/1 con {r.costo_hora_por_millon:,} horas pagadas/M "
                    f"(dentro del {float(inp.p.get('tolerancia_costo', 0.03)):.0%} del más barato) y es el que menos personas exige contratar. "
                    f"Para sostener 2027 se necesitan ~{r.asignados_necesarios_2027} asignados en engaste."))
    no_llegan = res[~res.cumple & (res.nuevos_a_contratar >= int(inp.p["max_nuevos"]))]
    if len(no_llegan):
        cumplen = res[res.cumple & ~res.supone_mejora]
        out.append(("ALERTA", f"Con {inp.p['maquinas_engaste']} máquinas, {len(no_llegan)} escenarios no llegan aunque se contrate sin límite",
                    f"No llegan: {'; '.join(no_llegan.nombre)}. Las máquinas por turno topan la producción. "
                    f"Sí llegan: {'; '.join(cumplen.nombre) or 'ninguno'} (o agregar máquinas / tercer turno)."))
    for _, r in res[res.supone_mejora & res.cumple].iterrows():
        out.append(("META", f"Si se mejora a {r.eficiencia:.0%} de eficiencia y {r.asistencia:.0%} de asistencia",
                    f"Bastaría contratar {r.nuevos_a_contratar} en lugar de los del escenario recomendado. Cada punto de asistencia vale personal."))
    for _, r in res.sort_values("costo_hora_por_millon").iterrows():
        if r.escenario_id in ("E0", rec_id) or r.supone_mejora:
            continue
        estado = "cumple" if r.cumple else "NO cumple"
        out.append(("ESCENARIO", r.nombre,
                    f"{estado}: +{r.nuevos_a_contratar} personas, {r.dias_laborables_hito1} días laborables, "
                    f"{r.costo_hora_por_millon:,} horas pagadas/M, fin {r.fecha_fin_8_8M}."))
    supuestos = inp.tasas[inp.tasas.fuente.str.contains("SUPUESTO")]
    if len(supuestos):
        out.append(("DATO", "Tasas de engaste supuestas",
                    f"{len(supuestos)} calibres sin registros ({', '.join(supuestos.familia + ' ' + supuestos.calibre.astype(str))}). "
                    "Ingeniería debe confirmar la velocidad."))
    out.append(("DATO", "Confirmar con RRHH", "Recargos de HE, domingo y feriado, y el refrigerio del T2 (19:00-05:00)."))
    out.append(("RIESGO", "Horas extra vs. segundo turno",
                "La HE del T1 (17:00-20:00) se cruza 1 h con el T2 (19:00): si el T2 llena las 45 máquinas, esa hora no tiene máquina."))
    return pd.DataFrame(out, columns=["tipo", "titulo", "detalle"])
