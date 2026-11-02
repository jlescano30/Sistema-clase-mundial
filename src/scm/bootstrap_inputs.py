"""Genera data/input/inputs_scm.xlsx (el Excel de inputs que planta actualiza) a partir de las fuentes actuales.

Uso:
    python -m scm.bootstrap_inputs --cuadro "<ruta cuadro_margenes_mexico ok.xlsx>" \
        --asignacion "<ruta ReporteAsignacion.xlsx>" --eficiencia "<ruta EFICIENCIA CORREGIDA.xlsx>"

Se corre UNA vez (o cuando cambie la estructura). Despues el Excel se mantiene a mano o por ingesta.
"""
from __future__ import annotations

import argparse
import datetime as dt
import re
import unicodedata
from pathlib import Path

import openpyxl
import pandas as pd

from scm.excel import write_tables

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "data" / "input" / "inputs_scm.xlsx"

FAMILIA_PREFIJO = {"Nylon": ["NM", "NN"], "Ácido poliglicólico": ["AP"], "Poliglecaprone": ["PG"],
                   "Polipropileno": ["PP"], "Poliéster": ["PL", "PF"]}
SEG_MICRO = 34.29  # seg/unidad de microcirugia observado (PP 6-0); se usa para 7-0 / 10-0 sin registros

FERIADOS_PE = [
    ("2026-12-08", "Inmaculada Concepción"), ("2026-12-09", "Batalla de Ayacucho"), ("2026-12-25", "Navidad"),
    ("2027-01-01", "Año Nuevo"), ("2027-03-25", "Jueves Santo"), ("2027-03-26", "Viernes Santo"),
    ("2027-05-01", "Día del Trabajo"), ("2027-06-07", "Batalla de Arica"), ("2027-06-29", "San Pedro y San Pablo"),
    ("2027-07-23", "Día de la Fuerza Aérea"), ("2027-07-28", "Fiestas Patrias"), ("2027-07-29", "Fiestas Patrias"),
    ("2027-08-06", "Batalla de Junín"), ("2027-08-30", "Santa Rosa de Lima"), ("2027-10-08", "Combate de Angamos"),
    ("2027-11-01", "Todos los Santos"), ("2027-12-08", "Inmaculada Concepción"), ("2027-12-09", "Batalla de Ayacucho"),
    ("2027-12-25", "Navidad"), ("2028-01-01", "Año Nuevo"),
]


def calibre_a_codigo(cal: str) -> str:
    """'2-0' -> '020', '10-0' -> '100', '0' -> '010', '1' -> '001', '2' -> '002' (convencion del codsut)."""
    cal = str(cal).strip()
    if cal.endswith("-0"):
        return f"{int(cal[:-2]):02d}0"
    return {"0": "010", "1": "001", "2": "002"}.get(cal, cal)


def normalizar(nombre: str) -> list[str]:
    s = unicodedata.normalize("NFKD", str(nombre)).encode("ascii", "ignore").decode()
    return re.sub(r"[^A-Z ]", "", s.upper()).split()


