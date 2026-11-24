"""Seguimiento operativo EN VIVO (esquema lógico «ops»): las consultas de los Power BI de Producción, directo a SQL.

Cada vez que la Torre pulsa «Actualizar» se ejecutan las consultas de sql/ops/*.sql contra 172.168.60.20
(SatelliteCore + PROD_UNILENE2), sin pasar por bronce/silver/gold. SOLO LECTURA (ApplicationIntent=ReadOnly,
solo SELECT y lectura con NOLOCK). Caché en memoria por SCM_OPS_TTL segundos (60) para no golpear el ERP en cada clic.

Engaste = SP dbo.usp_Satelite_ReporteEngasteDigitador con @TipoProceso 'P' (01_engaste_dia_turno.sql): día de Satélite
07:00–06:59 (FechaInicio − 7 h), Estado R, Producción. Acondicionado = dbo.usp_Satelite_ReporteAcondicionadoDigitador 'P'
(07_acondicionado_dia.sql, cantidad_produccion). Ambos SP se replican en SELECT: la Torre nunca ejecuta SP de Satélite.
Turno: DIA 07:00–18:59 · NOCHE 19:00–06:59. El corte de Power BI (día calendario) está en 06_engaste_corte_powerbi.sql
solo para conciliar (ver docs/16_Queries_PowerBI_en_SQL.md).

.env:  SCM_OPS_SERVER / SCM_OPS_USER / SCM_OPS_PASSWORD / SCM_OPS_DATABASE (respaldo: SCM_VIVO_*)
       SCM_OPS_TTL (60 s) · SCM_OPS_TIMEOUT (20 s: conexión y cada consulta) · SCM_SQL_DRIVER (opcional)
Privacidad: por defecto solo CÓDIGOS de persona. Nombres solo con con_nombres=True (uso interno, nunca a la IA).

CLI:   python -m scm.ops --probar [--desde 2026-11-02 --hasta 2026-11-07]
"""
from __future__ import annotations

import argparse
import datetime as dt
import os
import re
import sys
import threading
import time
from pathlib import Path

import pandas as pd

RAIZ = Path(__file__).resolve().parents[2]
DIR_SQL = RAIZ / "sql" / "ops"
CONSULTAS = {
    "engaste_dia_turno": "01_engaste_dia_turno.sql",
    "engaste_maquina": "02_engaste_maquina.sql",
    "engaste_operarios": "03_engaste_operarios_dia.sql",
    "probado_probador": "04_probado_probador.sql",
    "merma_engaste": "05_merma_engaste.sql",
    "engaste_corte_powerbi": "06_engaste_corte_powerbi.sql",
    "acondicionado_dia": "07_acondicionado_dia.sql",
    "asistencia_area": "08_asistencia_area.sql",
    "pendiente_produccion": "09_pendiente_produccion.sql",
    "pedidos_ingresados": "10_pedidos_ingresados.sql",
    "entregado_almacen": "11_entregado_almacen.sql",
    "tiempos_activacion": "12_tiempos_activacion.sql",
    "esterilizacion_dia": "13_esterilizacion_dia.sql",
    "entregado_almacen_lote": "14_entregado_almacen_lote.sql",
    "secado_dia": "15_secado_dia.sql",
    "cola_esterilizacion": "16_cola_esterilizacion.sql",
    "cola_secado": "17_cola_secado.sql",
    "probado_dia": "18_probado_dia.sql",
    "ciclo_vida_of": "19_ciclo_vida_of.sql",
    "engaste_hora": "20_engaste_hora.sql",
    "avance_of_dia": "21_avance_of_dia.sql",
    "engaste_listado_satelite": "22_engaste_listado_satelite.sql",
    "backlog_pedidos": "23_backlog_pedidos.sql",
    "engaste_planta_turno": "24_engaste_planta_turno.sql",
    "flujo_proyecto": "25_flujo_proyecto.sql",
    "ciclo_pedido_of": "26_ciclo_pedido_of.sql",
    "mexico_claves": "27_mexico_claves.sql",
    "mexico_faltantes": "28_mexico_faltantes.sql",
    "mp_torre": "29_mp_torre.sql",
}
PARAMETROS = "DECLARE @desde date = ?, @hasta date = ?;"
RX_PARAM = re.compile(r"--\s*<parametros>.*?--\s*</parametros>", re.S | re.I)
COLS_PERSONA = ("cod_engastador", "cod_probador", "cod_persona")
HORAS_TURNO = 9.1        # LC_Engaste: horas efectivas por máquina·día y por operario·día
MAQUINAS_PBI = 36        # LC_Engaste[Disponibilidad]: divisor fijo del informe (la Torre modela 45: CONFIRMAR)

