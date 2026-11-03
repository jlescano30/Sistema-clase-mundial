"""Excel maestro de control diario por proceso (lo llenan los supervisores en Teams > Torre de control).

Cubre lo que ningún sistema registra hoy: producción de sellado, esterilizado y encajado por turno, meta del turno,
merma y paros. Asistencia y engaste ya vienen del Hub; si el supervisor los llena, su dato manda (es el del turno).

Sin macros a propósito: Excel para la web y Teams no ejecutan VBA y un .xlsm bloquea la coautoría.
Todo es tabla de Excel + validación de datos + fórmulas, que sí funcionan en el navegador y el celular.

Generar:  python -m scm.control generar "<ruta>/Control_Diario_Produccion.xlsx"
Leer:     lo hace scm.ingest --control "<ruta>"   (hoja REGISTRO -> captura_planta -> Gold)
"""
from __future__ import annotations

import sys
from pathlib import Path

import openpyxl
import pandas as pd
from openpyxl.formatting.rule import CellIsRule
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation
from openpyxl.worksheet.table import Table, TableStyleInfo

from scm import mapping, monitor

PROCESO_TXT = {p: mapping.ETIQUETAS[p].replace("Personas en ", "").capitalize() for p in mapping.PROCESOS}
TXT_PROCESO = {v.upper(): k for k, v in PROCESO_TXT.items()}
TURNOS = ["T1", "T2", "HE"]
MOTIVOS_FALTA = ["Injustificada", "Descanso médico", "Permiso", "Vacaciones", "Renuncia", "Reasignado a otra área", "Otro"]
CAUSAS_PARO = ["Sin material / MP", "Falla de máquina", "Mantenimiento", "Espera de calidad", "Cambio de formato",
               "Falta de personal", "Corte de energía", "Otro"]

# (encabezado, ancho, tipo) — tipo: "in" lo llena el supervisor, "pre" viene precargado, "f" es fórmula
COLUMNAS = [
    ("Fecha", 12, "pre"), ("Turno", 7, "pre"), ("Proceso", 22, "pre"), ("Meta turno (und)", 13, "pre"),
    ("Supervisor", 18, "in"), ("Personas programadas", 12, "in"), ("Personas asistieron", 12, "in"),
    ("Faltaron", 9, "f"), ("Motivo principal de faltas", 20, "in"), ("Producido bueno (und)", 13, "in"),
    ("Merma (und)", 10, "in"), ("Horas efectivas", 10, "in"), ("Minutos de paro", 10, "in"), ("Causa de paro", 18, "in"),
    ("Órdenes de fabricación", 18, "in"), ("Observaciones", 30, "in"),
    ("% Asistencia", 10, "f"), ("Eficiencia", 10, "f"), ("Brecha (und)", 12, "f"), ("Und por persona", 11, "f"),
]
CAMPOS = {  # encabezado -> columna de captura_planta (mismo contrato que prd.scm_registro_turno + asistencia)
    "Fecha": "fecha", "Turno": "turno", "Proceso": "proceso", "Meta turno (und)": "meta", "Supervisor": "usuario",
    "Personas programadas": "programados", "Personas asistieron": "personas", "Motivo principal de faltas": "motivo_falta",
    "Producido bueno (und)": "unidades_buenas", "Merma (und)": "unidades_merma", "Horas efectivas": "horas",
    "Minutos de paro": "minutos_paro", "Causa de paro": "causa_paro", "Órdenes de fabricación": "orden_fabricacion",
    "Observaciones": "comentario",
}
AZUL, GRIS, AMARILLO = "1F3864", "EEF2F7", "FFF7D6"


def _col(nombre: str) -> str:
    return get_column_letter([c[0] for c in COLUMNAS].index(nombre) + 1)


def _formulas(r: int) -> dict[str, str]:
    c = {n: f"{_col(n)}{r}" for n, _, _ in COLUMNAS}
    return {
        "Faltaron": f'=IF(OR({c["Personas programadas"]}="",{c["Personas asistieron"]}=""),"",{c["Personas programadas"]}-{c["Personas asistieron"]})',
        "% Asistencia": f'=IFERROR({c["Personas asistieron"]}/{c["Personas programadas"]},"")',
        "Eficiencia": f'=IF({c["Producido bueno (und)"]}="","",IFERROR({c["Producido bueno (und)"]}/{c["Meta turno (und)"]},""))',
        "Brecha (und)": f'=IF({c["Producido bueno (und)"]}="","",{c["Meta turno (und)"]}-{c["Producido bueno (und)"]})',
        "Und por persona": f'=IF({c["Producido bueno (und)"]}="","",IFERROR({c["Producido bueno (und)"]}/{c["Personas asistieron"]},""))',
    }


