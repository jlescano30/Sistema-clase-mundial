"""Genera el Excel de mapeo de datos del proyecto (Producción -> Bronce -> Silver -> Gold) y lo agrega al linaje.

Uso:
  python -m scm.mapeo --linaje "C:/Unilene/Lakehouse/Linaje_datos/Linaje_Datos_Lakehouse_Unilene.xlsx" [--copia <ruta>]

Salida: docs/Mapeo_Datos_SCM.xlsx (sin datos personales: va al repo) y, con --linaje, hojas SCM_* en el linaje
(antes guarda un respaldo con fecha).
"""
from __future__ import annotations

import argparse
import datetime as dt
import shutil
from pathlib import Path

import openpyxl
import pandas as pd
from openpyxl.styles import Alignment, Font, PatternFill

from scm import mapping
from scm.excel import write_tables

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "docs" / "Mapeo_Datos_SCM.xlsx"

# (sistema, servidor, base, tabla_origen, para_que, bronze, silver, estado, dueño, frecuencia)
INPUTS = [
    ("ERP Sprint", "172.168.60.20", "SatelliteCore", "TBMEngasteDigitador", "Tramos de engaste: persona, máquina, cantidad, minutos, cantidad esperada", "brz.scr_tbmengastedigitador", "slv.manufactura_tbmengastedigitador", "EXISTE", "Producción", "Diaria 02:00 + intradía"),
    ("ERP Sprint", "172.168.60.20", "SatelliteCore", "TBDEngasteDigitadorParadas", "Paradas de engaste y motivo", "brz.scr_tbdengastedigitadorparadas", "slv.manufactura_tbdengastedigitadorparadas", "EXISTE", "Producción", "Diaria"),
    ("ERP Sprint", "172.168.60.20", "SatelliteCore", "TBDRecordProdDetalle", "Acondicionado: actividad, cantidad, merma, velocidad, máquina/mesa", "brz.scr_tbdrecordproddetalle", "slv.manufactura_tbdrecordproddetalle", "EXISTE", "Producción", "Diaria + intradía"),
    ("ERP Sprint", "172.168.60.20", "SatelliteCore", "TBMRecordProdCabecera", "Cabecera de registros de acondicionado", "brz.scr_tbmrecordprodcabecera", "slv.manufactura_tbmrecordprodcabecera", "EXISTE", "Producción", "Diaria"),
    ("ERP Sprint", "172.168.60.20", "SatelliteCore", "TBDConfiguracion", "Catálogos de tipos/actividades", "brz.scr_tbdconfiguracion", "slv.manufactura_tbdconfiguracion", "EXISTE", "Producción", "Diaria"),
    ("ERP Sprint", "172.168.60.20", "SatelliteCore", "TBMAsignacionArea", "Asignación diaria persona -> área/proceso (06:00)", "brz.scr_tbmasignacionarea", "slv.operaciones_tbmasignacionarea", "EXISTE", "RRHH / Producción", "Diaria + intradía"),
    ("ERP Sprint", "172.168.60.20", "SatelliteCore", "TBMCentroProceso", "Centro de proceso (Engaste, Enrollado, Encajado...)", "brz.scr_tbmcentroproceso", "slv.operaciones_tbmcentroproceso", "EXISTE", "Producción", "Diaria"),
    ("ERP Sprint", "172.168.60.20", "SatelliteCore", "TBMCentroCosto", "Centro de costo (turno, rol: ENGASTE TURNO 1, PROBADO...)", "brz.scr_tbmcentrocosto", "slv.operaciones_tbmcentrocosto", "EXISTE", "Producción", "Diaria"),
    ("ERP Sprint", "172.168.60.20", "SatelliteCore", "TBMArea", "Áreas", "brz.scr_tbmarea", "slv.operaciones_tbmarea", "EXISTE", "Producción", "Diaria"),
    ("ERP Sprint", "172.168.60.20", "SatelliteCore", "TBMHistoricoPlanilla", "Planilla diaria (universo de personas por día)", None, None, "FALTA", "RRHH", "Diaria"),
    ("ERP Sprint", "172.168.60.20", "SatelliteCore", "TBMAreasProduccion", "Áreas de producción (nombre de área de la asignación)", None, None, "FALTA", "Producción", "Diaria"),
    ("ERP Sprint", "172.168.60.20", "SatelliteCore", "TBMClasificacionArea", "Clasificación de gerencia del área", None, None, "FALTA", "RRHH", "Semanal"),
    ("ERP Sprint", "172.168.60.20", "SatelliteCore", "TBMHoraExtrasCabecera / TBMHoraExtrasDetalle", "Horas extra aprobadas (HE 17:00-20:00)", None, None, "FALTA", "RRHH", "Diaria"),
    ("ERP Sprint", "172.168.60.20", "PROD_UNILENE2", "AS_AsistenciaDiaria", "Asistencia diaria (faltas, permisos)", "brz.erp_as_asistenciadiaria", "slv.rrhh_as_asistenciadiaria", "EXISTE", "RRHH", "Diaria + intradía"),
    ("ERP Sprint", "172.168.60.20", "PROD_UNILENE2", "AS_MarcaDMS", "Marcas de reloj (ingreso/salida)", "brz.erp_as_marcadms", "slv.rrhh_as_marcadms", "EXISTE", "RRHH", "Intradía 15 min"),
    ("ERP Sprint", "172.168.60.20", "PROD_UNILENE2", "AS_EmpleadoExcepcionDetalle", "Horario/excepciones por persona", "brz.erp_as_empleadoexcepciondetalle", "slv.rrhh_as_empleadoexcepciondetalle", "EXISTE", "RRHH", "Diaria"),
    ("ERP Sprint", "172.168.60.20", "PROD_UNILENE2", "AS_EmpleadoExcepcion", "Horario programado por día (lo usa ReporteAsignacion)", None, None, "FALTA", "RRHH", "Diaria"),
    ("ERP Sprint", "172.168.60.20", "PROD_UNILENE2", "AS_ConceptoAcceso / AS_TipoDiaAsistencia", "Conceptos de asistencia", "brz.erp_as_conceptoacceso", "slv.rrhh_as_conceptoacceso", "EXISTE", "RRHH", "Semanal"),
    ("ERP Sprint", "172.168.60.20", "PROD_UNILENE2", "HR_Licencias / PR_VacacionUtilizacion", "Descanso médico y vacaciones", "brz.erp_hr_licencias", "slv.rrhh_hr_licencias", "EXISTE", "RRHH", "Diaria"),
    ("ERP Sprint", "172.168.60.20", "PROD_UNILENE2", "PersonaMast / EmpleadoMast", "Maestro de personas", "brz.erp_personamast", "slv.comercial_persona / slv.rrhh_empleadomast", "EXISTE", "RRHH", "Diaria"),
    ("ERP Sprint", "172.168.60.20", "PROD_UNILENE2", "PR_CalendarioFeriados", "Feriados", "brz.erp_pr_calendarioferiados", "slv.rrhh_pr_calendarioferiados", "EXISTE", "RRHH", "Anual"),
    ("ERP Sprint", "172.168.60.20", "PROD_UNILENE2", "EP_PROGRAMACIONLOTE", "Programación de lotes / órdenes de fabricación", "brz.erp_ep_programacionlote", "slv.manufactura_ep_programacionlote", "EXISTE", "Planeamiento", "Diaria + intradía"),
    ("ERP Sprint", "172.168.60.20", "PROD_UNILENE2", "EP_PEDIDO / EP_PEDIDODETALLE", "Pedidos de producción", "brz.erp_ep_pedido", "slv.manufactura_ep_pedido", "EXISTE", "Planeamiento", "Diaria"),
    ("ERP Sprint", "172.168.60.20", "PROD_UNILENE2", "WH_ItemMast / WH_ClaseSubFamilia / Wh_ClaseFamilia", "Ítem, familia, calibre", "brz.erp_wh_itemmast", "slv.manufactura_item", "EXISTE", "Logística", "Diaria"),
    ("ERP Sprint", "172.168.60.20", "PROD_UNILENE2", "Wh_ItemAlmacenLote", "Stock de PT por lote (entregado/por entregar)", "brz.erp_wh_itemalmacenlote", "slv.logistica_wh_itemalmacenlote", "EXISTE", "Logística", "Diaria"),
    ("ERP Sprint", "172.168.60.20", "PROD_UNILENE2", "(por identificar) ingresos de operación por OF", "Lo que hoy trae la hoja INGRESOS del PCP (ENGASTE / ACONDICIONADO / BOLETA FINAL)", None, None, "FALTA IDENTIFICAR", "Planeamiento / TI", "Diaria"),
    ("SharePoint", "Proyecto Licitación - México > Torre de control", "Seguimiento operativo", "cuadro_margenes_mexico ok.xlsx · hoja Diseño vista general", "Adjudicado, mix por calibre, 1.ª entrega, distribución 2027/2028", "brz.shp_scm_cuadro_margenes", "slv.scm_distribucion_licitacion", "FALTA", "Comercial", "Al cambiar"),
    ("SharePoint", "Planeamiento", "PCP", "UNIFICADO PCP.xlsm · PROGRAMACIÓN / BD / INGRESOS", "Programa diario de engaste, lotes con fechas por proceso, ingresos reales", "brz.shp_scm_pcp", "slv.scm_plan_engaste_dia / slv.scm_lote_pcp / slv.scm_ingreso_operacion", "FALTA", "Planeamiento (PCP)", "Diaria"),
    ("SharePoint", "Proyecto Licitación - México > Torre de control", "Seguimiento operativo", "inputs_scm.xlsx (cfg_*, tasas, metas, curva)", "Configuración del proyecto: turnos, escenarios, tasas, metas mensuales", "brz.shp_scm_inputs", "slv.scm_parametro / slv.scm_escenario / slv.scm_tasa_engaste", "FALTA", "Jefe de proyecto", "Al cambiar"),
    ("App SCM (nueva)", "172.168.60.28", "DWH_DATASET_UNILENE", "prd.scm_registro_turno", "Producción por turno registrada desde web/celular (buenas, merma, paros)", "brz.prd_scm_registro_turno", "slv.scm_registro_turno", "CREAR (sql/prd)", "Supervisores de planta", "En línea"),
    ("App SCM (nueva)", "172.168.60.28", "DWH_DATASET_UNILENE", "prd.scm_asistencia_ajuste", "Ajustes de asistencia del día (permisos, reasignaciones)", "brz.prd_scm_asistencia_ajuste", "slv.scm_asistencia_ajuste", "CREAR (sql/prd)", "Supervisores / RRHH", "En línea"),
]