_cache: dict = {}
_lock = threading.Lock()


class OpsError(RuntimeError):
    """La consulta en vivo no se pudo hacer (sin credenciales, sin red, timeout o error SQL)."""


# ---------------------------------------------------------------- reglas puras (sin red, con pruebas)
def turno(hora_inicio: dt.datetime | pd.Timestamp) -> str:
    """DIA si el registro empieza entre 07:00 y 18:59; NOCHE si empieza entre 19:00 y 06:59."""
    return "DIA" if 7 <= pd.Timestamp(hora_inicio).hour <= 18 else "NOCHE"


def dia_satelite(hora_inicio: dt.datetime | pd.Timestamp) -> dt.date:
    """Día de Satélite: FechaInicio − 7 h (la madrugada pertenece al día anterior)."""
    return (pd.Timestamp(hora_inicio) - pd.Timedelta(hours=7)).date()


def maquina(codigo) -> str | None:
    """Misma limpieza que el SQL (y que LC_Engaste): 'PREE11' / '11' / 'PRE-3' -> 'PREE-11' / 'PREE-03'.
    SN, PREP*, PORT1/PORT02, vacío o un código de persona (más de 3 dígitos) -> None; 'PGEN-15' se respeta."""
    c = str(codigo or "").strip().upper()
    if c in ("", "SN", "PORT1", "PORT02", "NONE", "NAN") or c.startswith("PREP"):
        return None
    if c == "PGEN-15":
        return c
    if len(c) > 3 and c.isdigit():
        return None
    m = re.search(r"(\d+)", c)
    n = int(m.group(1)) if m else 0
    return f"PREE-{n:02d}" if n > 0 else None


def sql(nombre: str) -> str:
    """Texto SQL de la consulta con el bloque de parámetros de ejemplo cambiado por marcadores ? (pyodbc)."""
    if nombre not in CONSULTAS:
        raise KeyError(f"Consulta ops desconocida: {nombre}. Opciones: {', '.join(CONSULTAS)}")
    texto = (DIR_SQL / CONSULTAS[nombre]).read_text(encoding="utf-8")
    if not RX_PARAM.search(texto):
        raise ValueError(f"{CONSULTAS[nombre]} no tiene el bloque -- <parametros> ... -- </parametros>")
    return "SET NOCOUNT ON;\n" + RX_PARAM.sub(PARAMETROS, texto, count=1)


def _fecha(v) -> dt.date:
    return v if isinstance(v, dt.date) and not isinstance(v, dt.datetime) else pd.Timestamp(v).date()


def _ef(num, den) -> float | None:
    try:
        return float(num) / float(den) if den and float(den) > 0 else None
    except (TypeError, ValueError):
        return None


def sin_nombres(df: pd.DataFrame) -> pd.DataFrame:
    """Quita cualquier columna con nombres de personas (defensa extra: las consultas ya no los traen)."""
    return df.drop(columns=[c for c in df.columns if re.search(r"nombre|persona$|engastador$|^personal$", c, re.I)
                            and c not in COLS_PERSONA], errors="ignore")


# ---------------------------------------------------------------- conexión
def _cargar_env() -> None:
    from scm.satelite import _cargar_env as cargar
    cargar()