def filas_precargadas(desde="2026-11-03", hasta="2027-01-05", cfg: pd.DataFrame | None = None) -> list[tuple]:
    """Una fila por día laborable x turno x proceso. Meta del turno = meta del día / 2 (flujo en serie: cada
    proceso debe pasar las mismas unidades). PCP la puede corregir en la misma celda."""
    meta = monitor.meta_diaria(cfg)
    meta = meta[(meta.fecha >= pd.to_datetime(desde).date()) & (meta.fecha <= pd.to_datetime(hasta).date()) & meta.laborable]
    return [(r.fecha, t, PROCESO_TXT[p], round(r.meta_dia / 2)) for r in meta.itertuples() for t in ("T1", "T2") for p in mapping.PROCESOS]


def generar(path: str | Path, desde="2026-11-03", hasta="2027-01-05", cfg: pd.DataFrame | None = None) -> Path:
    path = Path(path)
    wb = openpyxl.Workbook()
    _leeme(wb.active)
    ws = wb.create_sheet("REGISTRO")
    listas = wb.create_sheet("LISTAS")
    for j, (titulo, valores) in enumerate([("Turno", TURNOS), ("Proceso", list(PROCESO_TXT.values())),
                                            ("Motivo falta", MOTIVOS_FALTA), ("Causa paro", CAUSAS_PARO)], 1):
        listas.cell(1, j, titulo).font = Font(bold=True)
        for i, v in enumerate(valores, 2):
            listas.cell(i, j, v)
        listas.column_dimensions[get_column_letter(j)].width = 26

    for j, (n, ancho, tipo) in enumerate(COLUMNAS, 1):
        ws.cell(1, j, n)
        ws.column_dimensions[get_column_letter(j)].width = ancho
    filas = filas_precargadas(desde, hasta, cfg)
    for i, f in enumerate(filas, 2):
        for j, v in enumerate(f, 1):
            ws.cell(i, j, v)
        ws.cell(i, 1).number_format = "dd/mm/yyyy"
        for n, fx in _formulas(i).items():
            ws[f"{_col(n)}{i}"] = fx
    ultima = len(filas) + 1
    for n in ("% Asistencia", "Eficiencia"):
        for i in range(2, ultima + 1):
            ws[f"{_col(n)}{i}"].number_format = "0%"
    for n in ("Meta turno (und)", "Producido bueno (und)", "Brecha (und)", "Und por persona", "Merma (und)"):
        for i in range(2, ultima + 1):
            ws[f"{_col(n)}{i}"].number_format = "#,##0"
    tabla = Table(displayName="tblRegistro", ref=f"A1:{get_column_letter(len(COLUMNAS))}{ultima}")
    tabla.tableStyleInfo = TableStyleInfo(name="TableStyleLight9", showRowStripes=True)
    ws.add_table(tabla)
    ws.freeze_panes = "E2"
    for j, (n, _, tipo) in enumerate(COLUMNAS, 1):  # encabezado: amarillo = lo que llena el supervisor
        h = ws.cell(1, j)
        h.alignment = Alignment(wrap_text=True, vertical="center")
        h.font = Font(bold=True, color="000000" if tipo == "in" else "FFFFFF")
        h.fill = PatternFill("solid", fgColor="FFD966" if tipo == "in" else AZUL)
    ws.row_dimensions[1].height = 42

    def rng(n):
        return f"{_col(n)}2:{_col(n)}{max(ultima, 5000)}"

    validaciones = [
        (DataValidation(type="list", formula1="=LISTAS!$A$2:$A$4", allow_blank=False), "Turno"),
        (DataValidation(type="list", formula1=f"=LISTAS!$B$2:$B${len(PROCESO_TXT) + 1}", allow_blank=False), "Proceso"),
        (DataValidation(type="list", formula1=f"=LISTAS!$C$2:$C${len(MOTIVOS_FALTA) + 1}"), "Motivo principal de faltas"),
        (DataValidation(type="list", formula1=f"=LISTAS!$D$2:$D${len(CAUSAS_PARO) + 1}"), "Causa de paro"),
        (DataValidation(type="date", operator="between", formula1="DATE(2026,1,1)", formula2="DATE(2028,12,31)"), "Fecha"),
    ]
    for n in ("Personas programadas", "Personas asistieron"):
        validaciones.append((DataValidation(type="whole", operator="between", formula1="0", formula2="300"), n))
    for n in ("Producido bueno (und)", "Merma (und)", "Meta turno (und)"):
        validaciones.append((DataValidation(type="whole", operator="between", formula1="0", formula2="1000000"), n))
    validaciones.append((DataValidation(type="decimal", operator="between", formula1="0", formula2="24"), "Horas efectivas"))
    validaciones.append((DataValidation(type="whole", operator="between", formula1="0", formula2="720"), "Minutos de paro"))
    for dv, n in validaciones:
        dv.error, dv.errorTitle, dv.showErrorMessage = "Valor fuera de rango o no está en la lista.", "Control diario", True
        ws.add_data_validation(dv)
        dv.add(rng(n))
    efi = rng("Eficiencia")
    ws.conditional_formatting.add(efi, CellIsRule(operator="lessThan", formula=["0.85"], fill=PatternFill("solid", fgColor="F8CBAD")))
    ws.conditional_formatting.add(efi, CellIsRule(operator="between", formula=["0.85", "0.9999"], fill=PatternFill("solid", fgColor=AMARILLO)))
    ws.conditional_formatting.add(efi, CellIsRule(operator="greaterThanOrEqual", formula=["1"], fill=PatternFill("solid", fgColor="C6EFCE")))

    _resumen(wb.create_sheet("RESUMEN_DIA", 1))
    wb.move_sheet("LISTAS", offset=1)
    path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(path)
    return path


