"""Una sola corrida de actualización (la usan actualizar_torre.ps1, job_torre.sh y el botón «Actualizar» de la app).

  0. SharePoint (si hay sesión / secreto)  -> PCP, cuadro y Hub descargados
  1. Ingesta: Hub + PCP + cuadro + Power BI (si están) + SATÉLITE DIRECTO (SP oficial de engaste)
  2. Gold (scm.run)
  3. HTML autocontenidos: Torre (torre_control.html) y Directorio (directorio.html)

Uso:  python -m scm.actualizar                 # todo
      python -m scm.actualizar --sin-sharepoint
Rutas por .env: SCM_DATOS (PCP, cuadro, Control diario, Reales), SCM_HUB_DIR, SCM_PBIX_ENGASTE, SCM_PBIX_ACOND,
                SCM_SATELITE_DESDE (por defecto el inicio del histórico del Hub).
Cada paso que falla se informa y la corrida sigue con lo que hay (salvo la ingesta y el Gold).
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import subprocess
import sys
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ESTADO: dict = {"corriendo": False, "inicio": None, "fin": None, "ok": None, "pasos": [], "log": ""}
# Candado y estado en disco (data/ es un volumen compartido): valen entre workers de uvicorn y entre la API y el job
CANDADO = ROOT / "data" / ".actualizar.lock"
ARCH_ESTADO = ROOT / "data" / "gold" / "actualizar_estado.json"
VENCE_MIN = 20  # un candado más viejo es de una corrida que murió


def _tomar_candado() -> bool:
    CANDADO.parent.mkdir(parents=True, exist_ok=True)
    try:
        if CANDADO.exists() and (dt.datetime.now().timestamp() - CANDADO.stat().st_mtime) > VENCE_MIN * 60:
            CANDADO.unlink()
        fd = os.open(CANDADO, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        os.write(fd, f"{os.getpid()} {dt.datetime.now().isoformat(timespec='seconds')}".encode())
        os.close(fd)
        return True
    except FileExistsError:
        return False


def _guardar_estado() -> None:
    ARCH_ESTADO.parent.mkdir(parents=True, exist_ok=True)
    tmp = ARCH_ESTADO.with_suffix(".tmp")
    tmp.write_text(json.dumps(ESTADO, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, ARCH_ESTADO)


def estado() -> dict:
    """Estado de la última corrida, la haya lanzado cualquier proceso."""
    try:
        e = json.loads(ARCH_ESTADO.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        e = dict(ESTADO)
    e["corriendo"] = CANDADO.exists() and bool(e.get("corriendo", True))
    return e


def _env() -> None:
    from scm import satelite
    satelite._cargar_env()


def _datos() -> Path:
    return Path(os.environ.get("SCM_DATOS", ROOT.parent / "Sistema Produccion Clase Mundial" / "Proyecto Mexico"))


def _hub_dir() -> Path | None:
    """La copia más nueva del Hub: descarga directa de SharePoint o carpeta sincronizada por OneDrive."""
    cand = [Path(os.environ["SCM_HUB_DIR"])] if os.environ.get("SCM_HUB_DIR") else []
    cand += [ROOT / "data" / "sharepoint" / "hub" / "Produccion", _datos() / "sharepoint_hub" / "Produccion",
             Path.home() / "Unilene SAC" / "Hub de Datos - Datos e IA" / "Produccion", Path("/datos/hub")]
    ok = [c for c in cand if (c / "Engaste.csv").exists()]
    return max(ok, key=lambda c: (c / "Engaste.csv").stat().st_mtime) if ok else None


def pasos(sin_sharepoint: bool = False, hoy: str | None = None) -> list[tuple[str, list[str], bool]]:
    """(nombre, argumentos de python -m, obligatorio)."""
    _env()
    d, sistema = _datos(), _datos().parent
    py = [sys.executable, "-m"]
    out = []
    if not sin_sharepoint and os.environ.get("SCM_CLIENT_ID") and os.environ.get("SCM_TENANT_ID"):
        out.append(("SharePoint", py + ["scm.sharepoint", "--todo"], False))
    ing = py + ["scm.ingest"]
    h = _hub_dir()
    if h:
        ing += ["--hub", str(h)]
    for flag, f in (("--pcp", d / "UNIFICADO PCP.xlsm"), ("--control", d / "Control_Diario_Produccion.xlsx"),
                    ("--reales", d / "Reales_Validados.csv"), ("--cuadro", d / "cuadro_margenes_mexico ok.xlsx"),
                    ("--pbix-engaste", Path(os.environ.get("SCM_PBIX_ENGASTE", sistema / "LC_Engaste.pbix"))),
                    ("--pbix-acond", Path(os.environ.get("SCM_PBIX_ACOND", sistema / "LC_Acondicionado.pbix")))):
        if f.exists():
            ing += [flag, str(f)]
    from scm import satelite
    if satelite.configurado():
        ing += ["--satelite", os.environ.get("SCM_SATELITE_DESDE", "2026-10-01")]
    out.append(("Ingesta (Hub, PCP, Satélite)", ing, True))
    out.append(("Gold", py + ["scm.run"] + (["--hoy", hoy] if hoy else []), True))
    out.append(("Torre HTML", py + ["scm.reporte_torre", "--copia", str(d / "Torre_Control_Diaria.html")], False))
    fecha = hoy or str(dt.date.today())
    out.append(("Directorio HTML", py + ["scm.directorio", "--hoy", fecha, "--salida", str(ROOT / "data" / "gold" / "directorio.html")], False))
    out.append(("Tablero HTML", py + ["scm.tablero", "--salida", str(ROOT / "data" / "gold" / "tablero.html")], False))
    return out


def correr(sin_sharepoint: bool = False, hoy: str | None = None, eco=print) -> bool:
    if not _tomar_candado():
        eco("Ya hay una actualización en curso (data/.actualizar.lock)")
        return False
    try:
        ESTADO.update(corriendo=True, inicio=dt.datetime.now().isoformat(timespec="seconds"), fin=None, ok=None, pasos=[], log="")
        _guardar_estado()
        ok = True
        env = {**os.environ, "PYTHONIOENCODING": "utf-8"}
        for nombre, cmd, obligatorio in pasos(sin_sharepoint, hoy):
            eco(f"▶ {nombre}")
            t0 = dt.datetime.now()
            r = subprocess.run(cmd, cwd=ROOT / "src", capture_output=True, text=True, encoding="utf-8", errors="replace", env=env)
            salida = (r.stdout + r.stderr).strip()
            ESTADO["log"] += f"\n== {nombre} ==\n" + "\n".join(salida.splitlines()[-15:])
            ESTADO["pasos"].append({"paso": nombre, "ok": r.returncode == 0, "seg": round((dt.datetime.now() - t0).total_seconds(), 1)})
            _guardar_estado()
            eco("\n".join(salida.splitlines()[-6:]))
            if r.returncode != 0:
                eco(f"✖ {nombre} terminó con error")
                if obligatorio:
                    ok = False
                    break
        ESTADO.update(ok=ok)
        return ok
    finally:
        ESTADO.update(corriendo=False, fin=dt.datetime.now().isoformat(timespec="seconds"))
        _guardar_estado()
        CANDADO.unlink(missing_ok=True)


def en_segundo_plano(**kw) -> bool:
    """Para la API: lanza la corrida en un hilo; False si ya hay una en curso."""
    if estado()["corriendo"]:
        return False
    threading.Thread(target=correr, kwargs={**kw, "eco": lambda *_: None}, daemon=True).start()
    return True


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--sin-sharepoint", action="store_true")
    ap.add_argument("--hoy")
    a = ap.parse_args()
    return 0 if correr(a.sin_sharepoint, a.hoy) else 1


if __name__ == "__main__":
    raise SystemExit(main())
