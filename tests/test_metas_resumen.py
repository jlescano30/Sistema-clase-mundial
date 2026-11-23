"""La meta sale SOLO del bloque «Resumen» de 01.Original › General (debajo hay otros cuadros con filas «Mexico»)."""
import openpyxl

from scm import metas


def _excel(tmp_path, extra):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "General"
    filas = [("TOTAL a engastar en Peru", 7342912), ("Resumen", None), ("Mexico", 5912912), ("Nov Nacional", 575000),
             ("Nov Exportaciones", 1243000), ("Dic Nacional", 599000), ("Dic Exportaciones", 1013000),
             ("Imprevistos + oportunidades", 350000), (None, None), ("Gran total", 9692912)] + extra
    for f in filas:
        ws.append(list(f))
    p = tmp_path / "01.Original.xlsx"
    wb.save(p)
    return p


def test_ignora_cuadros_debajo_del_resumen(tmp_path):
    # 23/11: se agregaron cuadros «Objetivo» con otra fila «Mexico» (1,902,320 y un % 0.1199)
    p = _excel(tmp_path, [("Objetivo", "Noviembre"), ("Mexico", 1902320.64), ("Objetivo", "Noviembre"), ("Mexico", 0.1199)])
    m = metas.leer_original(p)
    assert m["mexico"] == 5912912 and m["total"] == 9692912
    assert metas.metas(tmp_path)["total"] == 9692912