def _cfg(k: str, defecto: str | None = None) -> str | None:
    return os.environ.get(f"SCM_OPS_{k}") or os.environ.get(f"SCM_VIVO_{k}") or defecto


def configurado() -> bool:
    _cargar_env()
    return bool(_cfg("USER") and _cfg("PASSWORD"))


def _timeout() -> int:
    return int(os.environ.get("SCM_OPS_TIMEOUT", "20"))


def conexion():
    """Conexión de solo lectura. Base por defecto SatelliteCore (las consultas usan nombres de 3 partes)."""
    _cargar_env()
    if not configurado():
        raise OpsError("Sin credenciales SQL: complete SCM_OPS_USER / SCM_OPS_PASSWORD (o SCM_VIVO_*) en .env")
    try:
        import pyodbc
    except ImportError as e:
        raise OpsError("Falta pyodbc (pip install pyodbc) y el ODBC Driver 17/18 for SQL Server") from e
    drivers = sorted(d for d in pyodbc.drivers() if d.startswith("ODBC Driver") and "SQL Server" in d)
    driver = os.environ.get("SCM_SQL_DRIVER") or (drivers[-1] if drivers else "ODBC Driver 17 for SQL Server")
    servidor = _cfg("SERVER", "172.168.60.20")
    base = os.environ.get("SCM_OPS_DATABASE", "SatelliteCore")  # SCM_VIVO_DATABASE apunta a DM_PRODUCCION (torre.*)
    try:
        cn = pyodbc.connect(f"DRIVER={{{driver}}};SERVER={servidor};DATABASE={base};UID={_cfg('USER')};"
                            f"PWD={_cfg('PASSWORD')};ApplicationIntent=ReadOnly;TrustServerCertificate=yes",
                            timeout=_timeout())
    except pyodbc.Error as e:
        raise OpsError(f"No se pudo conectar a {servidor}/{base} en {_timeout()} s ({type(e).__name__}). "
                       "¿VPN/red de planta, usuario o driver ODBC?") from e
    cn.timeout = _timeout()  # timeout de cada consulta: no cuelga la Torre
    return cn


def _decimales_a_float(df: pd.DataFrame) -> pd.DataFrame:
    """pyodbc devuelve decimal.Decimal en columnas numeric/decimal: se pasan a float para operar en pandas."""
    from decimal import Decimal
    for c in df.columns:
        if df[c].dtype == object and df[c].map(lambda v: isinstance(v, Decimal)).any():
            df[c] = pd.to_numeric(df[c], errors="coerce")
    return df


def _ejecutar(cn, nombre: str, desde: dt.date, hasta: dt.date) -> pd.DataFrame:
    cur = cn.cursor()
    try:
        cur.execute(sql(nombre), desde, hasta)
        while cur.description is None and cur.nextset():  # salta conteos/mensajes previos al SELECT
            pass
        if cur.description is None:
            return pd.DataFrame()
        cols = [c[0] for c in cur.description]
        return _decimales_a_float(pd.DataFrame.from_records([tuple(r) for r in cur.fetchall()], columns=cols))
    except Exception as e:
        msg = str(e)
        if "timeout" in msg.lower() or "HYT00" in msg:
            raise OpsError(f"{nombre}: la base no respondió en {_timeout()} s (SCM_OPS_TIMEOUT)") from e
        raise OpsError(f"{nombre}: error SQL ({type(e).__name__}): {msg[:300]}") from e
    finally:
        cur.close()