GOLD = [
    ("fact_produccion_engaste", "existe en catálogo", "tramo de engaste", "DS_Engaste", "Reutilizar"),
    ("fact_produccion_acondicionado", "existe en catálogo", "tramo de acondicionado", "DS_Acondicionado", "Reutilizar"),
    ("fact_asignacion_dia", "existe (gold_restringido)", "persona x día", "DS_AsignacionOperaciones", "Reutilizar + agregar proceso_scm/rol/turno"),
    ("fact_asistencia_dia", "existe (gold_restringido)", "persona x día", "DS_AsistenciaOperaciones", "Reutilizar"),
    ("dim_empleado", "existe (gold_restringido)", "persona", "PersonaMast/EmpleadoMast", "Reutilizar"),
    ("dim_maquina_proceso", "existe en catálogo", "máquina", "TBMEngasteDigitador/TBDRecordProdDetalle", "Reutilizar; agregar estado diario"),
    ("dim_orden_fabricacion_lote", "existe en catálogo", "OF/lote", "EP_PROGRAMACIONLOTE", "Reutilizar"),
    ("dim_proceso_scm", "NUEVO", "centro_proceso x centro_costo", "mapping.py", "Mapea SatelliteCore a los 7 procesos + rol + turno"),
    ("fact_headcount_proceso_turno", "NUEVO", "día x proceso x turno x rol", "fact_asignacion_dia + fact_asistencia_dia", "Personas por proceso (asignados, presentes, faltas)"),
    ("dim_productividad_proceso", "NUEVO", "proceso", "ingresos ERP + headcount", "Unidades por persona-día por proceso"),
    ("agg_personal_proceso", "NUEVO", "proceso (hoy)", "headcount + productividad + meta", "Cuántas personas hay y cuántas faltan por proceso"),
    ("fact_plan_engaste_dia", "NUEVO", "día x canal/familia", "PCP PROGRAMACIÓN", "Programa diario de engaste, horas y máquinas"),
    ("fact_real_operacion_dia", "NUEVO", "día x operación", "ingresos ERP (PCP INGRESOS)", "Real ENGASTE / ACONDICIONADO / PT"),
    ("agg_cumplimiento_engaste_dia", "NUEVO", "día", "plan PCP + real", "Cumplimiento y carga sobre capacidad instalada"),
    ("fact_monitor_dia", "NUEVO", "día", "metas + real + headcount + captura", "Matriz diaria: meta, personas, asistieron, real, brecha"),
    ("fact_pedidos", "NUEVO", "pedido", "PCP BD / EP_PEDIDO", "Pedidos con avance y condición (marca licitación México)"),
    ("fact_meta_licitacion", "NUEVO", "mes x familia", "cuadro_margenes (Diseño vista general)", "Metas 1.ª entrega, 2027, 2028"),
    ("agg_escenarios", "NUEVO", "escenario", "motor src/scm/engine.py", "Contratación necesaria, cumplimiento al 5/1, costo"),
    ("fact_sim_escenario_dia / fact_sim_persona_dia", "NUEVO", "escenario x día (x persona)", "motor", "Simulación diaria por persona"),
    ("agg_sensibilidad_maquinas", "NUEVO", "máquinas", "motor", "Producción máxima según máquinas operativas"),
    ("recomendaciones", "NUEVO", "mensaje", "reglas (run.py)", "Alertas y recomendaciones para dashboard y agente"),
]