def leer_pivot(ws, fila_cal: int, filas: range, col_ini=5, col_fin=15):
    calibres = [ws.cell(fila_cal, c).value for c in range(col_ini, col_fin)]
    out, marca = [], None
    for r in filas:
        marca = ws.cell(r, 1).value or marca
        fam = ws.cell(r, 2).value
        for i, c in enumerate(range(col_ini, col_fin)):
            v = ws.cell(r, c).value
            if v:
                out.append((marca, fam, str(calibres[i]), float(v)))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cuadro", required=True)
    ap.add_argument("--asignacion", required=True)
    ap.add_argument("--eficiencia", required=True)
    a = ap.parse_args()

    wb = openpyxl.load_workbook(a.cuadro, data_only=True)
    ws = wb["Diseño vista general"]

    # ---- mix por entrega (totales por familia x calibre)
    mix = [("1A_2027-01-05", *x) for x in leer_pivot(ws, 18, range(19, 24))]
    total_adj = leer_pivot(ws, 4, range(5, 10))
    p1 = {(m, f, c): u for _, m, f, c, u in mix}
    # 2027 y 2028: se reparte el pendiente por familia segun el % de cada calibre en el total adjudicado
    fam_tot = {}
    for m, f, c, u in total_adj:
        fam_tot[f] = fam_tot.get(f, 0) + u
    pend = {"2027": {}, "2028": {}}
    for r in range(32, 37):
        pend["2027"][ws.cell(r, 2).value] = float(ws.cell(r, 4).value or 0)
    for r in range(45, 50):
        pend["2028"][ws.cell(r, 2).value] = float(ws.cell(r, 4).value or 0)
    for anio, fams in pend.items():
        for m, f, c, u in total_adj:
            if fams.get(f):
                mix.append((f"{anio}", m, f, c, round(fams[f] * u / fam_tot[f], 1)))
    mix_df = pd.DataFrame(mix, columns=["entrega", "marca", "familia", "calibre", "unidades"])

    # ---- metas mensuales (licitacion segun la hoja; normales: nov/dic del Excel, luego parametro)
    meses_2027 = [ws.cell(31, c).value for c in range(6, 18)]
    metas = [("2027-01-05", "LICITACION", "1A entrega", 5_500_000, "Diseño vista general O24 (Q25: dato por actualizar)"),
             ("2026-11-30", "NORMAL", "Clientes regulares nov", 1_600_000, "Diseño vista general B63"),
             ("2026-12-31", "NORMAL", "Clientes regulares dic", 1_700_000, "Diseño vista general B64")]
    fin_mes = lambda y, m: (dt.date(y + (m == 12), m % 12 + 1, 1) - dt.timedelta(days=1)).isoformat()
    for i, c in enumerate(range(6, 18)):
        metas.append((fin_mes(2027, i + 1), "LICITACION", f"2027 {meses_2027[i]}", round(float(ws.cell(37, c).value)), "Diseño vista general fila 37"))
    for i, c in enumerate(range(6, 18)):
        metas.append((fin_mes(2028, i + 1), "LICITACION", f"2028 mes {i + 1}", round(float(ws.cell(50, c).value)), "Diseño vista general fila 50"))
    metas_df = pd.DataFrame(metas, columns=["fecha_limite", "tipo", "entrega", "unidades", "fuente"])

    # ---- tasas de engaste (registros reales de engaste 1-7 oct 2026)
    ef = pd.read_excel(a.eficiencia)
    ef["fam"] = ef["codsut"].str[:2]
    ef["cal"] = ef["codsut"].str[2:5]
    ef["h"] = ef["Tiempo (min)"] / 60
    tasas = []
    for fam, prefijos in FAMILIA_PREFIJO.items():
        sub = ef[ef.fam.isin(prefijos)]
        calibres = sorted({c for _, f, c, _ in total_adj if f == fam}, key=calibre_a_codigo)
        for cal in calibres:
            s = sub[sub.cal == calibre_a_codigo(cal)]
            s_cal = ef[ef.cal == calibre_a_codigo(cal)]  # mismo calibre en cualquier familia
            if len(s) >= 1:
                seg, fuente, n = float(s.Velocidad.median()), "Registros engaste 1-7 oct (familia+calibre)", len(s)
                efic = float(s.Cantidad.sum() / s["Cantidad esperada"].sum())
            elif cal in ("7-0", "10-0", "6-0"):
                seg, fuente, n = SEG_MICRO, "SUPUESTO microcirugia (PP 6-0): CONFIRMAR con Ingenieria", 0
                efic = None
            elif len(s_cal) >= 3:
                seg, fuente, n = float(s_cal.Velocidad.median()), "Mismo calibre en otras familias: CONFIRMAR", len(s_cal)
                efic = float(s_cal.Cantidad.sum() / s_cal["Cantidad esperada"].sum())
            elif len(sub):
                seg, fuente, n = float(sub.Velocidad.median()), "Mediana de la familia (sin registros del calibre)", len(sub)
                efic = float(sub.Cantidad.sum() / sub["Cantidad esperada"].sum())
            else:
                seg, fuente, n, efic = 8.0, "SUPUESTO sin registros: CONFIRMAR", 0, None
            tasas.append((fam, cal, round(seg, 2), round(3600 / seg, 1), None if efic is None else round(min(efic, 1.2), 3), n, fuente))
    tasas_df = pd.DataFrame(tasas, columns=["familia", "calibre", "seg_por_unidad", "und_hora_std", "eficiencia_hist", "n_registros", "fuente"])
    und_h_std_normal = float(ef["Cantidad esperada"].sum() / ef.h.sum())

    # ---- eficiencia individual historica (por nombre normalizado; se reemplaza por CodPersona cuando venga del Lakehouse)
    ef["key"] = ef.Engastador.map(lambda n: " ".join(sorted(normalizar(n))))
    ind = ef.groupby("key").agg(cant=("Cantidad", "sum"), esp=("Cantidad esperada", "sum"))
    ind["efic"] = (ind.cant / ind.esp).clip(0.2, 1.3)

    # ---- personal (asignacion del dia, sin datos sensibles)
    asg = pd.read_excel(a.asignacion, sheet_name="Reporte Asignacion Personal", header=2)
    lst = pd.read_excel(a.asignacion, sheet_name="Reporte listado Personal", header=2)
    asg = asg[asg["AREA"].astype(str).str.contains("SUTURAS|ROTULADO|ETO")]
    asg = asg.merge(lst[["Cod. Persona", "Horario"]].drop_duplicates("Cod. Persona"), left_on="CODIGO", right_on="Cod. Persona", how="left")
    proc_map = {"SUTURAS - ENGASTE": "ENGASTE", "SUTURAS - ENROLLADO": "ENROLLADO_ENSOBRADO", "PLANTA - ROTULADO": "ETIQUETADO",
                "SUTURAS - SECADO": "SELLADO", "PLANTA ETO": "ESTERILIZADO", "SUTURAS - ENCAJADO": "ENCAJADO",
                "SUTURAS - ADM": "ADM", "SUTURAS - SOPORTE": "SOPORTE"}
    personal = pd.DataFrame({
        "cod_persona": asg["CODIGO"].astype(str),
        "nombre": asg["NOMBRE DEL TRABAJADOR"].astype(str).str.strip(),
        "proceso": asg["CENTRO DE PROCESO"].map(proc_map).fillna(asg["CENTRO DE PROCESO"]),
        "turno": asg["Horario"].astype(str).str.startswith("18").map({True: "T2", False: "T1"}),
        "tipo": "ACTUAL",
        "fecha_ingreso": None,
        "hace_horas_extra": 0,
    })
    personal["eficiencia_hist"] = personal.nombre.map(lambda n: ind.efic.get(" ".join(sorted(normalizar(n))))).round(3)

    # ---- tablas de configuracion
    parametros = pd.DataFrame([
        ("fecha_inicio", "2026-11-03", "Primer día de simulación"),
        ("fecha_hito_1", "2027-01-05", "Fecha de la 1.ª entrega"),
        ("maquinas_engaste", 45, "Máquinas de engaste operativas"),
        ("asistencia_esperada", 0.80, "Hoy engaste 62% (02/11). Meta 90%"),
        ("eficiencia_base", 0.64, "Eficiencia ponderada real de engaste, 1-7 oct (Σcant/Σesperada)"),
        ("und_hora_std_normal", round(und_h_std_normal, 1), "Velocidad estándar media de la producción normal (registros oct)"),
        ("normal_mensual_2027", 1_650_000, "Producción normal mensual desde 2027: CONFIRMAR con Planeamiento"),
        ("normal_mensual_2028", 1_650_000, "CONFIRMAR"),
        ("fecha_ingreso_nuevos", "2026-11-10", "Día en que empiezan los operarios contratados"),
        ("pct_t1_horas_extra", 0.30, "Proporción del T1 que hace horas extra 17:00-20:00 cuando el escenario las activa"),
        ("recargo_he", 0.283, "Recargo promedio HE: 2 h al 25% + 1 h al 35% (DL 854): CONFIRMAR RRHH"),
        ("descanso_rotativo", 1, "1 = en L-D cada persona descansa 1 día rotativo (planta opera 7 días). 0 = todos trabajan 7 días con recargo"),
        ("recargo_domingo", 1.0, "Trabajo en día de descanso sin sustitución: +100% (solo si descanso_rotativo = 0): CONFIRMAR RRHH"),
        ("recargo_feriado", 1.0, "Trabajo en feriado: +100%: CONFIRMAR RRHH"),
        ("horas_induccion_nuevo", 40, "Horas pagadas de inducción por cada nuevo (costo de contratación)"),
        ("max_nuevos", 200, "Tope de búsqueda de contrataciones"),
        ("tolerancia_costo", 0.03, "Si dos escenarios difieren menos de esto en costo, se recomienda el que contrata menos"),
    ], columns=["parametro", "valor", "nota"])
    turnos = pd.DataFrame([
        ("T1", "07:00", "17:00", 1, 9, "Primer turno, 1 h de almuerzo"),
        ("HE", "17:00", "20:00", 0, 3, "Horas extra del T1. 19:00-20:00 se cruza con el T2 (comparte máquinas)"),
        ("T2", "19:00", "05:00", 1, 9, "Segundo turno. CONFIRMAR refrigerio (10 h brutas)"),
    ], columns=["turno", "inicio", "fin", "refrigerio_h", "horas_efectivas", "nota"])
    escenarios = pd.DataFrame([
        ("E0", "Actual: L-S, sin contratar", "L-S", 0, 0, 0.64, 0.80, 0, 1),
        ("E1", "L-V 2 turnos", "L-V", 0, 0, 0.64, 0.80, 1, 1),
        ("E2", "L-S 2 turnos", "L-S", 0, 0, 0.64, 0.80, 1, 1),
        ("E3", "L-S 2 turnos + HE", "L-S", 0, 1, 0.64, 0.80, 1, 1),
        ("E4", "L-D 2 turnos", "L-D", 0, 0, 0.64, 0.80, 1, 1),
        ("E5", "L-D 2 turnos + feriados", "L-D", 1, 0, 0.64, 0.80, 1, 1),
        ("E6", "L-D + feriados + HE (plan propuesto)", "L-D", 1, 1, 0.64, 0.80, 1, 1),
        ("E7", "L-D + feriados + HE, mejora 75% / 90%", "L-D", 1, 1, 0.75, 0.90, 1, 1),
    ], columns=["escenario_id", "nombre", "dias", "trabaja_feriados", "horas_extra", "eficiencia", "asistencia", "contratar", "activo"])
    curva = pd.DataFrame({"semana": [1, 2, 3, 4, 5, 6], "pct_de_eficiencia": [0.35, 0.50, 0.65, 0.80, 0.90, 1.00]})
    feriados = pd.DataFrame(FERIADOS_PE, columns=["fecha", "nombre"])
    tasa_proc = pd.DataFrame([(p, None, "FALTA: DS_Acondicionado.Velocidad / Ingeniería") for p in
                              ["ENROLLADO_ENSOBRADO", "ETIQUETADO", "SELLADO", "ESTERILIZADO", "ENCAJADO"]],
                             columns=["proceso", "und_persona_hora", "fuente"])
    maquinas = pd.DataFrame({"maquina": [f"PREE-{i:02d}" for i in range(1, 46)], "proceso": "ENGASTE", "estado": "OPERATIVA"})
    prod_real = pd.DataFrame(columns=["Fecha", "OrdenFabricacion", "CodItem", "CodSut", "Actividad", "Cantidad", "Merma", "Tipo",
                                      "Maquina", "CodPersona", "Persona", "HoraInicioProceso", "HoraFinProceso",
                                      "TiempoSegundos", "Velocidad", "CantidadEsperada"])
    asis_real = pd.DataFrame(columns=["fecha", "cod_persona", "turno", "proceso", "estado"])
    readme = pd.DataFrame({"hoja": ["cfg_parametros", "cfg_turnos", "cfg_escenarios", "cal_feriados", "meta_entregas",
                                    "mix_licitacion", "tasa_engaste", "tasa_procesos", "personal", "curva_aprendizaje",
                                    "maquinas", "produccion_real", "asistencia_real"],
                           "quien_actualiza": ["Jefe de proyecto", "Producción", "Comité", "RRHH", "Comercial/Planeamiento",
                                               "Comercial", "Ingeniería", "Ingeniería", "RRHH (diario)", "Producción",
                                               "Mantenimiento", "Automático (DS_Engaste/DS_Acondicionado) o digitadores", "Automático (DS_AsistenciaOperaciones)"],
                           "frecuencia": ["Al cambiar", "Al cambiar", "Por comité", "Anual", "Al cambiar", "Al cambiar",
                                          "Mensual", "Mensual", "Diaria", "Al cambiar", "Diaria", "Diaria", "Diaria"]})

    write_tables(OUT, {"README": readme, "cfg_parametros": parametros, "cfg_turnos": turnos, "cfg_escenarios": escenarios,
                       "cal_feriados": feriados, "meta_entregas": metas_df, "mix_licitacion": mix_df, "tasa_engaste": tasas_df,
                       "tasa_procesos": tasa_proc, "personal": personal, "curva_aprendizaje": curva, "maquinas": maquinas,
                       "produccion_real": prod_real, "asistencia_real": asis_real})
    print(f"OK {OUT}  personal={len(personal)} engaste={int((personal.proceso == 'ENGASTE').sum())} "
          f"con_eficiencia_hist={int(personal.eficiencia_hist.notna().sum())}")


if __name__ == "__main__":
    main()