def consultar(nombre: str, desde, hasta=None, con=None, usar_cache: bool = True) -> pd.DataFrame:
    """DataFrame de la consulta ops `nombre` para [desde, hasta]. Caché en memoria SCM_OPS_TTL segundos."""
    d1 = _fecha(desde)
    d2 = _fecha(hasta) if hasta is not None else d1
    d1, d2 = min(d1, d2), max(d1, d2)
    clave = (nombre, d1, d2)
    ttl = int(os.environ.get("SCM_OPS_TTL", "60"))
    with _lock:
        if usar_cache and clave in _cache and time.time() - _cache[clave][0] < ttl:
            return _cache[clave][1].copy()
    cn = con or conexion()
    try:
        df = _ejecutar(cn, nombre, d1, d2)
    finally:
        if con is None:
            cn.close()
    df = sin_nombres(df)
    with _lock:
        _cache[clave] = (time.time(), df)
        while len(_cache) > 200:
            _cache.pop(next(iter(_cache)))
    return df.copy()


def limpiar_cache() -> None:
    with _lock:
        _cache.clear()


def _nombres(cn, codigos) -> dict:
    """Código -> nombre (PersonaMast). Solo se llama con con_nombres=True."""
    cods = sorted({str(c).strip() for c in codigos if str(c).strip() not in ("", "None", "nan")})
    if not cods:
        return {}
    out = {}
    cur = cn.cursor()
    for i in range(0, len(cods), 500):
        lote = cods[i:i + 500]
        cur.execute("SELECT CAST(Persona AS varchar(20)), RTRIM(NombreCompleto) FROM PROD_UNILENE2.dbo.PersonaMast WITH (NOLOCK) "
                    f"WHERE CAST(Persona AS varchar(20)) IN ({','.join('?' * len(lote))})", *lote)
        out.update({str(a).strip(): b for a, b in cur.fetchall()})
    cur.close()
    return out


def _con_nombres(df: pd.DataFrame, con=None) -> pd.DataFrame:
    cols = [c for c in COLS_PERSONA if c in df]
    if not cols or df.empty:
        return df
    cn = con or conexion()
    try:
        mapa = _nombres(cn, pd.concat([df[c] for c in cols]))
    finally:
        if con is None:
            cn.close()
    for c in cols:
        df[c.replace("cod_", "nombre_")] = df[c].astype(str).str.strip().map(mapa)
    return df


# ---------------------------------------------------------------- funciones para la Torre
def engaste_dia_turno(desde, hasta=None, con=None) -> pd.DataFrame:
    """Engaste por día de Satélite y turno (DIA/NOCHE): cantidad, engastadores, máquinas, eficiencia."""
    df = consultar("engaste_dia_turno", desde, hasta, con)
    if len(df):
        df["fecha"] = pd.to_datetime(df.fecha).dt.date
        df["eficiencia"] = [_ef(a, b) for a, b in zip(df.cantidad_con_estandar, df.cantidad_esperada)]
        # LC_Engaste[Eficiencia] = [Engastes] (ítems PS% con ISTAG) / Σ cantidad esperada
        num = df.cantidad_pbi if "cantidad_pbi" in df.columns else df.cantidad
        df["eficiencia_pbi"] = [_ef(a, b) for a, b in zip(num, df.cantidad_esperada)]
    return df


def engaste_maquina(desde, hasta=None, con=None) -> pd.DataFrame:
    """Engaste por día, turno y máquina (PREE-nn); maquina None = sin máquina válida digitada."""
    df = consultar("engaste_maquina", desde, hasta, con)
    if len(df):
        df["fecha"] = pd.to_datetime(df.fecha).dt.date
        df["eficiencia"] = [_ef(a, b) for a, b in zip(df.cantidad_con_estandar, df.cantidad_esperada)]
        df["eficiencia_pbi"] = [_ef(a, b) for a, b in zip(df.cantidad, df.cantidad_esperada)]  # Σcant/Σesperada (Power BI)
    return df


def engaste_operarios(desde, hasta=None, con=None, con_nombres: bool = False) -> pd.DataFrame:
    df = consultar("engaste_operarios", desde, hasta, con)
    if len(df):
        df["fecha"] = pd.to_datetime(df.fecha).dt.date
        df["eficiencia"] = [_ef(a, b) for a, b in zip(df.cantidad_con_estandar, df.cantidad_esperada)]
        df["eficiencia_pbi"] = [_ef(a, b) for a, b in zip(df.cantidad, df.cantidad_esperada)]  # Σcant/Σesperada (Power BI)
    return _con_nombres(df, con) if con_nombres else df


