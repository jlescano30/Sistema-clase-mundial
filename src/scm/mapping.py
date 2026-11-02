"""Mapeo de la organización de SatelliteCore (centro de proceso + centro de costo) a los 7 procesos del proyecto.

Fuente de los códigos: SatelliteCore.TBMCentroProceso / TBMCentroCosto (silver: slv.operaciones_tbmcentroproceso,
slv.operaciones_tbmcentrocosto), vistos en ReporteAsignacion 07/10 y 02/11.
Este mapeo vive como tabla dim_proceso_scm en Gold; aquí está la versión de referencia.
"""
from __future__ import annotations

import re
import unicodedata

PROCESOS = [  # orden del flujo de fabricación
    "ENGASTE", "ENROLLADO_ENSOBRADO", "ETIQUETADO", "SELLADO_SQG",
    "ESTERILIZADO", "SELLADO_SINT_ABS", "ENCAJADO",
]
ETIQUETAS = {
    "ENGASTE": "Personas en engaste", "ENROLLADO_ENSOBRADO": "Personas en enrollado + ensobrado",
    "ETIQUETADO": "Personas en etiquetado", "SELLADO_SQG": "Personas en sellado SQG",
    "ESTERILIZADO": "Personas en esterilizado", "SELLADO_SINT_ABS": "Personas en sellado sint abs",
    "ENCAJADO": "Personas en encajado",
}

# (centro_proceso, patrón de centro_costo) -> (proceso_scm, rol). Se evalúa en orden; el primero que calza gana.
REGLAS = [
    ("SUTURAS - ENGASTE", r"^ENGASTE", "ENGASTE", "OPERADOR"),
    ("SUTURAS - ENGASTE", r"^ESPECIALIDAD", "ENGASTE", "OPERADOR"),
    ("SUTURAS - ENGASTE", r"^PROBADO", "ENGASTE", "PROBADOR"),
    ("SUTURAS - ENGASTE", r"^LIDER", "ENGASTE", "LIDER"),
    ("SUTURAS - ENGASTE", r"^DIGITACION", "ENGASTE", "SOPORTE"),
    ("SUTURAS - ENROLLADO", r"^LIDER", "ENROLLADO_ENSOBRADO", "LIDER"),
    ("SUTURAS - ENROLLADO", r".*", "ENROLLADO_ENSOBRADO", "OPERADOR"),
    ("PLANTA - ROTULADO", r".*", "ETIQUETADO", "OPERADOR"),
    ("SUTURAS - SECADO", r"SELLADO PGA", "SELLADO_SINT_ABS", "OPERADOR"),
    ("SUTURAS - SECADO", r"SQG", "SELLADO_SQG", "OPERADOR"),
    ("PLANTA ETO", r"LIDER", "ESTERILIZADO", "LIDER"),
    ("PLANTA ETO", r".*", "ESTERILIZADO", "OPERADOR"),
    ("SUTURAS - ENCAJADO", r"ETIQUETADO DE CAJA", "ENCAJADO", "OPERADOR"),
    ("SUTURAS - ENCAJADO", r".*", "ENCAJADO", "OPERADOR"),
    ("SUTURAS - ADM", r".*", "ADMINISTRACION", "SOPORTE"),
    ("SUTURAS - SOPORTE", r".*", "ADMINISTRACION", "SOPORTE"),
]


def _norm(s) -> str:
    s = unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode()
    return re.sub(r"\s+", " ", s.upper()).strip()


def clasificar(centro_proceso, centro_costo) -> tuple[str | None, str | None]:
    cp, cc = _norm(centro_proceso), _norm(centro_costo)
    for p, patron, proceso, rol in REGLAS:
        if cp == _norm(p) and re.search(patron, cc):
            return proceso, rol
    return None, None


def turno(centro_costo, horario=None) -> str:
    """El centro de costo trae el turno ('TURNO 2'); si no, se infiere del horario (inicio >= 17:00 -> T2)."""
    cc = _norm(centro_costo)
    if "TURNO 2" in cc:
        return "T2"
    if "TURNO 1" in cc:
        return "T1"
    h = str(horario or "")
    return "T2" if h[:2].isdigit() and int(h[:2]) >= 17 else "T1"


def tabla_reglas():
    """dim_proceso_scm para el Excel de mapeo y Gold."""
    import pandas as pd
    return pd.DataFrame(REGLAS, columns=["centro_proceso", "patron_centro_costo", "proceso_scm", "rol"])
