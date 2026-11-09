"""Extrae las consultas de los Power BI de Producción al repo (sql/powerbi/<informe>/). SOLO LECTURA del .pbix.

Por cada consulta de Power Query del informe:
  - si es Sql.Database(servidor, base, [Query="..."]) -> <tabla>.sql con el SQL nativo tal cual (encabezado comentado)
  - si no (Excel / SharePoint / carpeta de red / tabla DAX) -> <tabla>.m con el código M y de dónde lee
Además deja _modelo.md (tablas, relaciones, columnas calculadas DAX) para revisar el modelo sin abrir Desktop.
Las medidas DAX comentadas a mano están en sql/powerbi/<informe>/medidas_dax.md (este script no las pisa).

Uso:  python scripts/extraer_queries_pbix.py ["<carpeta con los .pbix>"]
Requiere pbixray (pip install pbixray).
"""
from __future__ import annotations

import datetime as dt
import re
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
DESTINO = RAIZ / "sql" / "powerbi"
CARPETA = Path(r"C:\Unilene\Proyectos IA\Sistema Produccion Clase Mundial")
INFORMES = ["Capacidad PCP.pbix", "Tiempos PCP.pbix", "LC_Engaste.pbix", "LC_Acondicionado.pbix"]

RX_SQL = re.compile(r'Sql\.Database\(\s*"([^"]+)"\s*,\s*"([^"]+)"\s*,\s*\[\s*Query\s*=\s*"(.*?)"\s*\]\s*\)', re.S)


def decodificar_m(texto: str) -> str:
    """Quita los escapes de cadena de M: #(lf) #(cr) #(tab) y comillas dobles duplicadas."""
    return (texto.replace("#(cr)#(lf)", "\n").replace("#(lf)", "\n").replace("#(cr)", "")
                 .replace("#(tab)", "\t").replace('""', '"'))


def sql_nativo(expresion: str) -> list[tuple[str, str, str]]:
    """[(servidor, base, sql)] de cada Sql.Database con Query nativa en la expresión M."""
    return [(s, b, decodificar_m(q)) for s, b, q in RX_SQL.findall(expresion)]


def origen_m(expresion: str) -> str:
    """Descripción corta de dónde lee una consulta M sin SQL nativo."""
    e = decodificar_m(expresion)
    fuentes = re.findall(r'(Web\.Contents|File\.Contents)\("([^"]+)"\)', e)
    hojas = re.findall(r'\[Item="([^"]+)",Kind="(Sheet|Table)"\]', e)
    refs = []
    if fuentes:
        refs += [f"{f}: {u}" for f, u in fuentes]
    if hojas:
        refs += [f"{k} {i}" for i, k in hojas]
    if "Table.Combine" in e:
        refs.append("Table.Combine (anexa otras consultas)")
    if "Binary.FromText" in e and not fuentes:
        refs.append("tabla vacía embebida (contenedor de medidas)")
    return " · ".join(refs) or "transformación M (ver código)"


def nombre_archivo(tabla: str) -> str:
    return re.sub(r"[^\w\-]+", "_", tabla, flags=re.U).strip("_") or "tabla"


def encabezado(informe: str, tabla: str, servidor: str, base: str, hoy: str, mtime: str, extra: str = "") -> str:
    return (f"/* Informe Power BI : {informe}\n"
            f"   Tabla del modelo  : {tabla}\n"
            f"   Origen            : Sql.Database(\"{servidor}\", \"{base}\")  (ERPBD\\SQLSERVER = 172.168.60.20)\n"
            f"   .pbix modificado  : {mtime}\n"
            f"   Extraído          : {hoy} con scripts/extraer_queries_pbix.py (pbixray). SQL nativo tal cual, sin cambios.\n"
            f"{extra}"
            f"   SOLO LECTURA: no ejecutar nada que escriba en producción. */\n\n")