def probado_probador(desde, hasta=None, con=None, con_nombres: bool = False) -> pd.DataFrame:
    df = consultar("probado_probador", desde, hasta, con)
    return _con_nombres(df, con) if con_nombres else df


def asistencia_area(desde, hasta=None, con=None) -> pd.DataFrame:
    """Asistencia por día, centro de proceso y área (conteos; sin nombres)."""
    df = consultar("asistencia_area", desde, hasta, con)
    if len(df):
        df["fecha"] = pd.to_datetime(df.fecha).dt.date
        df["inasistencia"] = [_ef(i, t - p - v) for i, t, p, v in
                              zip(df.injustificados, df.programados, df.permisos, df.vacaciones)]
    return df


def acondicionado_dia(desde, hasta=None, con=None) -> pd.DataFrame:
    """Acondicionado por día y actividad (record de producción) + digitador de acondicionado (sellado)."""
    df = consultar("acondicionado_dia", desde, hasta, con)
    if len(df):
        df["fecha"] = pd.to_datetime(df.fecha).dt.date
        df["eficiencia"] = [_ef(a, b) for a, b in zip(df.cantidad_con_estandar, df.cantidad_esperada)]
        df["eficiencia_pbi"] = [_ef(a, b) for a, b in zip(df.cantidad, df.cantidad_esperada)]  # Σcant/Σesperada (Power BI)
        df["merma_pct"] = [_ef(m, m + c) for m, c in zip(df.merma.fillna(0), df.cantidad.fillna(0))]
    return df


def pendiente_produccion(desde, hasta=None, con=None) -> pd.DataFrame:
    df = consultar("pendiente_produccion", desde, hasta, con)
    if len(df):
        df["fecha"] = pd.to_datetime(df.fecha).dt.date
    return df


def pedidos_ingresados(desde, hasta=None, con=None) -> pd.DataFrame:
    return consultar("pedidos_ingresados", desde, hasta, con)


def entregado_almacen(desde, hasta=None, con=None) -> pd.DataFrame:
    """Kardex: PRODUCIDA_CC (ingreso a control de calidad) y ENTREGADA_ALMACEN (CC -> almacenes PT) por día."""
    df = consultar("entregado_almacen", desde, hasta, con)
    if len(df):
        df["fecha"] = pd.to_datetime(df.fecha).dt.date
    return df


def tiempos_activacion(desde, hasta=None, con=None) -> pd.DataFrame:
    return consultar("tiempos_activacion", desde, hasta, con)


def resumen_tiempos(df: pd.DataFrame) -> dict:
    """Promedio por pedido del máximo de días (igual que las medidas «Tiempo ...» de Tiempos PCP)."""
    if df is None or df.empty:
        return {}
    out = {}
    for c in ("dias_pedido_activacion", "dias_activacion_loteo", "dias_loteo_entrega", "dias_pedido_entrega"):
        s = pd.to_numeric(df[c], errors="coerce")
        por_pedido = s.groupby(df.pedido).max().dropna()
        out[c] = round(float(por_pedido.mean()), 1) if len(por_pedido) else None
    out["pedidos"] = int(df.pedido.nunique())
    return out