def _leeme(ws):
    ws.title = "LEEME"
    texto = [
        ("Control diario de producción · Sistema de Producción Clase Mundial", True),
        ("Licitación México + clientes regulares. Este archivo vive en Teams > Proyecto Licitación - México > Torre de control > Seguimiento operativo.", False),
        ("", False),
        ("Quién llena: el supervisor o líder de cada proceso, al cierre de cada turno (T1 antes de las 17:30, T2 antes de las 05:30).", False),
        ("Cómo: hoja REGISTRO > filtra la columna Fecha por hoy y la columna Proceso por tu proceso > llena SOLO las columnas amarillas.", False),
        ("Las columnas azules vienen precargadas (fecha, turno, proceso, meta) o se calculan solas. No borres filas ni cambies encabezados.", False),
        ("Si trabajaron horas extra, agrega una fila al final de la tabla con Turno = HE.", False),
        ("", False),
        ("Definiciones", True),
        ("Faltaron = personas programadas − personas que asistieron.", False),
        ("Eficiencia = producido bueno ÷ meta del turno. Verde ≥ 100%, amarillo 85–99%, rojo < 85%.", False),
        ("Brecha = meta del turno − producido bueno (positivo = nos faltó producir).", False),
        ("Meta del turno = meta del día ÷ 2. Meta del día = (licitación + regulares del mes) ÷ días laborables. Todos los procesos pasan las mismas unidades.", False),
        ("", False),
        ("Qué NO hace falta llenar porque ya viene del sistema (Hub de Datos)", True),
        ("Asistencia por persona (AsistenciaOperaciones) y producción de engaste (Engaste). Si los llenas, se usa tu dato del turno.", False),
        ("Lo que sí es obligatorio: producido, merma y paros de enrollado/ensobrado, etiquetado, sellado SQG, esterilizado, sellado sint. abs. y encajado.", False),
        ("", False),
        ("El tablero lee este archivo cada hora: python -m scm.ingest --control (ver docs/07_Datos_Hub_y_Control.md).", False),
    ]
    for i, (t, negrita) in enumerate(texto, 1):
        c = ws.cell(i, 1, t)
        c.font = Font(bold=negrita, size=14 if i == 1 else 11, color=AZUL if negrita else "000000")
    ws.column_dimensions["A"].width = 150


