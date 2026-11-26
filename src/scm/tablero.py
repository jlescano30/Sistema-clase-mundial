"""Tablero «Meta 05/01»: la pantalla principal para Gerencia y líderes de área (dashboard/tablero.html).

Una sola respuesta JSON (GET /api/tablero) con:
  meta        9,064,608 = México 5,764,608 + regulares nov 1,600,000 + dic 1,700,000: vamos (entregado PT) y falta
  alerta      semáforo y frase corta (ayer vs meta, requerido por día)
  flujo       por etapa (engaste → enrollado → acondicionado → esterilizado → PT): hecho desde el 02/11 y lo que falta
  areas       por líder de área: día por día debimos / hicimos / personas / und por persona / eficiencia / brecha,
              y cuánto debe hacer HOY para llegar
  backlog     foto del PCP: qué va (en fabricación) y qué no va (sin MP, control de calidad, por lotear, stand by)
  asistencia  personas por área (Hub / captura / foto de Producción)
  parte       parte diario del asistente (scm.parte)
  simulacion  parámetros, real de Satélite y lo necesario para la simulación diaria 02/11–05/01 (scm.simulacion)
Todo determinista: sale del Gold y de la foto del PCP. Si existe la BD del PCP (scm.pcp_db), su registro por área
completa los días y áreas que el Gold no trae (etiquetado, troquelado...).

Uso: python -m scm.tablero --salida data/gold/tablero.html     (HTML autocontenido con los datos)
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import math
import time
from pathlib import Path

import pandas as pd

from scm import ciclo_e2e, metas, monitor, parte, simulacion
from scm.store import GoldStore, registros

ROOT = Path(__file__).resolve().parents[2]
WEB = ROOT / "dashboard"
_M = metas.DEFECTO  # 01.Original · Resumen (scm.metas); en datos() se relee del Excel si está en la carpeta
META = {"total": metas.TOTAL_DEFECTO, "mexico": _M["mexico"], "reg_nov": _M["nov_nac"] + _M["nov_exp"],
        "reg_dic": _M["dic_nac"] + _M["dic_exp"], "imprevistos": _M["imprevistos"]}
# Engaste por hora (Simulador engaste.xlsx): dado redondo (Napo 450) 2 300 y dado cuadrado (Napo 476) 3 300 engastes por
# máquina en 8.5 h efectivas; 9 horas de trabajo por turno (almuerzo 12–13).
# Turno noche (T2): Napo 450 13 máquinas, Napo 476 0 (05.Engaste, hoja Datos, 13/11).
# Plan = TODAS las máquinas (25 + 19 → 127 270 en T1 = «Capacidad Total» del simulador); la brecha muestra lo que se pierde
# porque no trabajan todas o rinden menos. Inoperativas: se pueden indicar en la pantalla (0 por defecto).
ENGASTE_HORA = {"p1_total": 25, "p1_inoperativas": 0, "p2_total": 19, "p2_inoperativas": 0, "noche_p1": 13, "noche_p2": 0,
                "und_dia_redondo": 2300, "und_dia_cuadrado": 3300, "horas_efectivas": 8.5,
                "dia_ini": 7, "dia_fin": 17, "almuerzo": 12, "noche_ini": 19, "noche_fin": 5, "refrigerio_noche": 0,
                "sabado": 0, "domingo": 0,   # 1 = ese día tiene plan (T1 y el T2 que empieza esa noche)
                "alerta": 0.90}
GRUPO_AREA = (("NOCHE", "Turno noche"), ("450", "Planta 1 · Napo 450"), ("476", "Planta 2 · Napo 476"))
# Áreas con dueño. etapa_gold: de dónde sale el real; lead: días calendario que el área debe terminar antes del PT (04/01)
# Flujo de fabricación (FlujoFabricacionSutura.png): engastar -> acondicionar (enrollado, ensobrado, etiquetado, sellado)
# -> esterilizar -> secado -> encajado -> control de calidad. Una tarjeta por líder; «subs» = columnas extra del día a día.
AREAS = [
    {"id": "engaste", "nombre": "Engaste", "etapa": "ENGASTE", "proceso": "ENGASTE", "lead": 8, "falta": "falta_engastar",
     "subs": ["Probado", "Listado Satélite"]},
    {"id": "acondicionado", "nombre": "Acondicionado", "etapa": "ACONDICIONADO", "proceso": "ENROLLADO_ENSOBRADO", "lead": 5,
     "falta": "falta_enrollar", "subs": ["Enrollado", "Ensobrado", "Etiquetado", "Sellado (Satélite)", "Merma sobre", "Power BI"]},
    {"id": "esterilizado", "nombre": "Esterilizado", "etapa": "ESTERILIZADO", "proceso": "ESTERILIZADO", "lead": 3,
     "falta": "falta_encajar", "subs": ["Ciclos", "Contenedores"]},
    {"id": "secado", "nombre": "Secado", "etapa": "SECADO", "proceso": "SECADO", "lead": 2, "falta": "falta_encajar",
     "subs": ["Ciclos", "Bandejas"]},
    {"id": "pt", "nombre": "Producto terminado (encajado)", "etapa": "ENCAJADO", "proceso": "ENCAJADO", "lead": 0,
     "falta": "falta_encajar", "subs": ["Caja final (PCP)", "Producido a CC"]},
]


def _ahora() -> dt.datetime:
    """Hora de Lima aunque el contenedor o el servidor estén en UTC (el día de Satélite cambia a las 07:00 de Lima)."""
    try:
        from zoneinfo import ZoneInfo
        return dt.datetime.now(ZoneInfo("America/Lima")).replace(tzinfo=None)
    except Exception:
        return dt.datetime.now()


def _num(v) -> float | None:
    try:
        f = float(v)
        return None if math.isnan(f) else f
    except (TypeError, ValueError):
        return None


def _pcp_programa(hoy: dt.date, dias: int = 14) -> dict:
    """Programa del día que registra PCP en /pcp (vigente, sin anulados): {fecha: {etapa: {total, canales{...}}}}.
    Manda sobre el Excel 05 y la capacidad de máquinas para el plan del día. Nunca tumba el tablero."""
    try:
        from scm import pcp_db
        filas = pcp_db.programa(hoy - dt.timedelta(days=dias), hoy + dt.timedelta(days=1))
    except Exception as ex:
        return {"ok": False, "error": str(ex)[:200], "dias": {}}
    out: dict = {}
    for f in filas:
        if f.get("cantidad") is None or f.get("familia_codigo"):
            continue
        e = out.setdefault(str(f["fecha"])[:10], {}).setdefault(f["etapa_codigo"], {"total": None, "canales": {}})
        if f.get("canal_codigo"):
            e["canales"][f["canal_codigo"]] = f["cantidad"]
        else:
            e["total"] = f["cantidad"]
    for et in (e for d in out.values() for e in d.values()):
        if et["total"] is None and et["canales"]:
            et["total"] = sum(et["canales"].values())
    return {"ok": True, "dias": out, "fuente": "Programación PCP (/pcp, tabla programa_dia vigente)"}


def _foto_pcp() -> dict:
    try:
        return json.loads(parte.FOTO_PCP.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _real_etapa(g: dict, foto: dict) -> dict[str, dict]:
    """etapa -> {fecha: cantidad}. Gold (Satélite / Hub) y, donde falta, el real diario del PCP."""
    out: dict[str, dict] = {}
    cd = g.get("fact_ciclo_dia", pd.DataFrame())
    if len(cd):
        for r in cd.itertuples():
            v = _num(r.real)
            if v:
                out.setdefault(r.etapa, {})[pd.to_datetime(r.fecha).date()] = v
    sd = g.get("fact_semana_dia", pd.DataFrame())
    if len(sd):
        e = sd[sd.etapa == "ENROLLADO"].assign(f=pd.to_datetime(sd.fecha).dt.date).groupby("f").real.sum()
        for f, v in e.items():
            if v:
                out.setdefault("ENROLLADO", {})[f] = float(v)
    rp = foto.get("real_pcp") or {}
    for etapa, k in (("ACONDICIONADO", "acondicionado"), ("ENCAJADO", "encajado")):
        for f, v in zip(rp.get("fechas", []), rp.get(k, [])):
            d = dt.date.fromisoformat(f)
            if v and not out.get(etapa, {}).get(d):
                out.setdefault(etapa, {})[d] = float(v)
    return out


# Fuente oficial por etapa (las mismas tablas que Capacidad PCP / LC_Acondicionado). Sin fuente = no hay sistema.
FUENTES = {
    "ENGASTE": "Satélite «Listado de engastes» = SP usp_Satelite_ReporteEngasteDigitador con tipo P (TBMEngasteDigitador, "
               "Estado R, Producción; día laborable 07:00–06:59, el turno noche cuenta para el día en que empieza) · "
               "Probado = Satélite «Engastes probados» · personas = asistencia centro 4 · «Listado Satélite» = lo que muestra la "
               "pantalla o el Excel de Satélite, que filtra por la fecha TECLEADA: el turno noche después de las 00:00 suele "
               "teclearse con la fecha siguiente y por eso aparece un día después (22_engaste_listado_satelite.sql)",
    "ACONDICIONADO": "Hicimos = Satélite «Listado de acondicionado» = SP usp_Satelite_ReporteAcondicionadoDigitador con tipo P, "
                     "columna Cantidad (TBMAcondicionadoDigitador, Estado R, TipoProceso P; 14/11: 80,750 en 212 registros) · Power BI "
                     "Capacidad PCP «Enrollado» resta la merma sobre y suma reproceso (14/11: 80,750 − 585 = 80,165) · "
                     "Enrollado / Ensobrado / Etiquetado = Satélite «Record productividad» · personas = asistencia centro 21",
    "ESTERILIZADO": "Satélite «Módulo de Esterilización» (usp_Esterilizacion_Esterilizacion_Listar): unidades de las bolsas "
                    "y bandejas de los ciclos iniciados ese día",
    "SECADO": "Satélite «Módulo de Secado» (usp_Secado_Reporte): unidades de las bandejas de los ciclos iniciados ese día · "
              "personas = asistencia centro 6",
    "ENCAJADO": "Hecho = Entregado (PT) TOTAL de arriba (México + nacional + exportación) = Power BI Capacidad PCP «Cantidad Entregada Almacén» · Kardex NI/CCI · Caja final = encajado del UNIFICADO PCP · "
                "personas = asistencia centro 7",
}
# etapa -> centro de proceso cuya asistencia son sus «Operarios» (Capacidad PCP: Operarios en Engaste = centro 4 completo,
# Operarios en Enrollado = centro 21; encajado = centro 7)
ASISTENCIA_ETAPA = {"ENGASTE": 4, "ACONDICIONADO": 21, "SECADO": 6, "ENCAJADO": 7}
# Eficiencia = la misma medida DAX de Power BI, calculada con los datos de producción (Σ/Σ, nunca promedio de %).
META_EFICIENCIA = 0.65  # meta por área del «Reporte de Producción.xlsx» (columna Metas, hoja Producción- Eficiencia)
EFICIENCIA_PBI = {
    "ENGASTE": "Eficiencia = Σ unidades con estándar ÷ Σ cantidad esperada (minutos × und/h teórica de AlambresBonoCP ÷ 60); igual que Grafana corregido (LC_Engaste suma también las unidades sin estándar y da más)",
    "ACONDICIONADO": "LC_Acondicionado · Eficiencia = Σ cantidad ÷ Σ cantidad esperada del record de producción "
                     "(segundos netos ÷ segundos estándar de tiemposAcond_Det)",
}
SIN_EFICIENCIA = "Power BI no tiene medida de eficiencia para esta área (no hay estándar de tiempo en producción)"


_SIN_RED = {"hasta": 0.0, "error": None}


def _vivo(desde: dt.date, hasta: dt.date, g: dict) -> dict:
    """Todo directo de producción (scm.ops, solo lectura, una sola conexión). Vacío si no hay VPN / credenciales.

    real {etapa: {fecha: cant}} · pres {(etapa, fecha): personas} · sub {etapa: {columna: {fecha: valor}}} · colas {etapa: foto}
    pt_seg {segmento: {fecha: cant}} (PT entregado por lote cruzado con el PCP: OF -> LICITACION_MX / REGULAR)."""
    out = {"real": {}, "pres": {}, "sub": {}, "colas": {}, "anomalias": [], "pt_seg": {}, "efic": {}, "asistencia": pd.DataFrame(),
           "engaste_hora": pd.DataFrame(), "engaste_turno": pd.DataFrame(), "ciclo": pd.DataFrame(), "avance_of": pd.DataFrame(), "flujo": pd.DataFrame(), "ciclo_e2e": pd.DataFrame(), "mx_claves": pd.DataFrame(), "mx_faltantes": pd.DataFrame(), "kardex": pd.DataFrame(), "engaste_listado": pd.DataFrame(), "backlog_ped": pd.DataFrame(), "pt_lote": pd.DataFrame(), "engaste_pt": pd.DataFrame(), "esteril": pd.DataFrame(), "secado_df": pd.DataFrame(), "avisos": [], "ok": False, "error": None,
           "hora": _ahora().strftime("%d/%m %H:%M")}
    if _SIN_RED["hasta"] > time.time():  # sin red hace poco: no esperar otra vez el timeout de conexión en cada clic
        out["error"] = _SIN_RED["error"]
        return out
    try:
        from scm import ops, semana
        if not ops.configurado():
            out["error"] = "Sin credenciales SCM_OPS_* / SCM_VIVO_* en .env"
            return out
        import socket  # prueba rápida del puerto: sin VPN el driver ODBC tarda hasta ~40 s en rendirse
        srv = str(ops._cfg("SERVER") or "172.168.60.20").split("\\")[0].split(",")[0]
        try:
            socket.create_connection((srv, 1433), timeout=2).close()
        except OSError:
            raise ops.OpsError(f"No se pudo conectar a {srv}:1433 (¿VPN / red de planta?)")
        cn = ops.conexion()
        try:
            # = SP usp_Satelite_ReporteEngasteDigitador 'P' (Listado de engastes): día 07:00–06:59, Estado R, Producción
            eg = ops.consultar("engaste_dia_turno", desde, hasta, cn)
            ac = ops.consultar("acondicionado_dia", desde, hasta, cn)
            en = ops.consultar("entregado_almacen_lote", desde, hasta, cn)
            asi = ops.consultar("asistencia_area", desde, hasta, cn)
            es = ops.consultar("esterilizacion_dia", desde, hasta, cn)
            se = ops.consultar("secado_dia", desde, hasta, cn)
            pr = ops.consultar("probado_dia", desde, hasta, cn)
            kx = ops.consultar("entregado_almacen", desde, hasta, cn)
            ce = ops.consultar("cola_esterilizacion", hasta, hasta, cn, usar_cache=False)
            cs = ops.consultar("cola_secado", hasta, hasta, cn, usar_cache=False)
            for clave, nombre, d1, cache in (("engaste_hora", "engaste_hora", hasta - dt.timedelta(days=6), False),
                                             ("ciclo", "ciclo_vida_of", parte.INICIO, True),
                                             ("flujo", "flujo_proyecto", FLUJO_DESDE, True),
                                             ("ciclo_e2e", "ciclo_pedido_of", CICLO_DESDE, True),
                                             ("mx_claves", "mexico_claves", hasta, True),
                                             ("mx_faltantes", "mexico_faltantes", hasta, True),
                                             ("engaste_listado", "engaste_listado_satelite", desde, True),
                                             ("backlog_ped", "backlog_pedidos", parte.INICIO, True),
                                             ("engaste_pt", "engaste_planta_turno", parte.INICIO, True)):
                try:
                    out[clave] = ops.consultar(nombre, d1, hasta, cn, usar_cache=cache)
                except Exception as ex:  # una consulta lenta no tumba el tablero
                    out["avisos"].append(f"{nombre}: {str(ex)[:150]}")
        finally:
            cn.close()
        real, pres, efic, sub = out["real"], out["pres"], out["efic"], out["sub"]
        out["esteril"], out["secado_df"], out["kardex"] = es, se, kx

        def _sub(etapa, nombre, df, col, fecha="fecha"):
            if len(df):
                for f, v in df.assign(_f=pd.to_datetime(df[fecha]).dt.date).groupby("_f")[col].sum().items():
                    if _num(v):
                        sub.setdefault(etapa, {}).setdefault(nombre, {})[f] = float(v)
        if len(eg):
            eg = eg.assign(f=pd.to_datetime(eg.fecha).dt.date)
            out["engaste_turno"] = eg
            for f, v in eg.groupby("f").cantidad.sum().items():
                if v:
                    real.setdefault("ENGASTE", {})[f] = float(v)
            # Eficiencia = unidades CON estándar ÷ cantidad esperada (las unidades sin estándar no tienen tiempo esperado;
            # sumarlas en el numerador, como LC_Engaste, la infla: noviembre 60 % en vez de 52 %). Igual que Grafana corregido.
            num = "cantidad_con_estandar" if "cantidad_con_estandar" in eg.columns else "cantidad"
            for f, r in eg.groupby("f")[[num, "cantidad_esperada"]].sum().iterrows():
                efic[("ENGASTE", f)] = (_num(r[num]) or 0.0, _num(r.cantidad_esperada) or 0.0)
        _sub("ENGASTE", "Probado", pr, "cantidad_probada")
        _sub("ENGASTE", "Listado Satélite", out["engaste_listado"], "cantidad", fecha="fecha_tecleada")
        rp = ac[ac.fuente == "RECORD_PRODUCCION"] if len(ac) else ac
        if len(rp):  # LC_Acondicionado[Eficiencia]: todas las actividades del record (ENR, ENS, ALU, ETI)
            rp = rp.assign(f=pd.to_datetime(rp.fecha).dt.date)
            for f, r in rp.groupby("f")[["cantidad", "cantidad_esperada"]].sum().iterrows():
                efic[("ACONDICIONADO", f)] = (_num(r.cantidad) or 0.0, _num(r.cantidad_esperada) or 0.0)
            _sub("ACONDICIONADO", "Enrollado", rp[rp.actividad == "Enrollado"], "cantidad")
            _sub("ACONDICIONADO", "Ensobrado", rp[rp.actividad.isin(["Ensobrado", "Ensobrado AluPol"])], "cantidad")
            _sub("ACONDICIONADO", "Etiquetado", rp[rp.actividad == "Etiquetado AluPol"], "cantidad")
        dg = ac[ac.fuente == "DIGITADOR_ACONDICIONADO"] if len(ac) else ac
        if len(dg):
            # Hicimos = pantalla de Satélite con filtro Producción (Cantidad, sin restar merma); Power BI va en su columna
            col = "cantidad_produccion" if "cantidad_produccion" in dg.columns else "cantidad"
            _sub("ACONDICIONADO", "Sellado (Satélite)", dg,
                 "cantidad_produccion" if "cantidad_produccion" in dg.columns else "cantidad")  # filtro «Producción»
            _sub("ACONDICIONADO", "Merma sobre", dg, "merma")
            _sub("ACONDICIONADO", "Power BI", dg, "cantidad_neta")
            for r in dg.assign(f=pd.to_datetime(dg.fecha).dt.date).itertuples():
                if _num(getattr(r, col)):
                    real.setdefault("ACONDICIONADO", {})[r.f] = real.get("ACONDICIONADO", {}).get(r.f, 0.0) + float(getattr(r, col))
                if _num(getattr(r, "registros_merma_anomala", 0)):
                    de_mas = float(r.cantidad_neta_corregida) - float(r.cantidad_neta)
                    out["anomalias"].append(
                        f"Sellado {r.f:%d/%m}: {int(r.registros_merma_anomala)} registro(s) con merma de sobre mayor que su "
                        f"cantidad; Power BI muestra {de_mas:,.0f} und de menos ese día (este tablero usa la Cantidad de Satélite). "
                        "Corregir en Satélite > Acondicionado digitador.")
        # Esterilizado y secado: unidades de Satélite (antes solo ciclos)
        for etapa, df, extra in (("ESTERILIZADO", es, (("Ciclos", "ciclos"), ("Contenedores", "contenedores"))),
                                 ("SECADO", se, (("Ciclos", "ciclos"), ("Bandejas", "bandejas")))):
            _sub(etapa, "_", df, "cantidad")
            real[etapa] = sub.get(etapa, {}).pop("_", {})
            for nombre, c in extra:
                _sub(etapa, nombre, df, c)
        if len(kx):
            _sub("ENCAJADO", "Producido a CC", kx[kx.movimiento == "PRODUCIDA_CC"], "cantidad")
        for etapa, df, n in (("ESTERILIZADO", ce, "contenedores"), ("SECADO", cs, "bolsas")):
            if len(df):  # foto actual de lo que espera entrar a la etapa (mismas pantallas «Recoger» / «Pendientes»)
                out["colas"][etapa] = {"cantidad": float(pd.to_numeric(df.cantidad).sum()),
                                       "contenedores": int(pd.to_numeric(df[n]).sum()),
                                       "detalle": registros(df)}
        if len(en):
            en["f"] = pd.to_datetime(en.fecha).dt.date
            for f, v in en.groupby("f").cantidad.sum().items():
                if v:
                    real.setdefault("ENCAJADO", {})[f] = float(v)
            en["seg"] = _segmento_pt(en, g)
            out["pt_lote"] = en
            for (f, s), v in en.groupby(["f", "seg"]).cantidad.sum().items():
                out["pt_seg"].setdefault(s, {})[f] = float(v)
        if len(asi):
            asi["f"] = pd.to_datetime(asi.fecha).dt.date
            out["asistencia"] = asi
            for (f, c), v in asi.groupby(["f", "id_centro_proceso"]).asistio.sum().items():
                for etapa, centro in ASISTENCIA_ETAPA.items():
                    if int(c) == centro and v:
                        pres[(etapa, f)] = float(v)
        out["ok"] = True
    except Exception as ex:  # sin VPN / BD caída: se queda con el Gold
        out["error"] = str(ex)[:300]
        if "conectar" in out["error"]:
            _SIN_RED.update(hasta=time.time() + 60, error=out["error"])
        print(f"[tablero] producción en vivo no disponible: {ex}")
    return out


def _segmento_of(g: dict) -> dict:
    """OF -> LICITACION_MX / EXPORTACION / NACIONAL (canal del PCP; licitaciones no México cuentan como nacional)."""
    from scm import semana
    seg = semana.mapa_segmento(g)
    canal = {}
    for k in ("plan_pcp_of", "lotes_pcp"):  # el PCP vigente pisa a la BD antigua
        t = g.get(k)
        if t is not None and len(t) and {"orden_fabricacion", "canal"} <= set(t.columns):
            canal.update(zip(t.orden_fabricacion.astype(str).str.strip(), t.canal.astype(str)))
    out = {}
    for of_, s_ in seg.items():
        if s_ == "LICITACION_MX":
            out[of_] = s_
        else:
            out[of_] = "EXPORTACION" if metas._txt(canal.get(of_, "")).startswith("export") else "NACIONAL"
    return out


PROYECTO_SEG = {"MEX": "LICITACION_MX", "EXP": "EXPORTACION", "NAC": "NACIONAL"}
CICLO_DESDE = dt.date(2026, 10, 1)  # ciclo E2E: pedidos preparados desde el 01/10 (los de nov se cargan en oct) + lista 86
FLUJO_DESDE = dt.date(2026, 11, 1)   # el flujo por proyecto arranca como los reportes de Satélite (01/11)


def _segmento_pt(en: pd.DataFrame, g: dict) -> pd.Series:
    """Segmento del PT por lote. Regla oficial de Satélite (columna proyecto de 14_entregado_almacen_lote.sql):
    México = pedido en TBDConfiguracion 86 'PEDIDO', exportación = lote PE…, nacional = el resto.
    Sin esa columna (SQL antiguo) vuelve a la regla anterior: PCP + código de cliente."""
    if "proyecto" in en:
        p = en.proyecto.astype(str).str.strip().str.upper().map(PROYECTO_SEG)
        if p.notna().any():
            return p.fillna("NACIONAL")
    seg = en.lote.astype(str).str.strip().map(_segmento_of(g)).fillna("SIN_OF_EN_PCP")
    return _mexico_por_cliente(en.assign(seg=seg), "seg")


def _mexico_por_cliente(df: pd.DataFrame, col: str) -> pd.Series:
    """OF que aún no están en el PCP (el segmento sale de producción, no de nombres): si su cliente (código del ERP, sin nombre) es uno de los clientes de las OF que el PCP
    marca como México (Birmex / Insomed / Impoexpo), también es México. Se aprende de los mismos datos en cada consulta;
    SCM_CLIENTES_MX="123,456" agrega códigos a mano."""
    import os
    seg = df[col].copy()
    if "cliente_id" not in df:
        return seg
    cid = pd.to_numeric(df.cliente_id, errors="coerce")
    ids = set(cid[seg == "LICITACION_MX"].dropna().astype(int))
    ids |= {int(x) for x in os.environ.get("SCM_CLIENTES_MX", "").replace(";", ",").split(",") if x.strip().isdigit()}
    seg[(seg == "SIN_OF_EN_PCP") & cid.isin(ids)] = "LICITACION_MX"
    if "tipo_ref" in df:  # el resto de OF nuevas: tipo de la OF en el ERP (EP_ProgramacionLote.ReferenciaTipo)
        tr = df.tipo_ref.astype(str).str.strip().str.upper()
        sin = seg == "SIN_OF_EN_PCP"
        seg[sin & (tr == "EXP")] = "EXPORTACION"
        seg[sin & tr.isin(["LIC", "NOR", "STP", "VTH"])] = "NACIONAL"
    return seg


def _grupo_area(area: str) -> str:
    a = str(area or "").upper()
    for clave, nombre in GRUPO_AREA:
        if clave in a:
            return nombre
    return "Otros (especialidad, líder, digitación)"


def _engaste_hora(viv: dict, hoy: dt.date) -> dict:
    """Engaste probado por hora y planta (TBDEngasteAvances) + personal de engaste por área (asignación de Satélite)."""
    eh = viv.get("engaste_hora", pd.DataFrame())
    dias = {}
    if len(eh):
        eh = eh.assign(f=pd.to_datetime(eh.fecha).dt.date.astype(str))
        for f, x in eh.groupby("f"):
            h = x[x.hora.notna()]
            horas = []
            if len(h):
                piv = h.pivot_table(index="hora", columns="grupo", values="cantidad", aggfunc="sum").fillna(0)
                maq = h.pivot_table(index="hora", columns="grupo", values="maquinas", aggfunc="sum").fillna(0)
                horas = [{"hora": int(i), "real": {k: float(v) for k, v in r.items() if v},
                          "maquinas": {k: int(v) for k, v in maq.loc[i].items() if v}} for i, r in piv.iterrows()]
            d = x[x.hora.isna()]
            dias[f] = {"horas": horas, "dia": {r.grupo: {"cantidad": float(r.cantidad), "maquinas": int(r.maquinas),
                                                          "engastadores": int(r.engastadores)} for r in d.itertuples()}}
    personas = []
    asi = viv.get("asistencia", pd.DataFrame())
    if len(asi) and "f" in asi:
        a = asi[(asi.id_centro_proceso == 4) & (asi.f <= hoy) & (asi.f >= hoy - dt.timedelta(days=7))]
        if len(a):
            for r in a.itertuples():  # todos los días de la semana: la pantalla muestra el día elegido
                personas.append({"fecha": str(r.f), "area": str(r.area), "grupo": _grupo_area(r.area),
                                 "probado": "PROBADO" in str(r.area).upper(), "programados": int(r.programados),
                                 "asistio": int(r.asistio), "falto": int(r.falto), "vacaciones": int(r.vacaciones),
                                 "permisos": int(r.permisos), "injustificados": int(r.injustificados)})
    return {"dias": dias, "parametros": ENGASTE_HORA, "personas": personas,
            "fuente": "Satélite en vivo: engaste probado por hora (TBDEngasteAvances, lo registra el probador). Turno = área "
                      "asignada ese día (Asignación de personal): T1 = Napo 450 / Napo 476, T2 = turno 2 noche. En T2 la planta "
                      "sale de la máquina (donde más se usó de día en 21 días). El digitador de engaste (cifra de Power BI) se "
                      "carga en la madrugada siguiente, por eso el día en curso se sigue con el probado."}


ETAPAS_CICLO = [("plan", "Plan de las OF (ERP)"), ("dispensado", "Dispensado"), ("engastado", "Engastado"),
                ("acondicionado", "Acondicionado"), ("esterilizado", "Esterilizado"), ("secado", "Secado (absorbibles)"),
                ("en_cc", "En control de calidad"), ("pt", "PT parcial de OF abiertas")]


PESO_DEFECTO = {5: 0.25, 6: 0.20}   # sábado 25 %, domingo 20 %; lunes a viernes 100 %
SEGMENTOS = [  # combo de «Debimos vs hicimos»: (id, nombre, segmentos de OF, inicio, fin del PT)
    ("mexico", "Proyecto México · 1.ª entrega", ["LICITACION_MX"], parte.INICIO, parte.FIN_PT),
    ("nov_nac", "Noviembre · nacional", ["NACIONAL", "SIN_OF_EN_PCP"], dt.date(2026, 11, 1), dt.date(2026, 11, 30)),
    ("nov_exp", "Noviembre · exportación", ["EXPORTACION"], dt.date(2026, 11, 1), dt.date(2026, 11, 30)),
    ("dic_nac", "Diciembre · nacional", ["NACIONAL", "SIN_OF_EN_PCP"], dt.date(2026, 12, 1), parte.FIN_PT),
    ("dic_exp", "Diciembre · exportación", ["EXPORTACION"], dt.date(2026, 12, 1), parte.FIN_PT),
]


def _peso(d: dt.date, pesos: dict) -> float:
    return float(pesos[d]) if d in pesos else PESO_DEFECTO.get(d.weekday(), 1.0)


def _pesos_excel(hoy: dt.date) -> dict:
    """Peso de operación del día de 05.Engaste día (hoja Dias); vacío si no está el Excel (se usa la regla)."""
    try:
        from scm import proceso_productivo as pp
        arch = pp.obtener(hoy)["archivos"]
        a = next((x for x in arch if x.get("orden") == "05" and x.get("pesos")), None) or next((x for x in arch if x.get("pesos")), None)
        return dict(a["pesos"]) if a else {}
    except Exception:
        return {}


def _ventana(lead: int, ini: dt.date, fin_pt: dt.date) -> tuple[dt.date, dt.date]:
    """Días en que el área trabaja para un PT entre ini y fin_pt: se adelanta `lead` días (engaste antes que el PT)."""
    i = ini - dt.timedelta(days=lead)
    return max(parte.INICIO, i if ini > parte.INICIO else parte.INICIO), fin_pt - dt.timedelta(days=lead)


def _ventana_cierre(ini: dt.date, fin: dt.date) -> tuple[dt.date, dt.date]:
    """Todas las etapas (engaste, acondicionado, esterilizado, secado, encajado) trabajan hasta el cierre de producción
    (31/12): del 01 al 05/01 quedan 5 días para revisar y liberar antes de la entrega."""
    return max(parte.INICIO, ini), min(fin, parte.CIERRE_PROD)


def _plan(meta: float, real: dict, ini: dt.date, fin: dt.date, hoy: dt.date, pesos: dict) -> dict:
    """Meta de cada día = lo que faltaba al empezar ese día ÷ los días (con su peso) que quedaban hasta el cierre.
    Así la meta de cada día pasado es la que tocaba ese día con el atraso que había; desde hoy, falta × peso ÷ Σ pesos
    que quedan (falta = meta − hecho hasta ayer), y hecho + lo que queda por hacer = meta."""
    dias = [ini + dt.timedelta(days=k) for k in range((fin - ini).days + 1)] if fin >= ini else []
    w = {d: _peso(d, pesos) for d in dias}
    hecho = sum(v for d, v in real.items() if ini <= d < hoy and d <= fin)
    fut = [d for d in dias if d >= hoy]
    wf = sum(w[d] for d in fut)
    falta = max(0.0, meta - hecho)
    deb, antes, resto = {}, 0.0, sum(w.values())
    for d in dias:
        if d < hoy:
            deb[d] = max(0.0, meta - antes) * w[d] / resto if resto else 0.0
            antes += real.get(d) or 0.0
            resto -= w[d]
        else:
            deb[d] = falta * w[d] / wf if wf else 0.0
    return {"dias": dias, "peso": w, "debimos": deb, "hecho": hecho, "falta": falta, "futuro": fut, "peso_restante": wf,
            "base_dia": (falta / wf) if wf else None}


def _resumen_plan(nombre: str, meta: float, pl: dict, real: dict, hoy: dt.date) -> dict:
    filas, acum = [], 0.0
    for d in pl["dias"]:
        h = real.get(d) if d <= hoy else None
        acum += h or 0.0
        deb = pl["debimos"][d]
        filas.append({"fecha": str(d), "peso": pl["peso"][d], "debimos": round(deb), "hicimos": h and round(h),
                      "acum": round(acum) if d <= hoy else None, "pct": (h / deb) if h is not None and deb else None,
                      "brecha": round((h or 0) - deb) if d < hoy or h is not None else None,
                      "en_curso": d >= hoy, "futuro": d > hoy})
    ult = next((f for f in reversed(filas) if not f["en_curso"]), None)
    return {"nombre": nombre, "meta": meta, "hecho": round(pl["hecho"]), "falta": round(pl["falta"]),
            "inicio": str(pl["dias"][0]) if pl["dias"] else None, "fin": str(pl["dias"][-1]) if pl["dias"] else None,
            "hoy_debe": round(pl["debimos"].get(hoy, 0)) if hoy in pl["debimos"] else None,
            "base_dia": pl["base_dia"] and round(pl["base_dia"]), "peso_restante": pl["peso_restante"],
            "dias_restantes": len(pl["futuro"]), "ultimo": ult, "dias": filas}


def _real_por_segmento(viv: dict, g: dict) -> dict:
    """etapa -> segmento -> {fecha: cant}: avance por OF (21_avance_of_dia.sql) cruzado con el UNIFICADO PCP; PT del Kardex."""
    out = {"ENCAJADO": {k: dict(v) for k, v in viv.get("pt_seg", {}).items()}}
    fl = viv.get("flujo", pd.DataFrame())
    if len(fl) and "proyecto" in fl:  # 25_flujo_proyecto.sql: proyecto con la regla de Satélite (lista 86 / OF PE)
        x = fl[fl.proyecto.astype(str).str.strip().isin(list(PROYECTO_SEG))].copy()
        x["seg"] = x.proyecto.astype(str).str.strip().map(PROYECTO_SEG)
        x["f"] = pd.to_datetime(x.fecha).dt.date
        for (e, s_, f), v in x.groupby(["etapa", "seg", "f"]).cantidad.sum().items():
            out.setdefault(e, {}).setdefault(s_, {})[f] = float(v)
        return out
    av = viv.get("avance_of", pd.DataFrame())
    if not len(av):
        return out
    x = av.copy()
    x["of_"] = x.orden_fabricacion.astype(str).str.strip()
    x["seg"] = x.of_.map(_segmento_of(g)).fillna("SIN_OF_EN_PCP")
    cv = viv.get("ciclo", pd.DataFrame())
    if len(cv) and "cliente_id" in cv:  # OF aún sin PCP: México por el código de cliente del ERP (sin nombres)
        cli = dict(zip(cv.orden_fabricacion.astype(str).str.strip(), cv.cliente_id))
        x["cliente_id"] = x.cliente_id.fillna(x.of_.map(cli)) if "cliente_id" in x else x.of_.map(cli)
    if "cliente_id" in x:
        x["seg"] = _mexico_por_cliente(x, "seg")
    x["f"] = pd.to_datetime(x.fecha).dt.date
    for (e, s_, f), v in x.groupby(["etapa", "seg", "f"]).cantidad.sum().items():
        out.setdefault(e, {}).setdefault(s_, {})[f] = float(v)
    return out


def _fch_ok(v) -> bool:
    return v is not None and not (isinstance(v, float) and math.isnan(v)) and not pd.isna(v)


def _ciclo(viv: dict, g: dict) -> dict:
    """Ciclo de vida de las OF abiertas (con movimiento desde el 02/11): cuánto pasó por cada etapa y dónde se acumula."""
    cv = viv.get("ciclo", pd.DataFrame())
    if not len(cv):
        return {"segmentos": [], "ofs": [], "etapas": ETAPAS_CICLO, "fecha": None}
    x = cv.copy()
    for c in ("plan_of", "programado", "engastado", "acondicionado", "esterilizado", "secado", "en_cc", "pt"):
        x[c] = pd.to_numeric(x[c], errors="coerce").fillna(0.0)
    x["plan"] = x.plan_of.where(x.plan_of > 0, x.programado)
    cerr = x[(x.plan > 0) & (x.pt >= 0.98 * x.plan)]
    cerradas = {"ofs": int(len(cerr)), "pt": float(cerr.pt.sum())}  # ya entregaron su plan: salen del cuadro
    x = x[(x.plan > 0) & ~(x.pt >= 0.98 * x.plan)].copy()   # abiertas: aún no entregan su plan a almacén
    x["dispensado"] = x.plan.where(x.fecha_dispensado.notna() | (x.engastado > 0), 0.0)
    seg = _segmento_of(g)
    x["segmento"] = x.orden_fabricacion.astype(str).str.strip().map(seg).fillna("SIN_OF_EN_PCP")
    x["segmento"] = _mexico_por_cliente(x, "segmento")
    cap = lambda a, b: (a - b).clip(lower=0)
    x["por_dispensar"] = x.plan - x.dispensado
    x["por_engastar"] = cap(x.dispensado, x.engastado)
    x["por_acondicionar"] = cap(x.engastado, x.acondicionado)
    x["por_esterilizar"] = cap(x.acondicionado, x.esterilizado)
    x["por_entregar"] = cap(x.esterilizado, x.pt)            # secado + control de calidad + traslado a almacén

    def etapa(r):
        if r.esterilizado > 0:
            return "En control de calidad" if r.en_cc > 0 else "Esterilizado / secado"
        if r.acondicionado > 0:
            return "En acondicionado"
        if r.engastado > 0:
            return "En engaste"
        return "Dispensada" if r.dispensado > 0 else "Programada"
    x["etapa"] = x.apply(etapa, axis=1) if len(x) else []
    nombres = {"LICITACION_MX": "México", "NACIONAL": "Nacional", "EXPORTACION": "Exportación", "SIN_OF_EN_PCP": "Sin OF en el PCP"}
    cols = [k for k, _ in ETAPAS_CICLO] + ["por_dispensar", "por_engastar", "por_acondicionar", "por_esterilizar", "por_entregar"]
    segs = []
    for clave, sub in [("TOTAL", x)] + [(k, x[x.segmento == k]) for k in nombres if (x.segmento == k).any()]:
        segs.append({"id": clave, "nombre": "Total" if clave == "TOTAL" else nombres[clave], "ofs": int(len(sub)),
                     **{c: float(sub[c].sum()) for c in cols},
                     "por_etapa": {str(k): int(v) for k, v in sub.etapa.value_counts().items()}})
    mx = x[x.segmento == "LICITACION_MX"].assign(pend=lambda d: d.plan - d.pt).sort_values("pend", ascending=False).head(15)
    ofs = [{"of": r.orden_fabricacion, "item": r.item, "plan": r.plan, "engastado": r.engastado, "acondicionado": r.acondicionado,
            "esterilizado": r.esterilizado, "en_cc": r.en_cc, "pt": r.pt, "etapa": r.etapa} for r in mx.itertuples()]
    nseg = {"LICITACION_MX": "México", "NACIONAL": "Nacional", "EXPORTACION": "Exportación", "SIN_OF_EN_PCP": "Sin OF en el PCP"}
    fch = lambda v: None if v is None or (isinstance(v, float) and math.isnan(v)) or pd.isna(v) else str(pd.to_datetime(v).date())
    num = lambda v: round(float(v)) if _num(v) else 0
    # recorrido E2E de cada OF abierta (Flujo_Produccion_Suturas.png): para el buscador de la pantalla
    lista = [{"of": str(r.orden_fabricacion), "item": r.item, "segmento": nseg.get(r.segmento, r.segmento), "etapa": r.etapa,
              "plan": num(r.plan), "pasos": [
                  ["Programación", num(r.programado), fch(getattr(r, "fecha_programada", None)), None],
                  ["Dispensación" if _fch_ok(getattr(r, "fecha_dispensado", None)) or not _fch_ok(getattr(r, "fecha_disp_empaque", None))
                   else "Dispensación · solo empaque (ME)", num(r.dispensado),
                   fch(getattr(r, "fecha_dispensado", None)) or fch(getattr(r, "fecha_disp_empaque", None)), None],
                  ["Engaste", num(r.engastado), fch(getattr(r, "fecha_ini_engaste", None)), fch(getattr(r, "fecha_ult_engaste", None))],
                  ["Acondicionado", num(r.acondicionado), fch(getattr(r, "fecha_ini_acond", None)), fch(getattr(r, "fecha_ult_acond", None))],
                  ["Esterilizado", num(r.esterilizado), None, fch(getattr(r, "fecha_esterilizado", None))],
                  ["Secado", num(r.secado), None, fch(getattr(r, "fecha_secado", None))],
                  ["Control de calidad", num(r.en_cc), None, fch(getattr(r, "fecha_cc", None))],
                  ["PT (almacén)", num(r.pt), fch(getattr(r, "fecha_ini_pt", None)), fch(getattr(r, "fecha_ult_pt", None))]]}
             for r in x.itertuples()]
    return {"segmentos": segs, "ofs": ofs, "lista": lista, "etapas": ETAPAS_CICLO, "fecha": str(_ahora().date()),
            "cerradas": cerradas,
            "fuente": "sql/ops/19_ciclo_vida_of.sql: programación (TBDDividirProgramacion), dispensación (TBDDispensacionHistorica), "
                      "engaste (TBMEngasteDigitador), acondicionado y esterilizado (TBMAcondicionadoDigitador + ciclo), secado "
                      "(SecadoRecepcionDet), control de calidad (TBMLOControlCalidad + WH_ControlCalidad) y PT (Kardex). "
                      "Acumulado de la vida de cada OF abierta con movimiento desde el 02/11."}


CLIENTES_MX = {24326}   # código ERP de Impoexpo (Proyecto México); se suman los de las OF México del PCP y SCM_CLIENTES_MX
MX_PEDIDOS_DESDE = dt.date(2026, 11, 1)   # pedidos de México de la 1.ª entrega (05/01): preparados desde esta fecha
SEG_BACKLOG = [("MEXICO", "México"), ("EXPORTACION", "Exportación"), ("NACIONAL", "Nacional"), ("LICITACIONES", "Licitaciones")]


def _backlog_pedidos(viv: dict, hoy: dt.date, meta_mx: float | None = None) -> dict:
    """Backlog en vivo = pedido − entregado a almacén de PT (sql/ops/23_backlog_pedidos.sql), por segmento y fecha requerida.

    Lo entregado de una OF se reparte entre sus líneas de pedido empezando por el más antiguo (no se cuenta dos veces).
    Además valida México: pedidos de la 1.ª entrega cargados en el ERP vs la meta, y de qué pedidos sale el PT México
    que cuenta la Torre."""
    import os
    df = viv.get("backlog_ped")
    if df is None or not len(df):
        return {"ok": False, "fecha": str(hoy)}
    x = df.copy()
    for c in ("pedida", "entregado_of"):
        x[c] = pd.to_numeric(x[c], errors="coerce").fillna(0.0)
    x["fecha_pedido"] = pd.to_datetime(x.fecha_pedido, errors="coerce").dt.date
    x["fecha_requerida"] = pd.to_datetime(x.fecha_requerida, errors="coerce").dt.date
    x["orden_fabricacion"] = [str(v).strip() if v is not None and not pd.isna(v) and str(v).strip() else None
                              for v in x.orden_fabricacion]
    # México por código de cliente (el SQL no lee nombres)
    mx = set(CLIENTES_MX) | {int(v) for v in os.environ.get("SCM_CLIENTES_MX", "").replace(";", ",").split(",") if v.strip().isdigit()}
    pl = viv.get("pt_lote")
    if pl is not None and len(pl) and {"cliente_id", "seg"} <= set(pl.columns):
        mx |= set(pd.to_numeric(pl.loc[pl.seg == "LICITACION_MX", "cliente_id"], errors="coerce").dropna().astype(int))
    x.loc[pd.to_numeric(x.cliente_id, errors="coerce").isin(mx), "segmento"] = "MEXICO"
    # reparto de lo entregado de cada OF entre sus líneas (primero el pedido más antiguo)
    x["entregado"] = 0.0
    con = x.orden_fabricacion.notna()
    if con.any():
        y = x[con].sort_values(["fecha_pedido", "pedido"])
        previo = y.groupby(["orden_fabricacion", "item"]).pedida.cumsum() - y.pedida
        x.loc[y.index, "entregado"] = (y.entregado_of - previo).clip(lower=0).combine(y.pedida, min)
    x["backlog"] = (x.pedida - x.entregado).clip(lower=0)
    ini = hoy.replace(day=1)
    fin = (ini + dt.timedelta(days=32)).replace(day=1)

    def tramo(f):
        if f is None or pd.isna(f):
            return "sin_fecha"
        return "atrasado" if f < ini else ("mes" if f < fin else "siguientes")
    x["tramo"] = x.fecha_requerida.map(tramo)
    b = x[x.backlog > 0]
    r = lambda v: round(float(v))
    segs = []
    for clave, nombre in [("TOTAL", "Total")] + SEG_BACKLOG:
        s_ = b if clave == "TOTAL" else b[b.segmento == clave]
        t = s_.groupby("tramo").backlog.sum()
        segs.append({"id": clave, "nombre": nombre, **{k: r(t.get(k, 0)) for k in ("atrasado", "mes", "siguientes", "sin_fecha")},
                     "total": r(s_.backlog.sum()), "sin_of": r(s_.loc[s_.orden_fabricacion.isna(), "backlog"].sum()),
                     "pedidos": int(s_.pedido.nunique()),
                     "pedidos_mes": int(s_.loc[s_.tramo.isin(["atrasado", "mes"]), "pedido"].nunique())})
    nseg = dict(SEG_BACKLOG)
    pedidos = []
    if len(b):
        pg = b.groupby(["segmento", "pedido"]).agg(
            fecha_pedido=("fecha_pedido", "min"), fecha_requerida=("fecha_requerida", "max"), pedida=("pedida", "sum"),
            entregado=("entregado", "sum"), backlog=("backlog", "sum"), lineas=("item", "count"),
            sin_of=("orden_fabricacion", lambda v: int(v.isna().sum())), tramo=("tramo", "first")).reset_index()
        orden = {"atrasado": 0, "mes": 1, "siguientes": 2, "sin_fecha": 3}
        pg = pg.assign(_o=pg.tramo.map(orden)).sort_values(["_o", "backlog"], ascending=[True, False])
        fs = lambda v: None if v is None or pd.isna(v) else str(v)
        pedidos = [{"pedido": p.pedido, "segmento": nseg.get(p.segmento, p.segmento), "tramo": p.tramo,
                    "fecha_pedido": fs(p.fecha_pedido), "fecha_requerida": fs(p.fecha_requerida), "pedida": r(p.pedida),
                    "entregado": r(p.entregado), "backlog": r(p.backlog), "lineas": int(p.lineas), "sin_of": int(p.sin_of)}
                   for p in pg.head(600).itertuples()]
    # --- validación México -------------------------------------------------------------------------------
    m = x[x.segmento == "MEXICO"]
    m1 = m[m.fecha_pedido.map(lambda f: f is not None and not pd.isna(f) and f >= MX_PEDIDOS_DESDE)]
    por_mes = [{"mes": k, "pedidos": int(g_.pedido.nunique()), "pedida": r(g_.pedida.sum()), "entregado": r(g_.entregado.sum()),
                "backlog": r(g_.backlog.sum())}
               for k, g_ in m.groupby(m.fecha_pedido.map(lambda f: "—" if f is None or pd.isna(f) else f"{f:%Y-%m}"))]
    pt = {"total": None}
    if pl is not None and len(pl) and {"seg", "lote", "cantidad"} <= set(pl.columns):
        pm = pl[pl.seg == "LICITACION_MX"]
        of1, ofm = set(m1.orden_fabricacion.dropna()), set(m.orden_fabricacion.dropna())
        lote = pm.lote.astype(str).str.strip()
        pt = {"total": r(pm.cantidad.sum()), "pedidos_1a": r(pm.loc[lote.isin(of1), "cantidad"].sum()),
              "otros_pedidos": r(pm.loc[~lote.isin(of1) & lote.isin(ofm), "cantidad"].sum()),
              "sin_pedido": r(pm.loc[~lote.isin(ofm), "cantidad"].sum()), "of_sin_pedido": int(lote[~lote.isin(ofm)].nunique())}
    mexico = {"desde": str(MX_PEDIDOS_DESDE), "meta": r(meta_mx) if meta_mx else None,
              "pedidos_1a": int(m1.pedido.nunique()), "pedida_1a": r(m1.pedida.sum()), "entregado_1a": r(m1.entregado.sum()),
              "backlog_1a": r(m1.backlog.sum()), "sin_of_1a": r(m1.loc[m1.orden_fabricacion.isna(), "pedida"].sum()),
              "lineas_1a": int(len(m1)), "lineas_sin_of_1a": int(m1.orden_fabricacion.isna().sum()),
              "falta_cargar": r(max(0.0, meta_mx - m1.pedida.sum())) if meta_mx else None,
              "por_mes": por_mes, "pt_torre": pt}
    return {"ok": True, "fecha": str(hoy), "mes": f"{ini:%m/%Y}", "segmentos": segs, "pedidos": pedidos, "mexico": mexico,
            "lineas": int(len(x)), "lineas_backlog": int(len(b)),
            "fuente": "sql/ops/23_backlog_pedidos.sql (ERP en vivo, solo lectura): pedido = EP_PEDIDO + EP_PEDIDODETALLE desde el "
                      "01/01/2026, estado distinto de anulado, ítems de sutura; entregado = Kardex NI/CCI a almacenes de PT de la OF del "
                      "pedido (EP_PEDIDODETALLE.NUMEROLOTE), repartido entre líneas empezando por el pedido más antiguo; fecha = "
                      "FECHAREQUERIDA. México = código de cliente de Impoexpo / Birmex / Insomed; exportación = tipo de venta EXP; "
                      "licitaciones = LIC; nacional = el resto. «Sin OF» = línea aún no loteada (no se puede fabricar todavía)."}


def _series_sistema(viv: dict, real: dict, sub: dict) -> dict[str, dict]:
    """Serie diaria del sistema con la que cuadra cada columna de los Excel de «Proceso productivo»."""
    s = sub.get
    return {"engaste_pbi": {f: v[0] for (e, f), v in viv["efic"].items() if e == "ENGASTE" and v[0]},  # ítems PS% (05.Engaste N)
            "engaste": real.get("ENGASTE", {}), "sellado": s("ACONDICIONADO", {}).get("Sellado (Satélite)", {}),
            "ensobrado": s("ACONDICIONADO", {}).get("Ensobrado", {}), "esterilizado": real.get("ESTERILIZADO", {}),
            "secado": real.get("SECADO", {}), "pt": real.get("ENCAJADO", {}),
            "caja_final": s("ENCAJADO", {}).get("Caja final (PCP)", {})}


def _seguimiento(viv: dict, real: dict, sub: dict, hoy: dt.date) -> dict:
    """Excel de SharePoint «Seguimiento operativo / Proceso productivo» cruzados con el sistema (scm.proceso_productivo)."""
    try:
        from scm import proceso_productivo as pp
        r = pp.obtener(hoy)
        filas = pp.cruce(r["archivos"], _series_sistema(viv, real, sub), hoy)
        return {"filas": filas, "sync": r["sync"], "carpeta": r["carpeta"], "archivos": len(r["archivos"]),
                "tolerancia": pp.TOLERANCIA}
    except Exception as ex:  # nunca tumba el tablero
        return {"filas": [], "sync": {"ok": False, "error": str(ex)[:200]}, "archivos": 0}


def _registro_pcp(desde: dt.date, hasta: dt.date) -> pd.DataFrame:
    """Registro por área de la BD del PCP (si ya existe); vacío si no."""
    try:
        from scm import pcp_db
        return pd.DataFrame(pcp_db.debimos_hicimos(None, desde, hasta))
    except Exception:
        return pd.DataFrame()


def _presentes(g: dict) -> dict:
    """(etapa, fecha) -> presentes, y proceso -> und por persona por día (estándar real de octubre)."""
    cd = g.get("fact_ciclo_dia", pd.DataFrame())
    pres = {}
    if len(cd):
        for r in cd.itertuples():
            v = _num(r.presentes)
            if v:
                pres[(r.etapa, pd.to_datetime(r.fecha).date())] = v
    return pres


ETAPAS_CV = [("engaste", "Engaste"), ("acondicionado", "Acondicionado"), ("esterilizado", "Esterilizado"),
             ("secado", "Secado"), ("pt", "PT (encajado)")]


def _var(a, b) -> float | None:
    """Variación de a contra b (0.12 = +12 %); None si no hay base."""
    return (a - b) / b if a is not None and b else None


def _turnos_engaste(viv: dict) -> dict:
    """fecha -> {T1|T2: {cantidad, engastadores, maquinas}} del digitador de engaste (mismo SP de Satélite que el Hicimos)."""
    et = viv.get("engaste_turno", pd.DataFrame())
    out: dict = {}
    if len(et):
        for r in et.itertuples():
            t = "T1" if str(r.turno).upper().startswith("DIA") else "T2"
            out.setdefault(r.f, {})[t] = {"cantidad": float(r.cantidad or 0), "engastadores": int(r.engastadores or 0),
                                          "maquinas": int(r.maquinas or 0)}
    return out


def _como_vamos(areas: list, viv: dict, hoy: dt.date) -> dict:
    """«¿Cómo vamos?» para el Directorio: día contra día, semana contra semana, proyección al 05/01 con el ritmo real,
    personas por turno y qué hace falta para cumplir. Solo reglas fijas sobre los mismos datos de Satélite / Kardex."""
    A = {a["id"]: a for a in areas}
    ini = parte.INICIO
    dias = [ini + dt.timedelta(days=i) for i in range((hoy - ini).days + 1)]
    serie = {k: {dt.date.fromisoformat(f["fecha"]): f["hicimos"] for f in A[k]["dias"] if f["hicimos"] is not None}
             for k, _ in ETAPAS_CV if k in A}
    deb = {k: {dt.date.fromisoformat(f["fecha"]): f["debimos"] for f in A[k]["dias"]} for k, _ in ETAPAS_CV if k in A}
    pers = {dt.date.fromisoformat(f["fecha"]): f["personas"] for f in A["engaste"]["dias"]} if "engaste" in A else {}
    tur = _turnos_engaste(viv)

    filas = []
    for d in dias:
        fila = {"fecha": str(d), "en_curso": d == hoy, "etapas": {}}
        for k, _ in ETAPAS_CV:
            fila["etapas"][k] = {"v": serie.get(k, {}).get(d), "debimos": deb.get(k, {}).get(d),
                                 "ant": serie.get(k, {}).get(d - dt.timedelta(days=1)),
                                 "sem": serie.get(k, {}).get(d - dt.timedelta(days=7))}
        fila["turnos"] = tur.get(d, {})
        fila["personas_engaste"] = pers.get(d)
        filas.append(fila)

    # semanas lunes–domingo desde el 02/11; la comparación justa es el promedio por día lun–vie CERRADO
    semanas, w0 = [], ini - dt.timedelta(days=ini.weekday())
    while w0 <= hoy:
        w1 = w0 + dt.timedelta(days=6)
        dd = [d for d in dias if w0 <= d <= w1]
        lv = [d for d in dd if d.weekday() < 5 and d < hoy]
        s = {"ini": str(max(w0, ini)), "fin": str(w1), "completa": w1 < hoy, "dias": len([d for d in dd if d < hoy]), "etapas": {}}
        for k, _ in ETAPAS_CV:
            vals = serie.get(k, {})
            lvv = [vals.get(d) for d in lv if vals.get(d)]
            s["etapas"][k] = {"total": round(sum(vals.get(d) or 0 for d in dd if d < hoy)),
                              "prom_lv": round(sum(lvv) / len(lvv)) if lvv else None, "dias_lv": len(lvv),
                              "debimos": round(sum(deb.get(k, {}).get(d) or 0 for d in dd if d < hoy))}
        lvt = [d for d in lv if tur.get(d)]

        def prom(t, c, lvt=lvt):
            return round(sum(tur[d].get(t, {}).get(c, 0) for d in lvt) / len(lvt), 1) if lvt else None
        cant = sum(sum(x.get("cantidad", 0) for x in tur[d].values()) for d in lvt)
        n_eng = sum(sum(x.get("engastadores", 0) for x in tur[d].values()) for d in lvt)
        pp_ = [pers.get(d) for d in lv if pers.get(d)]
        s["engaste"] = {"eng_t1": prom("T1", "engastadores"), "eng_t2": prom("T2", "engastadores"),
                        "maq_t1": prom("T1", "maquinas"), "maq_t2": prom("T2", "maquinas"),
                        "und_engastador": round(cant / n_eng) if n_eng else None,
                        "asistencia": round(sum(pp_) / len(pp_)) if pp_ else None}
        semanas.append(s)
        w0 += dt.timedelta(days=7)
    for i, s in enumerate(semanas):
        p = semanas[i - 1] if i else None
        for k, _ in ETAPAS_CV:
            e = s["etapas"][k]
            e["var_lv"] = _var(e["prom_lv"], p["etapas"][k]["prom_lv"]) if p else None
        if p:
            s["engaste"]["var_und_engastador"] = _var(s["engaste"]["und_engastador"], p["engaste"]["und_engastador"])
            s["engaste"]["var_engastadores"] = _var((s["engaste"]["eng_t1"] or 0) + (s["engaste"]["eng_t2"] or 0),
                                                    (p["engaste"]["eng_t1"] or 0) + (p["engaste"]["eng_t2"] or 0))

    # proyección al cierre de cada área con el ritmo real (promedio de los 5 últimos días lun–vie cerrados × peso que queda)
    proy = []
    for k, n in ETAPAS_CV:
        a = A.get(k)
        if not a or a.get("hecho") is None:
            continue
        rit, base, wr = a.get("ritmo") or 0, a.get("base_dia") or 0, a.get("peso_restante") or 0
        pr_ = a["hecho"] + rit * wr
        proy.append({"id": k, "nombre": n, "meta": a["meta"], "hecho": a["hecho"], "ritmo": rit, "necesario": base and round(base),
                     "peso_restante": wr, "fin": a["fin"], "proyectado": round(pr_), "pct": pr_ / a["meta"] if a["meta"] else None,
                     "brecha": round(pr_ - a["meta"]), "veces": (base / rit) if rit and base else None,
                     "avance": a["hecho"] / a["meta"] if a["meta"] else None})

    # capacidad de engaste: cuántos engastadores, turnos, máquinas y probadores hacen falta con el rendimiento REAL
    cap = {}
    e = A.get("engaste")
    lv5 = [d for d in sorted(tur) if d < hoy and d.weekday() < 5][-5:]
    if e and e.get("base_dia") and lv5:
        nec = float(e["base_dia"])
        c5 = {t: sum(tur[d].get(t, {}).get("cantidad", 0) for d in lv5) for t in ("T1", "T2")}
        n5 = {t: sum(tur[d].get(t, {}).get("engastadores", 0) for d in lv5) for t in ("T1", "T2")}
        m5 = {t: sum(tur[d].get(t, {}).get("maquinas", 0) for d in lv5) / len(lv5) for t in ("T1", "T2")}
        upp = (c5["T1"] + c5["T2"]) / (n5["T1"] + n5["T2"]) if (n5["T1"] + n5["T2"]) else None
        # mejor semana completa (und por engastador·turno): lo que ya se demostró posible
        mejor = max([s["engaste"]["und_engastador"] for s in semanas if s["completa"] and s["engaste"]["und_engastador"]] or [0]) or None
        eh = ENGASTE_HORA  # máquinas del seguimiento por hora (Planta 1 Napo 450 + Planta 2 Napo 476), editables en el tablero
        maq = int(eh["p1_total"] - eh["p1_inoperativas"] + eh["p2_total"] - eh["p2_inoperativas"])
        prob = sum(simulacion.PROBADORES.values())
        hoy_eng = {t: n5[t] / len(lv5) for t in ("T1", "T2")}
        tot_eng = round(hoy_eng["T1"] + hoy_eng["T2"])
        req = math.ceil(nec / upp) if upp else None
        req_mejor = math.ceil(nec / mejor) if mejor else None
        turnos = (1 if req <= maq else 2 if req <= 2 * maq else 3) if req else None
        cap = {"necesario_dia": round(nec), "ritmo": e.get("ritmo"), "und_engastador": upp and round(upp),
               "und_engastador_t1": round(c5["T1"] / n5["T1"]) if n5["T1"] else None,
               "und_engastador_t2": round(c5["T2"] / n5["T2"]) if n5["T2"] else None,
               "mejor_semana_und": mejor, "engastadores_hoy_t1": round(hoy_eng["T1"], 1),
               "engastadores_hoy_t2": round(hoy_eng["T2"], 1), "engastadores_hoy": tot_eng,
               "maquinas_usadas_t1": round(m5["T1"], 1), "maquinas_usadas_t2": round(m5["T2"], 1),
               "maquinas_operativas": maq, "inoperativas": int(eh["p1_inoperativas"] + eh["p2_inoperativas"]),
               "engastadores_necesarios": req, "engastadores_necesarios_mejor": req_mejor,
               "faltan_engastadores": max(0, req - tot_eng) if req else None,
               "turnos_necesarios": turnos, "puestos": {"1": maq, "2": 2 * maq, "3": 3 * maq},
               "probadores": prob, "und_probador": simulacion.UND_PROBADOR, "cap_probado": prob * simulacion.UND_PROBADOR,
               "probadores_necesarios": math.ceil(nec / simulacion.UND_PROBADOR), "dias_lv": [str(d) for d in lv5],
               "supuestos": f"{maq} máquinas de engaste (Planta 1: {eh['p1_total']}, Planta 2: {eh['p2_total']}, parámetros de "
                            f"«Engaste por hora») y {prob} probadores × {simulacion.UND_PROBADOR:,} und/día (simulador) · CONFIRMAR "
                            f"con Producción · engastadores = personas con producción en el digitador de engaste ese turno"}

    # veredicto y acciones (reglas fijas; el LLM no calcula)
    pt = next((p for p in proy if p["id"] == "pt"), None)
    eg = next((p for p in proy if p["id"] == "engaste"), None)
    cumple = bool(pt and pt["pct"] and pt["pct"] >= 1 and eg and eg["pct"] and eg["pct"] >= 1)
    acc = []
    if cap:
        if cap["faltan_engastadores"]:
            acc.append({"tipo": "personas", "quien": "RRHH + Jefatura de Planta",
                        "que": f"Sumar {cap['faltan_engastadores']} engastadores con producción por día: hoy {cap['engastadores_hoy']}, "
                               f"hacen falta {cap['engastadores_necesarios']} con el rendimiento real de "
                               f"{cap['und_engastador']:,} und por engastador·turno"})
        if cap["turnos_necesarios"] and cap["turnos_necesarios"] >= 2:
            acc.append({"tipo": "turnos", "quien": "Jefatura de Planta",
                        "que": f"Llenar el turno noche: de noche se usan {cap['maquinas_usadas_t2']:.0f} máquinas y de día "
                               f"{cap['maquinas_usadas_t1']:.0f} de {cap['maquinas_operativas']} operativas"
                               + (". Con 2 turnos completos no alcanzan los puestos: hace falta un 3.er turno o más máquinas"
                                  if cap["turnos_necesarios"] >= 3 else "")})
        if cap["mejor_semana_und"] and cap["und_engastador"] and cap["und_engastador"] < cap["mejor_semana_und"]:
            acc.append({"tipo": "eficiencia", "quien": "Producción + Ingeniería",
                        "que": f"Recuperar el rendimiento de la mejor semana ({cap['mejor_semana_und']:,} und por engastador·turno; "
                               f"hoy {cap['und_engastador']:,}): capacitar a los ingresos nuevos, asegurar agujas y alambre, bono por "
                               f"productividad. Con ese rendimiento bastan {cap['engastadores_necesarios_mejor']} engastadores"})
        if cap["cap_probado"] < cap["necesario_dia"]:
            acc.append({"tipo": "probado", "quien": "Jefatura de Planta",
                        "que": f"El probado limita: {cap['probadores']} probadores × {cap['und_probador']:,} = {cap['cap_probado']:,} "
                               f"por día; hacen falta {cap['probadores_necesarios']} probadores para {cap['necesario_dia']:,}"})
    for p in proy:
        if p["id"] != "engaste" and p["veces"] and p["veces"] > 1.2:
            acc.append({"tipo": "area", "quien": f"Líder de {p['nombre']}",
                        "que": f"{p['nombre']}: hacer {p['necesario']:,} por día lun–vie (ritmo {p['ritmo']:,}, ×{p['veces']:.1f})"
                               + (" · CONFIRMAR si todo el producto pasa por secado: si no, su meta es menor" if p["id"] == "secado" else "")})
    acc.append({"tipo": "china", "quien": "Compras + PCP",
                "que": "Confirmar la fecha de llegada de los 2,350,000 engastados de China: si se atrasan, engaste y acondicionado "
                       "necesitan aún más"})
    ver = {"cumple": cumple, "pct_pt": pt and pt["pct"], "pct_engaste": eg and eg["pct"],
           "faltaria_pt": pt and max(0, -pt["brecha"]), "faltaria_engaste": eg and max(0, -eg["brecha"]),
           "mensaje": ("Con el ritmo actual llegamos a la meta." if cumple else
                       f"Con el ritmo actual al 05/01 llegaríamos a {pt['proyectado']:,} de {pt['meta']:,.0f} "
                       f"de PT ({pt['pct']:.0%}); faltarían {max(0, -pt['brecha']):,}. El contrato con México tiene penalidades "
                       "por entrega incompleta o tardía." if pt else "Sin datos suficientes"),
           "acciones": acc}
    return {"dias": filas, "semanas": semanas, "proyeccion": proy, "capacidad": cap, "veredicto": ver,
            "etapas": ETAPAS_CV,
            "fuente": "Satélite (SP de engaste y de acondicionado con tipo P, esterilización, secado) y Kardex del ERP, en vivo y "
                      "solo lectura · ritmo = promedio de los 5 últimos días lun–vie cerrados · proyección = hecho + ritmo × peso "
                      "de los días que quedan"}


GRUPOS_ENG = [("P1_T1", "Planta 1 · turno 1 (día)"), ("P2_T1", "Planta 2 · turno 1 (día)"), ("T2", "Turno 2 (noche)")]
# Máquinas por área: engaste sale de ENGASTE_HORA (Planta 1, Planta 2, inoperativas, noche). Secado = máquinas activas
# de Satélite: MaquinaMast tiene 12 (1 Surgynique de 160 000 + 11 Unilab de 2 000), por eso None = equipos usados en el
# periodo. Esterilizado: None = los que se usaron en el periodo (no hay maestro en Satélite).
MAQUINAS = {"secado": None, "esterilizado": None}
# Centro de proceso de Satélite (Asignación de personal) -> área del Directorio
CENTRO_ETAPA = {4: "engaste", 21: "acondicionado", 23: "esterilizado", 6: "secado", 7: "pt", 22: "impresion"}
# Excel del líder de cada área (Proceso productivo): (archivo, hoja, palabras de la columna, palabras que la excluyen)
XL_DIR = {
    "engaste": {"cant": ("05", "dias", ["cantidad engaste dia"], []), "pers": ("05", "dias", ["engastador"], []),
                "cant_noche": ("05A", "dias", ["cantidad de engaste noche"], ["mexico"]),
                "pers_noche": ("05A", "dias", ["personas"], [])},
    "acondicionado": {"cant": ("07", "dias", ["cantidad de enrollado"], ["noche", "manana"]),
                      "pers": ("07", "dias", ["trabadores enrollado/"], []),
                      "cant_noche": ("07", "dias", ["enrollado noche"], ["trab", "rend", "persona"]),
                      "pers_noche": ("07", "dias", ["trabadores enrollado noche"], [])},
    "esterilizado": {"cant": ("12", "dias", ["esterilizado proyecto"], []), "pers": ("12", "dias", ["trabajadores"], [])},
    "secado": {"cant": ("11", "dias", ["listo en caja final"], ["mexico"]), "pers": ("11", "dias", ["trabajadores"], [])},
    "pt": {"cant": ("13", "dias", ["listo en caja final"], []), "pers": ("13", "dias", ["trabajadores"], [])},
}
# Real de los procesos del simulador que no tienen sistema: Excel del líder (archivo, palabras, excluye)
XL_SIM = {"sobre_neumatico": ("09", ["ensachetad"], ["mexico"]), "sobre_manual": ("10", ["ensachetado"], ["mexico"]),
          "impresion": ("04", ["entrega total"], [])}


def _xl_serie(archivos: list, orden: str, hoja: str, claves: list, excluye: list) -> dict:
    """{fecha: valor} de la primera columna del Excel `orden` que tenga todas las `claves` (días reales del líder).
    Primero las series de cantidad (respetan la regla de cada Excel), luego las columnas de días cerrados."""
    a = next((x for x in archivos if x.get("orden") == orden), None)
    if not a:
        return {}
    ok = lambda t: all(k in t for k in claves) and not any(k in t for k in excluye)
    for s in a.get("series", []):
        col = s["columna"]
        if metas._txt(s["hoja"]) == hoja and any(ok(t) for t in (col, "cantidad " + col, "cantidad de " + col)):
            return {f: v for f, (v, real) in s["dias"].items() if real}
    for k, vals in (a.get("columnas") or {}).items():
        h, t = k.split("|", 1)
        if metas._txt(h) == hoja and ok(t):
            return dict(vals)
    if claves == ["trabajadores"]:  # personas que el lector ya separó (columna «trabajadores»)
        for s in a.get("series", []):
            if metas._txt(s["hoja"]) == hoja and s.get("trabajadores"):
                return dict(s["trabajadores"])
    return {}


def _grupo_personal(centro: int, area: str) -> str:
    a = str(area or "").upper()
    if centro == 4 and a.startswith("PROBADO"):
        return "probado"
    if "NOCHE" in a:
        return "T2"
    if "476" in a:
        return "P2_T1"
    if "450" in a or centro in (4, 7):
        return "P1_T1"
    return "otros" if centro == 21 else "T1"


def _directorio(areas: list, viv: dict, hoy: dt.date, comp: list) -> dict:
    """Vista del Directorio: avance día a día por área con personas reales (Satélite) y P1 T1 / P2 T1 / T2 en engaste,
    simulador de 01.Original vs real, máquinas por turno y por día, y los cuadres con Satélite y con los Excel."""
    from scm import proceso_productivo as pp
    ini = parte.INICIO
    try:
        archivos = pp.obtener(hoy)["archivos"]
    except Exception:
        archivos = []
    try:
        plan = metas.plan_diario(pp.carpeta())
    except Exception as ex:
        plan = {"procesos": [], "fuente": str(ex)[:120]}
    A = {a["id"]: a for a in areas}
    real = {k: {dt.date.fromisoformat(f["fecha"]): f["hicimos"] for f in A[k]["dias"] if f["hicimos"] is not None}
            for k in A}
    deb_t = {k: {dt.date.fromisoformat(f["fecha"]): f["debimos"] for f in A[k]["dias"]} for k in A}
    P = {p["id"]: p for p in plan["procesos"]}

    # personas reales por día (asistencia de Satélite: asignado ese día y marcó en el reloj)
    pers: dict = {}
    asi = viv.get("asistencia", pd.DataFrame())
    if len(asi) and "f" in asi:
        for r in asi.itertuples():
            et = CENTRO_ETAPA.get(int(r.id_centro_proceso))
            if not et or not _num(r.asistio):
                continue
            g = _grupo_personal(int(r.id_centro_proceso), r.area)
            d = pers.setdefault(r.f, {}).setdefault(et, {"total": 0, "programados": 0, "grupos": {}})
            if g != "probado":
                d["total"] += int(r.asistio)
                d["programados"] += int(r.programados)
            d["grupos"][g] = d["grupos"].get(g, 0) + int(r.asistio)

    # engaste por planta y turno (24_engaste_planta_turno = mismo SP de Satélite que el Hicimos)
    egp: dict = {}
    ep = viv.get("engaste_pt", pd.DataFrame())
    if len(ep):
        for r in ep.itertuples():
            f = pd.to_datetime(r.fecha).date()
            egp.setdefault(f, {})[r.grupo] = {"cantidad": float(r.cantidad or 0), "engastadores": int(r.engastadores or 0),
                                              "maquinas": int(r.maquinas or 0)}
    xl = {et: {k: _xl_serie(archivos, *v) for k, v in cfg.items()} for et, cfg in XL_DIR.items()}

    # máquinas: capacidad por turno de engaste y equipos usados por día en esterilizado y secado
    eh = ENGASTE_HORA
    # la planta del grupo sale del área del engastador (no de la máquina): la capacidad se mide por turno sobre todas las
    # máquinas operativas (las de noche son las mismas de Planta 1 y Planta 2)
    oper = eh["p1_total"] - eh["p1_inoperativas"] + eh["p2_total"] - eh["p2_inoperativas"]
    es, se = viv.get("esteril", pd.DataFrame()), viv.get("secado_df", pd.DataFrame())
    usa = {"esterilizado": {pd.to_datetime(r.fecha).date(): int(r.esterilizadores or 0) for r in es.itertuples()} if len(es) else {},
           "secado": {pd.to_datetime(r.fecha).date(): int(r.maquinas or 0) for r in se.itertuples()} if len(se) else {}}
    inv = {k: (MAQUINAS.get(k) or max(list(v.values()) or [0]) or None) for k, v in usa.items()}

    etapas = [("engaste", "Engaste"), ("acondicionado", "Acondicionado (enrollado)"), ("esterilizado", "Esterilizado"),
              ("secado", "Secado"), ("pt", "Producto terminado")]
    dias = []
    for i in range((hoy - ini).days + 1):
        d = ini + dt.timedelta(days=i)
        fila = {"fecha": str(d), "dow": d.weekday(), "en_curso": d >= hoy, "etapas": {}, "engaste": {}, "maquinas": {}}
        for k, _ in etapas:
            v = real.get(k, {}).get(d)
            pl = (P.get(k, {}).get("dias", {}).get(d) or {}).get("dia")
            deb = pl if pl is not None else deb_t.get(k, {}).get(d)
            pe = pers.get(d, {}).get(k, {})
            x = xl.get(k, {})
            fila["etapas"][k] = {"v": v, "plan": deb and round(deb), "pct": (v / deb) if v is not None and deb else None,
                                 "personas": pe.get("total") or None, "programados": pe.get("programados") or None,
                                 "grupos": pe.get("grupos") or {},
                                 "upp": round(v / pe["total"]) if v and pe.get("total") else None,
                                 "xl": x.get("cant", {}).get(d), "xl_personas": x.get("pers", {}).get(d),
                                 "xl_noche": x.get("cant_noche", {}).get(d), "xl_noche_personas": x.get("pers_noche", {}).get(d)}
        ge = pers.get(d, {}).get("engaste", {}).get("grupos", {})
        for g, _ in GRUPOS_ENG:
            e = egp.get(d, {}).get(g)
            fila["engaste"][g] = {**(e or {}), "asistieron": ge.get(g)} if (e or ge.get(g)) else None
        fila["engaste"]["probadores"] = ge.get("probado")
        for t, gs in (("T1", ("P1_T1", "P2_T1")), ("T2", ("T2",))):
            u = [egp.get(d, {}).get(g, {}).get("maquinas") for g in gs]
            if any(u):
                us = min(oper, sum(x or 0 for x in u))
                fila["maquinas"][t] = {"usadas": us, "operativas": oper, "paradas": oper - us,
                                       "por_planta": {g: x for g, x in zip(gs, u) if x}}
        for k in ("esterilizado", "secado"):
            u = usa[k].get(d)
            if u is not None:
                fila["maquinas"][k] = {"usadas": u, "operativas": inv[k], "paradas": max(0, (inv[k] or u) - u)}
        dias.append(fila)

    # simulador (01.Original › Datos) vs real acumulado al último día cerrado
    ayer = hoy - dt.timedelta(days=1)
    fuente_real = {"engaste": "Satélite (digitador de engaste, SP tipo P)",
                   "acondicionado": "Satélite (acondicionado digitador, Producción)",
                   "esterilizado": "Satélite (esterilización)", "secado": "Satélite (secado)",
                   "pt": "Kardex del ERP (entregado a almacén PT)"}
    sim = []
    for p in plan["procesos"]:
        if p["id"] in real:
            r_, fr = real[p["id"]], fuente_real.get(p["id"], "Satélite")
        elif p["id"] in XL_SIM:
            o, cl, ex = XL_SIM[p["id"]]
            a = next((x for x in archivos if x.get("orden") == o), None)
            s = next((s for s in (a or {}).get("series", []) if all(c in s["columna"] for c in cl)
                      and not any(c in s["columna"] for c in ex)), None)
            r_ = {f: v for f, (v, rl) in s["dias"].items() if rl} if s else {}
            fr = f"Excel del líder ({a['archivo']})" if a else "Sin dato"
        else:
            r_, fr = {}, "Sin dato"
        filas, acum = [], 0.0
        for f in sorted(p["dias"]):
            if f < ini:
                continue
            rv = r_.get(f) if f <= hoy else None
            if f <= hoy:
                acum += rv or 0
            x = p["dias"][f]
            filas.append({"fecha": str(f), "plan": x["dia"] and round(x["dia"]), "plan_acum": x["acum"] and round(x["acum"]),
                          "personas_plan": x["personas"] and round(x["personas"]), "real": rv and round(rv),
                          "real_acum": round(acum) if f <= hoy else None})
        pa = (p["dias"].get(ayer) or {}).get("acum")
        ra = sum(v for f, v in r_.items() if ini <= f <= ayer)
        sim.append({"id": p["id"], "nombre": p["nombre"], "meta": round(p["meta"]), "plan_acum": pa and round(pa),
                    "real_acum": round(ra), "dif": round(ra - pa) if pa else None, "pct_plan": ra / pa if pa else None,
                    "pct_meta": ra / p["meta"] if p["meta"] else None, "fuente": fr, "dias": filas, "con_dato": bool(r_)})

    # totales por área (02/11 a ayer) y comparación con el Excel del líder
    tot = []
    cerrados = [f for f in dias if not f["en_curso"]]
    for k, n in etapas:
        v = sum(f["etapas"][k]["v"] or 0 for f in cerrados)
        pl = sum(f["etapas"][k]["plan"] or 0 for f in cerrados)
        pp_ = [f["etapas"][k]["personas"] for f in cerrados if f["etapas"][k]["personas"] and f["dow"] < 5]
        xt = lambda e, k=k: (e["xl"] or 0) + (e["xl_noche"] or 0) if k == "engaste" else e["xl"]
        cmp_ = [(f["etapas"][k]["v"], xt(f["etapas"][k])) for f in cerrados if f["etapas"][k]["v"] and f["etapas"][k]["xl"]]
        sv, sx = sum(a for a, _ in cmp_), sum(b for _, b in cmp_)
        tot.append({"id": k, "nombre": n, "hecho": round(v), "plan": round(pl), "pct": v / pl if pl else None,
                    "meta": A.get(k, {}).get("meta"), "personas_prom_lv": round(sum(pp_) / len(pp_)) if pp_ else None,
                    "xl_dias": len(cmp_), "xl_satelite": round(sv), "xl_excel": round(sx),
                    "xl_dif": (sx - sv) / sv if sv else None})

    # cuadres
    cuadre = []
    of = viv.get("engaste_turno", pd.DataFrame())
    if len(ep) and len(of):
        a1 = ep.assign(f=pd.to_datetime(ep.fecha).dt.date).groupby("f").cantidad.sum()
        a2 = of.groupby("f").cantidad.sum()
        j = pd.concat([a1, a2], axis=1, keys=["g", "o"]).fillna(0)
        j = j[[d >= ini for d in j.index]]
        malos = int((j.g - j.o).abs().gt(0.5).sum())
        cuadre.append({"control": "Engaste: P1 T1 + P2 T1 + T2 = Hicimos de Satélite (SP del Listado de engastes)",
                       "satelite": round(j.o.sum()), "otro": round(j.g.sum()), "ok": malos == 0,
                       "detalle": f"{len(j) - malos} de {len(j)} días iguales"})
    pt_area = sum(v for f, v in real.get("pt", {}).items() if ini <= f <= hoy)
    pt_comp = sum(c["vamos"] for c in comp if c["id"] != "imprevistos")
    cuadre.append({"control": "PT: México + noviembre + diciembre = PT entregado a almacén desde el 02/11 (Kardex)",
                   "satelite": round(pt_area), "otro": round(pt_comp), "ok": abs(pt_area - pt_comp) <= max(1.0, 0.005 * pt_area),
                   "detalle": "iguales" if abs(pt_area - pt_comp) <= 1 else
                              "noviembre nacional / exportación cuenta desde el 01/11 (el 01/11 fue domingo)"})
    for t in tot:
        if t["xl_dias"]:
            cuadre.append({"control": f"{t['nombre']}: Satélite vs Excel del líder ({t['xl_dias']} días con ambos datos"
                                      + (", día 05 + noche 05A)" if t["id"] == "engaste" else ")"),
                           "satelite": t["xl_satelite"], "otro": t["xl_excel"],
                           "ok": t["xl_dif"] is not None and abs(t["xl_dif"]) <= 0.02,
                           "detalle": f"diferencia {t['xl_dif']:+.1%}" if t["xl_dif"] is not None else ""})
    sim_e = next((s for s in sim if s["id"] == "engaste"), None)
    if sim_e and "engaste" in A:
        cuadre.append({"control": "Meta de engaste del simulador (01.Original › Datos) = meta Perú de la Torre (total − China)",
                       "satelite": round(A["engaste"]["meta"]), "otro": sim_e["meta"],
                       "ok": abs(A["engaste"]["meta"] - sim_e["meta"]) <= 1, "detalle": ""})

    ult = next((f for f in reversed(dias) if any(f["engaste"].get(g) for g, _ in GRUPOS_ENG)), None)
    return {"dias": dias, "totales": tot, "simulador": {"procesos": sim, "fuente": plan["fuente"], "al": str(ayer)},
            "grupos": GRUPOS_ENG, "etapas": etapas, "cuadre": cuadre,
            "maquinas": {"engaste": {"operativas": oper, "p1_total": eh["p1_total"], "p2_total": eh["p2_total"],
                                     "inoperativas": eh["p1_inoperativas"] + eh["p2_inoperativas"]},
                         "esterilizado": inv["esterilizado"], "secado": inv["secado"], "ultimo": ult and ult["fecha"],
                         "nota": "Satélite no tiene un maestro con el estado de cada máquina (operativa / inoperativa). Usadas = "
                                 "máquinas con producción registrada ese día y turno (engaste: PREE-nn del digitador; esterilizado y "
                                 "secado: equipos con ciclo). Operativas = inventario menos inoperativas (parámetros de «Engaste por "
                                 "hora»: Planta 1 25 + Planta 2 19 = 44 por turno; secado y esterilizado = equipos usados en el periodo). "
                                 "Paradas = operativas − usadas. La planta de cada turno sale del área del engastador, por eso la "
                                 "capacidad se mide por turno. CONFIRMAR inventario e inoperativas con Mantenimiento."},
            "fuente": "Cantidades: Satélite y Kardex del ERP en vivo (las mismas del tablero). Personas: asistencia de Satélite "
                      "(Asignación de personal + marcación del reloj), por área: Napo 450 = Planta 1, Napo 476 = Planta 2, «noche» = "
                      "turno 2. Engaste por planta y turno: digitador de engaste con el área asignada al engastador ese día. Plan: "
                      "simulador de 01.Original (hoja Datos). Excel del líder: Proceso productivo (SharePoint), solo días cerrados."}


def _directorio_seguro(*args) -> dict:
    try:
        return _directorio(*args)
    except Exception as ex:  # el Directorio nunca tumba el tablero
        print(f"[tablero] directorio: {ex}")
        return {"error": str(ex)[:300], "dias": [], "totales": [], "simulador": {"procesos": []}, "cuadre": []}


# ------------------------------------------------------------------ flujo por proyecto (Directorio)
FLUJO_ETAPAS = [  # (id, nombre, fuente, área del tablero con la meta)
    ("PROGRAMADO", "Programado", "Satélite · División de programación (fecha de inicio, estado A)", None),
    ("ENGASTE", "Engaste", "Satélite · Engaste digitador, día 07:00–06:59 (= Reporte Engaste Digitador)", "engaste"),
    ("ACONDICIONADO", "Acondicionado", "Satélite · Acondicionado digitador, producción (= Reporte Acondicionado Digitador)",
     "acondicionado"),
    ("ENSACHETADO", "· de ello ensachetado", "Satélite · Acondicionado digitador, mesas 101 / 102 / 103 (ya está dentro de acondicionado)", None),
    ("ESTERILIZADO", "Esterilizado", "Satélite · Carga de los ciclos de esterilización", "esterilizado"),
    ("SECADO", "Secado", "Satélite · Programación de secado", "secado"),
    ("CC", "Control de calidad (ingreso)", "Kardex · NI / PRI hacia CONTRCALID", None),
    ("PT", "Almacén PT (entregado)", "Kardex · NI / CCI hacia almacenes de PT", "pt"),
]
PROYECTOS_FLUJO = [("TOT", "Total"), ("MEX", "México"), ("EXP", "Exportación"), ("NAC", "Nacional")]
# Semáforo único de la Torre (real / lo debido): verde ≥ 100 %, ámbar 90–99 %, rojo < 90 %, gris = sin dato.
SEMAFORO = {"verde": 1.0, "ambar": 0.9}


def semaforo(real, debido) -> str:
    """'verde' | 'ambar' | 'rojo' | 'gris' con la misma regla que pinta la Torre."""
    if real is None or not debido:
        return "gris"
    r = real / debido
    return "verde" if r >= SEMAFORO["verde"] else "ambar" if r >= SEMAFORO["ambar"] else "rojo"


SEG_FLUJO = {"TOT": ["total"], "MEX": ["mexico"], "EXP": ["nov_exp", "dic_exp"], "NAC": ["nov_nac", "dic_nac"]}


def _flujo(areas: list, viv: dict, hoy: dt.date) -> dict:
    """Matriz proyecto × etapa (Total / México / Exportación / Nacional) desde el 01/11: meta, meta a la fecha, meta de hoy,
    real acumulado, hoy y ayer, personas y eficiencia. Proyecto con la regla de Satélite (lista 86 / OF PE / resto)."""
    ayer = hoy - dt.timedelta(days=1)
    ser: dict = {}   # (etapa, proyecto) -> {fecha: [cantidad, personas]}
    fl = viv.get("flujo", pd.DataFrame())
    if len(fl):
        for r in fl.itertuples():
            ser.setdefault((r.etapa, str(r.proyecto).strip()), {})[pd.to_datetime(r.fecha).date()] = [float(r.cantidad or 0), int(r.personas or 0)]
    kx = viv.get("kardex", pd.DataFrame())
    if len(kx) and "proyecto" in kx:
        k = kx.assign(f=pd.to_datetime(kx.fecha).dt.date, et=kx.movimiento.map({"PRODUCIDA_CC": "CC", "ENTREGADA_ALMACEN": "PT"}))
        for (et, p, f), v in k.groupby(["et", "proyecto", "f"]).cantidad.sum().items():
            ser.setdefault((et, str(p).strip()), {})[f] = [float(v), 0]
            tot = ser.setdefault((et, "TOT"), {}).setdefault(f, [0.0, 0])
            tot[0] += float(v)
    area = {a["id"]: a for a in areas}
    etapas = []
    for eid, nombre, fuente, aid in FLUJO_ETAPAS:
        a = area.get(aid) if aid else None
        filas = {}
        for pid, _ in PROYECTOS_FLUJO:
            s = ser.get((eid, pid), {})
            fila = {"real_acum": round(sum(v[0] for d, v in s.items() if d <= hoy)),
                    "real_hoy": round(s[hoy][0]) if hoy in s else None,
                    "real_ayer": round(s[ayer][0]) if ayer in s else None,
                    "personas_hoy": (s[hoy][1] or None) if hoy in s else None,
                    "personas_ayer": (s[ayer][1] or None) if ayer in s else None}
            segs = [(a or {}).get("segmentos", {}).get(k) for k in SEG_FLUJO[pid]]
            segs = [x for x in segs if x]
            if segs:   # meta del área (01.Original) repartida por día con el mismo plan del tablero
                fila["meta"] = round(sum(x["meta"] for x in segs))
                fila["meta_acum"] = round(sum(f["debimos"] for x in segs for f in x["dias"]
                                              if dt.date.fromisoformat(f["fecha"]) <= hoy))
                hd = [x["hoy_debe"] for x in segs if x.get("hoy_debe") is not None]
                fila["meta_hoy"] = round(sum(hd)) if hd else None
                fila["avance"] = (fila["real_acum"] / fila["meta"]) if fila["meta"] else None
                fila["vs_meta_fecha"] = (fila["real_acum"] / fila["meta_acum"]) if fila["meta_acum"] else None
            # serie diaria (una sola fuente para el gráfico y la tabla día × proyecto de cada caja):
            # [fecha, real, meta, personas]; personas = personas distintas que registraron producción ese día (sin nombres)
            deb = {}
            for x in segs:
                for f in x.get("dias", []):
                    deb[f["fecha"]] = deb.get(f["fecha"], 0) + (f.get("debimos") or 0)
            dias_fl, d = [], FLUJO_DESDE
            while d <= hoy:
                v = s.get(d)
                dias_fl.append([str(d), round(v[0]) if v else None, round(deb[str(d)]) if deb.get(str(d)) else None,
                                (v[1] or None) if v else None])
                d += dt.timedelta(days=1)
            fila["dias"] = dias_fl
            if pid == "TOT" and a:
                fila["meta_personas"] = a.get("personas_necesarias")
                fila["eficiencia"] = a.get("eficiencia_acum")
                fila["eficiencia_meta"] = a.get("eficiencia_meta") if a.get("eficiencia_acum") is not None else None
                asis = {f["fecha"]: f.get("personas") for f in a.get("dias", [])}
                fila["asistencia_hoy"], fila["asistencia_ayer"] = asis.get(str(hoy)), asis.get(str(ayer))
            filas[pid] = fila
        etapas.append({"id": eid, "nombre": nombre, "fuente": fuente, "proyectos": filas})
    return {"desde": str(FLUJO_DESDE), "hoy": str(hoy), "ayer": str(ayer), "etapas": etapas, "semaforo": SEMAFORO,
            "proyectos": [{"id": p, "nombre": n} for p, n in PROYECTOS_FLUJO],
            "regla": "Proyecto como en los reportes de Satélite: México = pedido en TBDConfiguracion 86; Exportación = OF que "
                     "empieza con PE; Nacional = el resto. Meta por proyecto del Excel 01.Original (Resumen); en engaste se "
                     "descuenta lo que llega engastado de China. Pedido, loteo, dispensado e impresión aún no tienen fuente "
                     "por proyecto en Satélite (ver Faltantes).",
            "faltantes": ["Pedido, loteo y dispensado por proyecto: ver «Ciclo de vida E2E» (acumulado por OF; el loteo no tiene fecha de evento diaria).",
                          "Impresión: solo existe en el Excel 04.Impresión (sin OF ni proyecto).",
                          "Meta de personas y de eficiencia por proyecto: el Excel 01.Original las tiene solo en total."]}


def _flujo_seguro(*args) -> dict:
    try:
        return _flujo(*args)
    except Exception as ex:  # el flujo nunca tumba el tablero
        print(f"[tablero] flujo: {ex}")
        return {"error": str(ex)[:300], "etapas": [], "proyectos": []}


def datos(g: dict, generado: str = "") -> dict:
    est = g.get("dim_estado_general", pd.DataFrame())
    hoy = pd.to_datetime(est.fecha.iloc[0]).date() if len(est) else _ahora().date()
    ph = g.get("dim_parte_hoy", pd.DataFrame())
    ph = registros(ph)[0] if len(ph) else {}
    foto = _foto_pcp()
    mp = foto.get("meta_pcp_nov") or {}
    real = _real_etapa(g, foto)
    pres = _presentes(g)
    # día laborable de Satélite (07:00–06:59, SP de engaste): antes de las 07:00 sigue en curso el día anterior (turno noche)
    hoy_sat = (_ahora() - dt.timedelta(hours=7)).date()
    viv = _vivo(dt.date(2026, 11, 1), max(hoy, hoy_sat), g)
    if not viv["ok"] and viv.get("error") and "credenciales" not in viv["error"] and "conectar" not in viv["error"]:
        # una consulta que se pasó del tiempo (p. ej. mientras el job también lee el ERP) no debe dejar todo «sin conexión»
        time.sleep(5)
        viv = _vivo(dt.date(2026, 11, 1), max(hoy, hoy_sat), g)
    if viv["ok"]:
        # Producción manda: reemplaza cada etapa completa y las personas (el Hub / Gold llegan con atraso)
        hoy = max(hoy, hoy_sat)
        for etapa in FUENTES:  # ninguna etapa conserva datos del Hub cuando hay conexión
            real[etapa] = viv["real"].get(etapa, {})
        pres = dict(viv["pres"])
    sub = {e: {n: dict(v) for n, v in d.items()} for e, d in viv["sub"].items()}
    rp = foto.get("real_pcp") or {}
    for f, v in zip(rp.get("fechas", []), rp.get("encajado", [])):  # encajado «caja final» que anota el PCP
        if _num(v):
            sub.setdefault("ENCAJADO", {}).setdefault("Caja final (PCP)", {})[dt.date.fromisoformat(f)] = float(v)
    seguimiento = _seguimiento(viv, real, sub, hoy)
    try:
        from scm import proceso_productivo as pp
        mt = metas.metas(pp.carpeta())
    except Exception:
        mt = metas.metas(None)
    mval = {c["id"]: c["meta"] for c in mt["componentes"]}
    META.update(total=mt["total"], mexico=mval["mexico"], reg_nov=mval["nov_nac"] + mval["nov_exp"],
                reg_dic=mval["dic_nac"] + mval["dic_exp"], imprevistos=mval["imprevistos"])
    prod = g.get("dim_productividad_proceso", pd.DataFrame())
    upd = {r.proceso_scm: _num(r.und_persona_dia) for r in prod.itertuples()} if len(prod) else {}
    md = g.get("fact_monitor_dia", pd.DataFrame())
    meta_dia = {pd.to_datetime(r.fecha).date(): float(r.meta_dia) for r in md.itertuples()} if len(md) else {}
    lab = {pd.to_datetime(r.fecha).date() for r in md.itertuples() if bool(r.laborable)} if len(md) else set()

    # --- meta: vamos / falta por componente (vamos = producto terminado entregado) --------------------------
    sd = g.get("fact_semana_dia", pd.DataFrame())
    pt_mx, mx_hasta = 0.0, None
    if len(sd):
        x = sd[(sd.etapa == "ENCAJADO") & (sd.segmento == "LICITACION_MX")]
        pt_mx = float(x[pd.to_datetime(x.fecha).dt.date < hoy].real.fillna(0).sum())
        conv = sd[(sd.etapa == "ENCAJADO") & (sd.real.fillna(0) > 0)]  # último día con PT por OF en el Hub
        mx_hasta = pd.to_datetime(conv.fecha).max().date() if len(conv) else None
    pt_reg_nov = float(next((b["total"] for b in foto.get("backlog", []) if b["etapa"].startswith("PT")), 0) or 0)
    pt_dic = 0.0
    if hoy >= dt.date(2026, 12, 1) and len(sd):
        x = sd[(sd.etapa == "ENCAJADO") & (sd.segmento != "LICITACION_MX")]
        pt_dic = float(x[pd.to_datetime(x.fecha).dt.date >= dt.date(2026, 12, 1)].real.fillna(0).sum())
    nota_mx = ("PT de OF México desde el 02/11 (Hub, por OF" + (f", datos hasta el {mx_hasta:%d/%m}" if mx_hasta else "")
               + "); en proceso = engastado de México")
    nota_nov = f"PT ingresado a almacén en noviembre (PCP {foto.get('fecha', '')})"
    nota_dic = "Empieza el 01/12"
    vam = {"mexico": pt_mx, "nov_nac": pt_reg_nov, "nov_exp": 0.0, "dic_nac": pt_dic, "dic_exp": 0.0}
    notas = {"mexico": nota_mx, "nov_nac": nota_nov + " (sin separar nacional / exportación)", "nov_exp": "Sin conexión: incluido en nacional",
             "dic_nac": nota_dic, "dic_exp": "Sin conexión: incluido en nacional"}
    if viv["pt_seg"]:  # producción: Kardex entregado a almacén por lote, cruzado con el PCP (OF -> México / canal)
        ps = viv["pt_seg"]
        suma = lambda segs, d1, d2: sum(v for s in segs for f, v in ps.get(s, {}).items() if d1 <= f <= d2)
        nov, dic = (dt.date(2026, 11, 1), dt.date(2026, 11, 30)), (dt.date(2026, 12, 1), parte.FIN_PT)
        nac = ["NACIONAL", "SIN_OF_EN_PCP"]
        vam = {"mexico": suma(["LICITACION_MX"], parte.INICIO, parte.FIN_PT), "nov_nac": suma(nac, *nov),
               "nov_exp": suma(["EXPORTACION"], *nov), "dic_nac": suma(nac, *dic), "dic_exp": suma(["EXPORTACION"], *dic)}
        k = "Kardex en vivo: entregado a almacén por lote (= OF); proyecto según Satélite (TBDConfiguracion 86)"
        sin_of = sum(ps.get("SIN_OF_EN_PCP", {}).values())
        notas = {"mexico": f"PT de pedidos México (lista Satélite TBDConfiguracion 86 'PEDIDO') desde el 02/11 · {k}; en proceso = engastado de México",
                 "nov_nac": "PT nacional: lotes que no son México ni PE…"
                            + (f" (incluye {sin_of:,.0f} und de lotes sin OF en el PCP)" if sin_of else "") + f" · {k}",
                 "nov_exp": f"PT exportación: lotes PE… que no son pedidos México, noviembre · {k}",
                 "dic_nac": f"Desde el 01/12 · {k}", "dic_exp": f"Desde el 01/12 · {k}"}
    exceso = sum(max(0.0, vam[c["id"]] - c["meta"]) for c in mt["componentes"] if c["id"] in vam and c["id"] != "mexico")
    vam["imprevistos"] = exceso
    notas["imprevistos"] = "Lo que se entregue por encima de las metas de nacional y exportación (pedidos de oportunidad, imprevistos)"
    comp = [{"id": c["id"], "nombre": c["nombre"], "meta": c["meta"], "vamos": vam.get(c["id"], 0.0), "nota": notas.get(c["id"], ""),
             **({"en_proceso": _num(ph.get("mexico_acumulado"))} if c["id"] == "mexico" else {})} for c in mt["componentes"]]
    for c in comp:
        c["falta"] = max(0.0, c["meta"] - c["vamos"])
        c["pct"] = c["vamos"] / c["meta"] if c["meta"] else 0
    entregado = sum(c["vamos"] for c in comp)

    # --- áreas: debimos / hicimos por día ---------------------------------------------------------------
    # Debimos = meta total repartida por el PESO del día (lun–vie 1 · sáb 0.25 · dom 0.20; si 05.Engaste día trae su
    # «peso de operación del día», manda el Excel). Días pasados: meta × peso ÷ Σ pesos de toda la ventana del área.
    # Desde hoy: (meta − hecho hasta ayer) × peso ÷ Σ pesos que quedan  ->  hecho + Σ debimos que quedan = meta.
    reg = _registro_pcp(parte.INICIO, hoy)
    pesos = _pesos_excel(hoy)
    seg_real = _real_por_segmento(viv, g)
    mval_seg = {"total": META["total"], **mval}
    areas = []
    for a in AREAS:
        r = dict(real.get(a["etapa"], {}))
        if len(reg) and {"area_codigo", "fecha", "hicimos"} <= set(reg.columns):
            cod = {a["etapa"], a["id"].upper()}
            for x in reg[reg.area_codigo.astype(str).str.upper().isin(cod)].itertuples():
                d = pd.to_datetime(x.fecha).date()
                if _num(x.hicimos) and not r.get(d):
                    r[d] = float(x.hicimos)
        std = upd.get(a["proceso"])
        ini, fin = _ventana_cierre(parte.INICIO, parte.CIERRE_PROD)   # todas las etapas hasta el 31/12
        # engaste: lo que llega engastado de China (01.Original, 2,350,000, todo de México) no se engasta en Perú
        china = float(mt.get("engaste_china") or 0) if a["id"] == "engaste" else 0.0
        meta_a = META["total"] - china
        pl = _plan(meta_a, r, ini, fin, hoy, pesos)
        filas, acum = [], 0.0
        for d in pl["dias"]:
            h = r.get(d) if d <= hoy else None
            acum += h or 0.0
            p = pres.get((a["etapa"], d))
            e = viv["efic"].get((a["etapa"], d))
            deb = pl["debimos"][d]
            sd_ = {n: round(v[d]) for n, v in sub.get(a["etapa"], {}).items() if v.get(d) is not None}
            filas.append({"fecha": str(d), "peso": pl["peso"][d], "debimos": round(deb), "hicimos": h and round(h),
                          "acum": round(acum) if d <= hoy else None,
                          "pct": (h / deb) if h is not None and deb else None,
                          "personas": p and int(p), "sub": sd_,
                          "und_persona": round(h / p) if h and p else None,
                          "eficiencia": (e[0] / e[1]) if e and e[1] else None,  # medida DAX de Power BI
                          "brecha": round((h or 0) - deb) if d < hoy or h is not None else None,
                          "en_curso": d >= hoy, "futuro": d > hoy})
        sin_fuente = FUENTES.get(a["etapa"], "") is None and not r
        hecho = None if sin_fuente else pl["hecho"]
        sub_tot = {n: round(sum(v for d, v in vals.items() if parte.INICIO <= d < hoy))
                   for n, vals in sub.get(a["etapa"], {}).items()}
        falta = pl["falta"]
        # ritmo = promedio de los últimos 5 días lun–vie cerrados (el sábado y el domingo tienen otro peso)
        cerr = [f for f in filas if not f["en_curso"] and f["hicimos"] and dt.date.fromisoformat(f["fecha"]).weekday() < 5]
        ritmo = sum(f["hicimos"] for f in cerr[-5:]) / len(cerr[-5:]) if cerr else None
        hoy_debe = pl["debimos"].get(hoy)
        ult = next((f for f in reversed(filas) if not f["en_curso"]), None)   # ayer (con su peso)
        u5 = [f for f in cerr if f["personas"]][-5:]
        if u5:
            std = sum(f["hicimos"] for f in u5) / sum(f["personas"] for f in u5)
        dias_ = [d for d in pl["dias"] if d <= hoy]
        ef_d = [viv["efic"][(a["etapa"], d)] for d in dias_ if d < hoy and (a["etapa"], d) in viv["efic"]]
        ef_den = sum(x[1] for x in ef_d)
        exa = [f for f in seguimiento.get("filas", []) if f.get("tablero") == a["id"] and f.get("estado") != "COPIA"]
        excel = ({"archivo": exa[0]["archivo"], "plan_hoy": exa[0].get("plan_hoy"), "plan_restante": exa[0].get("plan_restante"),
                  "cabecera": exa[0].get("cabecera") or {}, "estado": exa[0].get("estado")} if exa else None)
        # combo México / nacional / exportación: mismo cálculo con la meta y el avance (por OF) de cada segmento
        segs = {"total": _resumen_plan("Total (todo)" + (" − engaste China" if china else ""), meta_a, pl, r, hoy)}
        for sid, nombre, s_segs, s_ini, s_fin in SEGMENTOS:
            si, sf = _ventana_cierre(s_ini, s_fin)
            rs2 = {}
            for k in s_segs:
                for d, v in seg_real.get(a["etapa"], {}).get(k, {}).items():
                    rs2[d] = rs2.get(d, 0.0) + v
            ms = max(0.0, mval_seg.get(sid, 0.0) - (china if sid == "mexico" else 0.0))
            segs[sid] = _resumen_plan(nombre + (" − engaste China" if china and sid == "mexico" else ""), ms,
                                      _plan(ms, rs2, si, sf, hoy, pesos), rs2, hoy)
        areas.append({**a, "dias": filas, "excel": excel, "hecho": hecho, "falta": falta, "meta": meta_a, "engaste_china": china, "inicio": str(ini), "fin": str(fin),
                      "dias_restantes": len(pl["futuro"]), "peso_restante": pl["peso_restante"], "base_dia": pl["base_dia"],
                      "hoy_debe": hoy_debe and round(hoy_debe), "peso_hoy": pl["peso"].get(hoy),
                      "ritmo": ritmo and round(ritmo), "und_persona_std": std and round(std),
                      "personas_necesarias": math.ceil(hoy_debe / std) if hoy_debe and std else None,
                      "ultimo": ult, "sin_datos": not cerr, "sin_fuente": sin_fuente,
                      "sub_total": sub_tot, "cola": viv["colas"].get(a["etapa"]), "segmentos": segs,
                      "eficiencia_acum": (sum(x[0] for x in ef_d) / ef_den) if ef_den else None,
                      "eficiencia_meta": META_EFICIENCIA,
                      "eficiencia_fuente": EFICIENCIA_PBI.get(a["etapa"], SIN_EFICIENCIA),
                      "fuente": FUENTES.get(a["etapa"]) or "Sin sistema: el líder registra en /pcp"})

    # --- semáforo -------------------------------------------------------------------------------------
    eng = next(a for a in areas if a["id"] == "engaste")
    ratio = (eng["ritmo"] / eng["base_dia"]) if eng["ritmo"] and eng.get("base_dia") else None
    sem = "SIN_DATO" if ratio is None else "VERDE" if ratio >= 1 else "AMARILLO" if ratio >= .85 else "ROJO"
    alerta = {"semaforo": sem, "ratio": ratio, "titulo": ph.get("titulo"),
              "frase": (f"Engaste: un día lun–vie hay que hacer {eng['base_dia']:,.0f} y el ritmo es {eng['ritmo']:,.0f}"
                        if eng.get("base_dia") and eng["ritmo"] else "Sin datos de engaste")}

    # --- backlog: qué va / qué no va ---------------------------------------------------------------------
    ped = {p["concepto"]: p["total"] for p in foto.get("pedidos", [])}
    stand = sum(b.get("stand_by", 0) or 0 for b in foto.get("backlog", [])[:3])
    backlog = {"fecha": foto.get("fecha"), "canales": foto.get("canales", []), "etapas": foto.get("backlog", []),
               "pedidos": foto.get("pedidos", []),
               "va": [{"concepto": "En proceso de fabricación", "cantidad": ped.get("En proceso de fabricación")}],
               "no_va": [{"concepto": "Sin materia prima", "cantidad": ped.get("Sin MP")},
                         {"concepto": "MP en control de calidad", "cantidad": ped.get("Control de calidad")},
                         {"concepto": "Por lotear", "cantidad": ped.get("Por lotear")},
                         {"concepto": "Stand by (engaste + acond. + encajado)", "cantidad": stand}]}

    # --- asistencia por área ---------------------------------------------------------------------------
    pers = g.get("agg_personal_proceso", pd.DataFrame())
    asist = {"hub": registros(pers[["proceso_scm", "concepto", "asignados_hoy", "presentes_hoy", "pct_asistencia", "requeridos", "faltan"]])
             if len(pers) else [], "foto": foto.get("asistencia_area"), "fuente": "Hub (Gold)", "fecha": None}
    av = viv["asistencia"]
    if viv["ok"] and len(av):  # asistencia del ERP en vivo, último día con marcas
        dia = av.f.max()
        x = av[(av.f == dia) & av.proceso_scm.notna()].groupby("proceso_scm")[["programados", "asistio", "vacaciones", "permisos"]].sum()
        req = {r.proceso_scm: _num(r.requeridos) for r in pers.itertuples()} if len(pers) and "requeridos" in pers else {}
        filas = []
        for proc, r in x.iterrows():
            disp = r.programados - r.vacaciones - r.permisos
            rq = req.get(proc)
            filas.append({"proceso_scm": proc, "concepto": proc.replace("_", " ").capitalize(), "asignados_hoy": int(r.programados),
                          "presentes_hoy": int(r.asistio), "pct_asistencia": (r.asistio / disp) if disp > 0 else None,
                          "requeridos": rq, "faltan": max(0, int(rq - r.asistio)) if rq else None})
        asist.update({"hub": filas, "fuente": "ERP en vivo (asistencia de producción)", "fecha": str(dia)})

    # --- simulación ------------------------------------------------------------------------------------
    p = g.get("fact_parte_diario", pd.DataFrame())
    real_eng = {str(pd.to_datetime(x.fecha).date()): float(x.engaste) for x in p.itertuples()
                if pd.notna(x.engaste) and x.estado == "CERRADO"} if len(p) else {}
    if viv["ok"] and viv["real"].get("ENGASTE"):  # engaste real en vivo (= SP de Satélite), días cerrados
        real_eng = {str(f): v for f, v in viv["real"]["ENGASTE"].items() if simulacion.INICIO <= f < hoy}
    hecho_eng = sum(real_eng.values())
    sres = g.get("dim_simulacion_resumen", pd.DataFrame())
    ef = simulacion.eficiencia_real({dt.date.fromisoformat(k): v for k, v in real_eng.items()}, simulacion.INICIO, hoy)
    sim = {**simulacion.parametros_json(), "real": real_eng, "hecho": hecho_eng,
           "necesario": hecho_eng + float(ph["falta_engastar"]) if _num(ph.get("falta_engastar")) else None,
           "eficiencia_real": ef, "resumen": registros(sres) if len(sres) else []}

    recs = [x for x in str(ph.get("recomendaciones") or "").split("\n") if x]
    if ef:
        recs.insert(0, f"El cuadro de Producción supone 100 % de eficiencia; Satélite muestra {ef:.0%} en los días L-V cerrados. "
                       f"Planificar con la eficiencia real o subirla (bono por productividad, pausas, abastecimiento de agujas).")
    recs.insert(1, f"El probado limita: {sum(simulacion.PROBADORES.values())} probadores × ~{simulacion.UND_PROBADOR:,} = "
                   f"{sum(simulacion.PROBADORES.values()) * simulacion.UND_PROBADOR:,} por día. Más máquinas sin más probadores y "
                   f"biotensiles no suben el engaste registrado.")
    cv = _como_vamos(areas, viv, hoy)
    return {"generado": generado, "hoy": str(hoy), "meta": {**META, "entregado": entregado, "falta": META["total"] - entregado,
            "componentes": comp}, "alerta": alerta, "areas": areas, "backlog": backlog, "asistencia": asist, "parte": ph,
            "simulacion": sim, "recomendaciones": recs,
            "vivo": {"ok": viv["ok"], "hora": viv["hora"], "error": viv["error"]}, "anomalias": viv["anomalias"],
            "seguimiento": seguimiento, "engaste_hora": _engaste_hora(viv, hoy), "pcp_programa": _pcp_programa(hoy), "ciclo": _ciclo(viv, g),
            "metas_fuente": mt["fuente"], "avisos": viv.get("avisos", []), "como_vamos": cv,
            "backlog_pedidos": _backlog_pedidos(viv, hoy, META.get("mexico")),
            "directorio": {**_directorio_seguro(areas, viv, hoy, comp), "flujo": _flujo_seguro(areas, viv, hoy),
                           "ciclo_e2e": ciclo_e2e.construir_seguro(viv.get("ciclo_e2e"), viv.get("mx_claves"),
                                                                   viv.get("mx_faltantes"), hoy, CICLO_DESDE,
                                                                   torre=_datos_torre())}}


def _datos_torre() -> dict:
    """OC de Supply y MP V2 de SharePoint «Torre de control / 0.Datos» (scm.datos_torre); vacío si no hay archivos."""
    try:
        from scm import datos_torre
        return datos_torre.obtener()
    except Exception as ex:  # nunca tumba el tablero
        print(f"[tablero] 0.Datos no disponible: {ex}")
        return {}


def sin_nan(o):
    """Copia con NaN / ±inf -> None (JSON no los admite; con pandas 3 aparecen más NaN que con pandas 2)."""
    if isinstance(o, float):
        return o if math.isfinite(o) else None
    if isinstance(o, dict):
        return {k: sin_nan(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [sin_nan(v) for v in o]
    if o is pd.NaT:
        return None
    try:
        import numpy as np
        if isinstance(o, np.floating):
            return float(o) if np.isfinite(o) else None
    except ImportError:
        pass
    return o


def html(datos_: dict) -> str:
    plantilla = (WEB / "tablero.html").read_text(encoding="utf-8")
    return plantilla.replace("/*__DATA__*/null", json.dumps(sin_nan(datos_), ensure_ascii=False, default=str, allow_nan=False))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--salida", default=str(ROOT / "data" / "gold" / "tablero.html"))
    a = ap.parse_args()
    s = GoldStore()
    out = Path(a.salida)
    d = datos(s.tablas(), s.generado())
    out.write_text(html(d), encoding="utf-8")
    print(f"OK {out}")
    try:  # el mismo cálculo queda como caché de /api/tablero: la página abre al instante con datos frescos
        from scm import api
        api.guardar_tablero(d)
        print(f"OK {api.CACHE_TABLERO}")
    except Exception as ex:
        print(f"Aviso: no se guardó la caché del tablero: {ex}")


if __name__ == "__main__":
    main()