def resumen_hoy(fecha=None, con=None) -> dict:
    """Dict listo para el tablero: por área -> hicimos, personas presentes, eficiencia (todo calculado aquí)."""
    f = _fecha(fecha or dt.date.today())
    cn = con or conexion()
    try:
        eng = engaste_dia_turno(f, f, cn)
        maq = engaste_maquina(f, f, cn)
        mer = consultar("merma_engaste", f, f, cn)
        aco = acondicionado_dia(f, f, cn)
        asi = asistencia_area(f, f, cn)
        ent = entregado_almacen(f, f, cn)
        pen = pendiente_produccion(f, f, cn)
    finally:
        if con is None:
            cn.close()

    def presentes(proc):
        a = asi[asi.proceso_scm.isin(proc)] if len(asi) else asi
        return {"presentes": int(a.asistio.sum()) if len(a) else 0, "programados": int(a.programados.sum()) if len(a) else 0,
                "faltas_injustificadas": int(a.injustificados.sum()) if len(a) else 0,
                "vacaciones": int(a.vacaciones.sum()) if len(a) else 0, "permisos": int(a.permisos.sum()) if len(a) else 0}

    areas = {}
    cant = float(eng.cantidad.sum()) if len(eng) else 0.0
    ef = _ef(eng.cantidad_con_estandar.sum(), eng.cantidad_esperada.sum()) if len(eng) else None
    merma = _ef(mer.merma.sum(), mer.merma.sum() + mer.cantidad.sum()) if len(mer) else None
    con_maq = maq[maq.maquina.notna()] if len(maq) else maq
    n_maq = int(con_maq.maquina.nunique()) if len(con_maq) else 0
    uso = _ef(con_maq.minutos.sum() / 60.0, n_maq * HORAS_TURNO) if n_maq else None
    p_eng = presentes(["ENGASTE", "PROBADO"])
    areas["ENGASTE"] = {
        "hicimos": cant, "unidad": "und engastadas (día Satélite 07:00–06:59)",
        "por_turno": {t: float(g.cantidad.sum()) for t, g in eng.groupby("turno")} if len(eng) else {},
        "personas_presentes": p_eng["presentes"], "asistencia": p_eng,
        "engastadores_con_registro": int(eng.engastadores.sum()) if len(eng) else 0,
        "eficiencia": ef, "merma_pct": merma, "maquinas": n_maq, "uso_maquinas": uso,
        "disponibilidad_maquinas": _ef(n_maq, MAQUINAS_PBI),
        "oee": ef * uso * (1 - (merma or 0)) if ef is not None and uso is not None else None,
        "und_persona": cant / p_eng["presentes"] if p_eng["presentes"] else None,
        "ultimo_registro": str(eng.ultimo_registro.max())[:16] if len(eng) else None}
    rp = aco[aco.fuente == "RECORD_PRODUCCION"] if len(aco) else aco
    dig = aco[aco.fuente == "DIGITADOR_ACONDICIONADO"] if len(aco) else aco
    p_aco = presentes(["ACONDICIONADO"])
    areas["ACONDICIONADO"] = {
        "hicimos": float(rp.cantidad.sum()) if len(rp) else 0.0, "unidad": "und (record de producción, día digitado)",
        "por_actividad": {a: float(g.cantidad.sum()) for a, g in rp.groupby("actividad")} if len(rp) else {},
        "sellado_digitador_neto": float(dig.cantidad_neta.sum()) if len(dig) else None,
        "personas_presentes": p_aco["presentes"], "asistencia": p_aco,
        "eficiencia": _ef(rp.cantidad_con_estandar.sum(), rp.cantidad_esperada.sum()) if len(rp) else None,
        "merma_pct": _ef(rp.merma.sum(), rp.merma.sum() + rp.cantidad.sum()) if len(rp) else None}
    for proc in ("ENCAJADO", "SECADO_SELLADO"):
        p = presentes([proc])
        areas[proc] = {"hicimos": None, "personas_presentes": p["presentes"], "asistencia": p, "eficiencia": None}
    return {
        "fecha": str(f), "generado": dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "fuente": "SQL en vivo 172.168.60.20 (sql/ops)", "ttl_seg": int(os.environ.get("SCM_OPS_TTL", "60")),
        "areas": areas,
        "producida_cc": float(ent.loc[ent.movimiento == "PRODUCIDA_CC", "cantidad"].sum()) if len(ent) else 0.0,
        "entregada_almacen": float(ent.loc[ent.movimiento == "ENTREGADA_ALMACEN", "cantidad"].sum()) if len(ent) else 0.0,
        "pendiente_produccion": float(pen.pendiente_al_cierre.iloc[-1]) if len(pen) else None,
        "notas": ["Engaste: día de Satélite (07:00–06:59); Power BI usa día calendario (ver docs/16).",
                  "Personas presentes = marcaron en el reloj ese día calendario (asignación de Satélite).",
                  "Eficiencia = Σcantidad con estándar / Σcantidad esperada; nunca se promedian eficiencias."],
    }