def _resumen(ws):
    """Matriz del día con SUMIFS sobre tblRegistro (funciona en Excel web)."""
    ws["A1"], ws["A1"].font = "Resumen del día por proceso", Font(bold=True, size=14, color=AZUL)
    ws["A2"], ws["B2"] = "Fecha:", "=TODAY()"
    ws["B2"].number_format, ws["B2"].fill = "dd/mm/yyyy", PatternFill("solid", fgColor="FFD966")
    ws["C2"] = "← cambia la fecha para ver otro día"
    hdr = ["Proceso", "Programados", "Asistieron", "Faltaron", "% Asistencia", "Meta (und)", "Producido (und)", "Eficiencia", "Brecha (und)", "Merma (und)", "Min. paro"]
    for j, h in enumerate(hdr, 1):
        c = ws.cell(4, j, h)
        c.font, c.fill = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor=AZUL)
        ws.column_dimensions[get_column_letter(j)].width = 14 if j > 1 else 26
    def s(col, r):
        return f'SUMIFS(tblRegistro[{col}],tblRegistro[Fecha],$B$2,tblRegistro[Proceso],$A{r})'

    filas = list(PROCESO_TXT.values())
    for i, p in enumerate(filas, 5):
        ws.cell(i, 1, p)
        ws.cell(i, 2, f"={s('Personas programadas', i)}")
        ws.cell(i, 3, f"={s('Personas asistieron', i)}")
        ws.cell(i, 4, f"=B{i}-C{i}")
        ws.cell(i, 5, f'=IFERROR(C{i}/B{i},"")').number_format = "0%"
        ws.cell(i, 6, f"={s('Meta turno (und)', i)}").number_format = "#,##0"
        ws.cell(i, 7, f"={s('Producido bueno (und)', i)}").number_format = "#,##0"
        ws.cell(i, 8, f'=IFERROR(G{i}/F{i},"")').number_format = "0%"
        ws.cell(i, 9, f"=F{i}-G{i}").number_format = "#,##0"
        ws.cell(i, 10, f"={s('Merma (und)', i)}").number_format = "#,##0"
        ws.cell(i, 11, f"={s('Minutos de paro', i)}")
    t = 5 + len(filas)
    ws.cell(t, 1, "Total planta (personas)").font = Font(bold=True)
    for j, col in ((2, "B"), (3, "C"), (4, "D")):
        ws.cell(t, j, f"=SUM({col}5:{col}{t - 1})").font = Font(bold=True)
    ws.cell(t, 5, f'=IFERROR(C{t}/B{t},"")').number_format = "0%"
    ws.cell(t + 2, 1, "Producto terminado del día = producido de Encajado. El proceso con menor eficiencia es el cuello de botella.").font = Font(italic=True)


def leer(path: str | Path) -> pd.DataFrame:
    """Hoja REGISTRO -> captura_planta (solo filas con algún dato llenado por el supervisor)."""
    df = pd.read_excel(path, sheet_name="REGISTRO")
    df = df[[c for c in CAMPOS if c in df.columns]].rename(columns=CAMPOS)
    num = ["programados", "personas", "unidades_buenas", "unidades_merma", "horas", "minutos_paro"]
    for c in num + ["meta"]:
        df[c] = pd.to_numeric(df.get(c), errors="coerce")
    df = df[df[num].notna().any(axis=1)].copy()
    df["fecha"] = pd.to_datetime(df.fecha, dayfirst=True, errors="coerce").dt.date
    df["proceso"] = df.proceso.astype(str).str.strip().str.upper().map(TXT_PROCESO)
    df["turno"] = df.turno.astype(str).str.strip().str.upper()
    malas = df.fecha.isna() | df.proceso.isna()
    if malas.any():
        print(f"AVISO control: {int(malas.sum())} filas sin fecha o con proceso desconocido; se ignoran")
    return df[~malas].reset_index(drop=True)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    if len(sys.argv) >= 3 and sys.argv[1] == "generar":
        print("OK", generar(sys.argv[2]))
    elif len(sys.argv) >= 3 and sys.argv[1] == "leer":
        print(leer(sys.argv[2]).to_string())
    else:
        print(__doc__)