def extraer(pbix: Path, destino: Path = DESTINO) -> list[dict]:
    from pbixray import PBIXRay

    m = PBIXRay(str(pbix))
    informe = pbix.stem
    carpeta = destino / informe.replace(" ", "_")
    carpeta.mkdir(parents=True, exist_ok=True)
    hoy = dt.date.today().isoformat()
    mtime = dt.datetime.fromtimestamp(pbix.stat().st_mtime).strftime("%Y-%m-%d %H:%M")
    consultas = [(r.TableName, r.Expression, "consulta") for r in m.power_query.itertuples()]
    try:  # en estos informes los "parámetros" son consultas completas (INGRESOS, Sin MP, Prog_lote, Enrollado (2))
        consultas += [(r.ParameterName, r.Expression, "consulta auxiliar (parámetro M)") for r in m.m_parameters.itertuples()]
    except Exception:
        pass
    catalogo = []
    for tabla, expr, tipo in consultas:
        nativos = sql_nativo(expr)
        base_nombre = nombre_archivo(tabla)
        if nativos:
            for i, (srv, bd, sql) in enumerate(nativos):
                f = carpeta / (f"{base_nombre}.sql" if len(nativos) == 1 else f"{base_nombre}_{i + 1}.sql")
                extra = f"   Tipo              : {tipo}\n" if tipo != "consulta" else ""
                pasos = decodificar_m(expr)
                if pasos.count("\n") > 3 and "Table." in pasos:
                    extra += "   Nota              : después del SQL hay pasos M (ver <tabla>.m)\n"
                    (carpeta / f"{base_nombre}.m").write_text(f"// {informe} · {tabla}: pasos M completos\n{pasos}\n",
                                                               encoding="utf-8")
                f.write_text(encabezado(informe, tabla, srv, bd, hoy, mtime, extra) + sql.strip() + "\n", encoding="utf-8")
                catalogo.append({"informe": informe, "tabla": tabla, "origen": f"{srv} / {bd}", "archivo": f.name})
        else:
            f = carpeta / f"{base_nombre}.m"
            org = origen_m(expr)
            f.write_text(f"// Informe Power BI : {informe}\n// Tabla del modelo  : {tabla} ({tipo})\n"
                         f"// Lee de           : {org}\n// .pbix modificado  : {mtime} · extraído {hoy}\n\n"
                         f"{decodificar_m(expr).strip()}\n", encoding="utf-8")
            catalogo.append({"informe": informe, "tabla": tabla, "origen": org, "archivo": f.name})
    _modelo(m, carpeta, informe, hoy)
    return catalogo


def _modelo(m, carpeta: Path, informe: str, hoy: str) -> None:
    """Tablas, relaciones, columnas calculadas y tablas DAX (sin las LocalDateTable automáticas)."""
    auto = ("LocalDateTable", "DateTableTemplate")
    out = [f"# Modelo de «{informe}» (extraído {hoy})\n", "## Tablas\n"]
    out += [f"- {t}" for t in m.tables if not str(t).startswith(auto)]
    out += ["\n## Relaciones\n", "| Desde | Hacia | Cardinalidad | Activa |", "|---|---|---|---|"]
    for r in m.relationships.itertuples():
        out.append(f"| {r.FromTableName}[{r.FromColumnName}] | {r.ToTableName}[{r.ToColumnName}] | {r.Cardinality} | {r.IsActive} |")
    out.append("\n## Columnas calculadas (DAX)\n")
    for r in m.dax_columns.itertuples():
        if not str(r.TableName).startswith(auto):
            out.append(f"### {r.TableName}[{r.ColumnName}]\n```dax\n{str(r.Expression).strip()}\n```")
    try:
        out.append("\n## Tablas calculadas (DAX)\n")
        for r in m.dax_tables.itertuples():
            if not str(r.TableName).startswith(auto):
                out.append(f"### {r.TableName}\n```dax\n{str(r.Expression).strip()}\n```")
    except Exception:
        pass
    (carpeta / "_modelo.md").write_text("\n".join(out) + "\n", encoding="utf-8")


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    carpeta = Path(sys.argv[1]) if len(sys.argv) > 1 else CARPETA
    for n in INFORMES:
        p = carpeta / n
        if not p.exists():
            print("No existe:", p)
            continue
        for c in extraer(p):
            print(f"{c['informe']:<18} {c['tabla']:<24} {c['origen'][:70]:<70} {c['archivo']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