# ---------------------------------------------------------------- CLI
def probar(desde: dt.date, hasta: dt.date) -> int:
    print(f"ops en vivo · {desde}..{hasta} · servidor {_cfg('SERVER', '172.168.60.20')} · timeout {_timeout()} s")
    cn = conexion()
    fallos = 0
    try:
        for nombre in CONSULTAS:
            t = time.time()
            try:
                df = consultar(nombre, desde, hasta, cn, usar_cache=False)
                print(f"  OK  {nombre:<24} {len(df):>6} filas  {time.time() - t:5.1f} s")
            except OpsError as e:
                fallos += 1
                print(f"  ERR {nombre:<24} {e}")
        print("\nEngaste por día: ops (día Satélite) vs SP oficial vs corte Power BI (día calendario)")
        eng = engaste_dia_turno(desde, hasta, cn)
        pbi = consultar("engaste_corte_powerbi", desde, hasta, cn)
        try:
            from scm import satelite
            sp = satelite.reporte_sp(desde, hasta, con=cn)
            sp_dia = sp.groupby(pd.to_datetime(sp.FechaEngaste).dt.date).Cantidad.sum() if len(sp) else pd.Series(dtype=float)
        except Exception as e:  # sin EXECUTE sobre el SP
            print("  (SP no disponible:", type(e).__name__, ")")
            sp_dia = pd.Series(dtype=float)
        tab = eng.pivot_table(index="fecha", columns="turno", values="cantidad", aggfunc="sum").fillna(0)
        tab["ops_total"] = tab.sum(axis=1)
        tab["sp_satelite"] = sp_dia.reindex(tab.index)
        if len(pbi):
            tab["powerbi_calendario"] = pbi.assign(fecha=pd.to_datetime(pbi.fecha).dt.date).set_index("fecha").cantidad.reindex(tab.index)
        print(tab.astype("Int64").to_string())
        asi = asistencia_area(desde, hasta, cn)
        if len(asi):
            print("\nAsistencia (asistió) por día y proceso:")
            print(asi.pivot_table(index="fecha", columns="proceso_scm", values="asistio", aggfunc="sum").fillna(0).astype(int).to_string())
    finally:
        cn.close()
    return 1 if fallos else 0


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description="Consultas operativas en vivo (sql/ops)")
    ap.add_argument("--probar", action="store_true", help="ejecuta todas las consultas y concilia el engaste")
    ap.add_argument("--desde")
    ap.add_argument("--hasta")
    ap.add_argument("--resumen", action="store_true", help="imprime resumen_hoy(--hasta)")
    a = ap.parse_args()
    if not configurado():
        print("Sin credenciales: complete SCM_OPS_USER / SCM_OPS_PASSWORD (o SCM_VIVO_*) en .env")
        return 2
    hasta = dt.date.fromisoformat(a.hasta) if a.hasta else dt.date.today()
    desde = dt.date.fromisoformat(a.desde) if a.desde else hasta - dt.timedelta(days=6)
    try:
        if a.resumen:
            import json
            print(json.dumps(resumen_hoy(hasta), ensure_ascii=False, indent=2, default=str))
            return 0
        return probar(desde, hasta) if a.probar else (ap.print_help() or 0)
    except OpsError as e:
        print("ERROR:", e)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