def _formato(path: Path):
    wb = openpyxl.load_workbook(path)
    rojo, verde, amarillo = PatternFill("solid", fgColor="F8D7DA"), PatternFill("solid", fgColor="D4EDDA"), PatternFill("solid", fgColor="FFF3CD")
    for ws in wb.worksheets:
        for c in ws[1]:
            c.font = Font(bold=True)
            c.alignment = Alignment(wrap_text=True, vertical="top")
        cols = [c.value for c in ws[1]]
        if "estado" in cols:
            i = cols.index("estado")
            for row in ws.iter_rows(min_row=2):
                v = str(row[i].value or "")
                fill = verde if v.startswith("EXISTE") or v.startswith("existe") else amarillo if v.startswith("CREAR") or v == "NUEVO" else rojo
                for c in row:
                    c.fill = fill
    wb.save(path)


def construir() -> dict[str, pd.DataFrame]:
    inputs = pd.DataFrame(INPUTS, columns=["sistema", "servidor", "base_o_sitio", "tabla_o_archivo", "para_que", "bronze", "silver", "estado", "dueno", "frecuencia"])
    gold = pd.DataFrame(GOLD, columns=["tabla_gold", "estado", "grano", "origen", "uso"])
    gold["esquema_destino"] = gold.estado.map(lambda e: "gold_restringido" if "restringido" in e else "gold_scm" if e == "NUEVO" else "gold")
    gold["servidor_destino"] = "172.168.60.28 / DWH_DATASET_UNILENE"
    faltan = inputs[~inputs.estado.str.startswith("EXISTE")][["sistema", "base_o_sitio", "tabla_o_archivo", "estado", "bronze", "silver", "dueno"]].copy()
    faltan["accion"] = faltan.estado.map({"FALTA": "Agregar a tablas.txt / metadatos_origen_* y crear brz+slv",
                                          "FALTA IDENTIFICAR": "TI: identificar la tabla ERP de ingresos de operación",
                                          "CREAR (sql/prd)": "DBA: ejecutar sql/prd/ddl_prd_scm.sql; el pipeline la toma como fuente"})
    flujo = pd.DataFrame([
        ("1 Origen", "SQL Server 2012 (60.20) + SharePoint + App SCM", "Solo lectura; app escribe en prd.* (60.28)"),
        ("2 Bronce", "LAKEHOUSE_BRONZE brz.*", "Copia fiel, job por fuente (02:00) + carril intradía 15 min"),
        ("3 Silver", "slv.<dominio>_*", "Limpieza, tipos, nombres, reglas (turno noche, estado del día)"),
        ("4 Gold", "gold / gold_restringido / gold_scm en 60.28", "Modelo dimensional y tablas del monitor (este proyecto)"),
        ("5 Motor", "src/scm/run.py (job después de Gold)", "Escenarios, contratación, alertas -> gold_scm.*"),
        ("6 Consumo", "API FastAPI + Angular (web/celular), Power BI, agente Teams", "Lee solo Gold; la app escribe capturas en prd.*"),
    ], columns=["capa", "donde", "que_hace"])
    return {"README": pd.DataFrame({"hoja": ["Flujo", "Inputs_Produccion", "Gold_SCM", "Faltantes", "Procesos_7"],
                                    "contenido": ["Capas de punta a punta", "Cada tabla/archivo de origen con su Bronce y Silver",
                                                  "Tablas Gold (reutilizadas y nuevas)", "Lo que falta crear para el proyecto",
                                                  "Mapeo SatelliteCore -> 7 procesos de la planilla"]}),
            "Flujo": flujo, "Inputs_Produccion": inputs, "Gold_SCM": gold, "Faltantes": faltan, "Procesos_7": mapping.tabla_reglas()}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--linaje")
    ap.add_argument("--copia")
    a = ap.parse_args()
    hojas = construir()
    write_tables(OUT, hojas)
    _formato(OUT)
    if a.copia:
        shutil.copy(OUT, a.copia)
    if a.linaje:
        lin = Path(a.linaje)
        respaldo = lin.with_name(f"{lin.stem}_backup_{dt.date.today()}{lin.suffix}")
        if not respaldo.exists():
            shutil.copy(lin, respaldo)
        wb = openpyxl.load_workbook(lin)
        for nombre in ("Inputs_Produccion", "Gold_SCM", "Faltantes", "Procesos_7"):
            hoja = f"SCM_{nombre}"[:31]
            if hoja in wb.sheetnames:
                del wb[hoja]
            ws = wb.create_sheet(hoja)
            df = hojas[nombre]
            ws.append(list(df.columns))
            for r in df.itertuples(index=False):
                ws.append([None if pd.isna(v) else v for v in r])
            for c in ws[1]:
                c.font = Font(bold=True)
        wb.save(lin)
        print("Linaje actualizado:", lin, "| respaldo:", respaldo)
    print("OK", OUT)


if __name__ == "__main__":
    main()
