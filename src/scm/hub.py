"""Datasets del Hub de Datos (SharePoint: Hub de Datos > Documentos > Datos e IA > Produccion).

Son exportaciones CSV de los DS_* del Lakehouse (172.168.60.28 / DWH_DATASET_UNILENE) que el pipeline refresca.
Este módulo los convierte en las mismas tablas que hoy salen del ReporteAsignacion y del PCP:

  AsistenciaOperaciones.csv  -> headcount_dia, personal   (asignados, asistieron, faltas por proceso y turno, todos los días)
  Engaste.csv                -> real_operacion_dia ENGASTE + produccion_real (cantidad y cantidad esperada -> eficiencia)
  PedidosProduccion.csv      -> real_operacion_dia PT (cantidadingresada por fechaingreso = producto terminado a almacén)
  Acondicionado.csv          -> NO se usa: no trae fecha (ver diagnostico())

Uso: python -m scm.hub ["<carpeta>"]     (diagnóstico: qué trae cada dataset, hasta qué fecha y qué falta)
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

import pandas as pd

from scm import headcount, mapping

# Carpeta sincronizada por OneDrive del sitio Hub de Datos (se actualiza ~07:00). La copia de C:\Unilene\Lakehouse
# dejó de sincronizar el 03/11: se usa solo si la sincronizada no existe.
_HUB_SYNC = Path.home() / "Unilene SAC" / "Hub de Datos - Datos e IA" / "Produccion"
HUB_DEFECTO = Path(os.getenv("SCM_HUB_DIR") or (_HUB_SYNC if _HUB_SYNC.exists() else r"C:\Unilene\Lakehouse\Datos e IA\Produccion"))
DESDE = "2026-10-01"
# el refresco del Hub corre de madrugada: si a esa hora marcó menos de este % de los que debían venir, el día es preliminar
UMBRAL_PRELIMINAR = 0.5


def _csv(carpeta: Path, nombre: str, **kw) -> pd.DataFrame:
    return pd.read_csv(Path(carpeta) / nombre, **kw)


def _estado(r) -> str:
    if r.Asistio == 1:
        return "ASISTENCIA"  # incluye tardanzas
    for col, est in (("FaltaInjustificada", "INJUSTIFICADO"), ("Vacaciones", "VACACIONES"),
                     ("DescansoMedico", "DESCANSO_MEDICO"), ("Permisos", "PERMISO")):
        if r[col] == 1:
            return est
    return "SIN_DATO"


def asistencia(carpeta=HUB_DEFECTO, desde=DESDE) -> pd.DataFrame:
    """Una fila por persona-día, con el mismo formato que headcount.leer_reporte_asignacion()."""
    a = _csv(carpeta, "AsistenciaOperaciones.csv")
    a = a[a.Fecha >= desde].copy()
    # en el Hub, 'Area' es lo que el ReporteAsignacion llama centro de costo (ENGASTE - TURNO 1)
    cls = [mapping.clasificar(cp, ar) for cp, ar in zip(a.CentroProceso, a.Area)]
    a["proceso_scm"] = [c[0] for c in cls]
    a["rol"] = [c[1] for c in cls]
    a = a[a.proceso_scm.notna()].copy()
    a["turno"] = [mapping.turno(ar, h) for ar, h in zip(a.Area, a.HoraIngresoProgramada)]
    a["asistencia"] = a.apply(_estado, axis=1)
    out = pd.DataFrame({"cod_persona": a.CodEmpleado.astype(str), "nombre": a.Empleado.astype(str).str.strip(),
                        "area": a.Area, "centro_proceso": a.CentroProceso, "centro_costo": a.Area,
                        "fecha": pd.to_datetime(a.Fecha).dt.date, "horario": a.HoraIngresoProgramada.astype(str).str[:5],
                        "asistencia": a.asistencia, "proceso_scm": a.proceso_scm, "rol": a.rol, "turno": a.turno})
    return out.reset_index(drop=True)


def dias_preliminares(personas: pd.DataFrame) -> set:
    """Días cuya foto se tomó antes de que la gente marque (p. ej. el CSV de hoy a las 06:00)."""
    p = personas[personas.asistencia != "VACACIONES"]
    tasa = p.groupby("fecha").asistencia.apply(lambda s: (s == "ASISTENCIA").mean())
    return set(tasa[tasa < UMBRAL_PRELIMINAR].index)


def headcount_dia(personas: pd.DataFrame) -> pd.DataFrame:
    prelim = dias_preliminares(personas)
    partes = []
    for f, g in personas.groupby("fecha"):
        if f in prelim:
            g = g.assign(asistencia="SIN_DATO")  # presentes = None: se muestra "—" en vez de un falso 3%
        partes.append(headcount.resumen(g))
    return pd.concat(partes, ignore_index=True) if partes else pd.DataFrame()


def engaste(carpeta=HUB_DEFECTO, desde=DESDE) -> pd.DataFrame:
    """Engaste.csv con las columnas de produccion_real (mismo contrato que sources.SQL_PRODUCCION)."""
    e = _csv(carpeta, "Engaste.csv")
    e = e[e.Fecha >= desde]
    return pd.DataFrame({"Fecha": pd.to_datetime(e.Fecha).dt.date, "OrdenFabricacion": e.OrdenFabricacion.astype(str),
                         "CodItem": e.CodItem, "CodSut": e.CodSut, "Actividad": "ENGASTE", "Cantidad": e.Cantidad,
                         "Merma": None, "Tipo": "ENGASTE", "Maquina": e.CodMaquinaEngaste,
                         "CodPersona": e.CodEngastador.astype(str), "Persona": e.Engastador.astype(str).str.strip(),
                         "HoraInicioProceso": e.FechaInicio, "HoraFinProceso": e.FechaFin,
                         "TiempoSegundos": e.Minutos * 60, "Velocidad": None, "CantidadEsperada": e.CantidadEsperada})


def pt_ingresado(carpeta=HUB_DEFECTO, desde=DESDE) -> pd.DataFrame:
    """Producto terminado ingresado a almacén por día (PedidosProduccion: cantidadingresada por fechaingreso)."""
    p = _csv(carpeta, "PedidosProduccion.csv")
    p["fecha"] = pd.to_datetime(p.fechaingreso, errors="coerce")
    p = p[(p.fecha >= desde) & (p.cantidadingresada > 0)]
    return pd.DataFrame({"fecha": p.fecha.dt.date, "operacion": "PT", "orden_fabricacion": p.Lote.astype(str),
                         "codsut": p.Numero_parte, "familia": None, "subfamilia": None, "calibre": None,
                         "cantidad": p.cantidadingresada.astype(float)})


def real_operacion(pcp_real: pd.DataFrame | None, eng: pd.DataFrame, pt: pd.DataFrame) -> pd.DataFrame:
    """ENGASTE siempre del Hub (fuente ERP directa). PT del PCP hasta su última fecha y del Hub después.
    ACONDICIONADO solo del PCP (el dataset del Hub no trae fecha)."""
    e = eng.groupby("Fecha", as_index=False).Cantidad.sum().rename(columns={"Fecha": "fecha", "Cantidad": "cantidad"})
    e["operacion"] = "ENGASTE"
    if pcp_real is None or pcp_real.empty:
        return pd.concat([e, pt], ignore_index=True)
    r = pcp_real.copy()
    r["fecha"] = pd.to_datetime(r.fecha).dt.date
    corte = r[r.operacion == "PT"].fecha.max()
    pt_nuevo = pt[pt.fecha > corte] if pd.notna(corte) else pt
    return pd.concat([r[r.operacion != "ENGASTE"], e, pt_nuevo], ignore_index=True).sort_values("fecha")


def leer_hub(carpeta=HUB_DEFECTO, desde=DESDE, pcp_real: pd.DataFrame | None = None) -> dict[str, pd.DataFrame]:
    carpeta = Path(carpeta)
    personas = asistencia(carpeta, desde)
    ult = personas[personas.fecha == personas.fecha.max()]
    eng = engaste(carpeta, desde)
    return {
        "headcount_dia": headcount_dia(personas),
        "personal": pd.DataFrame({"cod_persona": ult.cod_persona, "nombre": ult.nombre, "proceso": ult.proceso_scm,
                                  "rol": ult.rol, "turno": ult.turno, "tipo": "ACTUAL", "fecha_ingreso": None,
                                  "hace_horas_extra": 0}),
        "real_operacion_dia": real_operacion(pcp_real, eng, pt_ingresado(carpeta, desde)),
        "produccion_real": eng,
    }


def diagnostico(carpeta=HUB_DEFECTO) -> pd.DataFrame:
    """Qué trae cada dataset del Hub, hasta qué fecha, y qué le falta al monitor."""
    carpeta = Path(carpeta)
    filas = []

    def rango(nombre, col):
        df = _csv(carpeta, nombre, usecols=[col])
        f = pd.to_datetime(df[col], errors="coerce")
        return len(df), f.min(), f.max()

    n, a, b = rango("AsistenciaOperaciones.csv", "Fecha")
    prelim = sorted(dias_preliminares(asistencia(carpeta, str(b.date()))))
    filas.append(("AsistenciaOperaciones.csv", n, a, b, "Asignados, asistieron, faltas por proceso y turno",
                  f"Día {prelim[0]} preliminar (foto antes de las marcaciones)" if prelim else "OK"))
    n, a, b = rango("Engaste.csv", "Fecha")
    filas.append(("Engaste.csv", n, a, b, "Producción real de engaste y eficiencia (cantidad/esperada)", "OK"))
    n, a, b = rango("PedidosProduccion.csv", "fechaingreso")
    filas.append(("PedidosProduccion.csv", n, a, b, "PT ingresado a almacén por día + pedidos",
                  "Ingreso por lote (se registra al cerrar el lote): diario irregular, mensual confiable"))
    c = _csv(carpeta, "Acondicionado.csv", usecols=["Actividad"])
    filas.append(("Acondicionado.csv", len(c), None, None, "Enrollado/ensobrado/etiquetado AluPol por OF y persona",
                  "FALTA columna Fecha (pedir a TI: TBMRecordProdCabecera.Fecha). Actividades: "
                  + ", ".join(sorted(c.Actividad.dropna().unique()))))
    n, a, b = rango("AsignacionOperaciones.csv", "Fecha")
    filas.append(("AsignacionOperaciones.csv", n, a, b, "Asignación persona -> área (ya viene dentro de Asistencia)", "OK"))
    for falta, que in [("Sellado SQG / sellado PGA", "No hay dataset de producción de sellado"),
                       ("Esterilizado (ETO)", "No hay dataset de ciclos de esterilización"),
                       ("Encajado", "No hay dataset por proceso: se usa PT ingresado"),
                       ("Plan diario por proceso", "El PCP solo trae plan diario de engaste (semana en curso)")]:
        filas.append((falta, None, None, None, que, "FALTA: llenar Control_Diario_Produccion.xlsx"))
    return pd.DataFrame(filas, columns=["dataset", "filas", "desde", "hasta", "sirve_para", "estado"])


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    carpeta = Path(sys.argv[1]) if len(sys.argv) > 1 else HUB_DEFECTO
    print(diagnostico(carpeta).to_string(index=False))
    h = headcount_dia(asistencia(carpeta, "2026-11-02"))
    print()
    print(h[h.rol == "OPERADOR"].pivot_table(index="proceso_scm", columns="fecha", values=["asignados", "presentes"], aggfunc="sum").to_string())
