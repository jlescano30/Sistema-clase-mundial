# 07 · Datos del Hub, Control diario y publicación del monitor

## Qué consume el monitor

| Dato | Fuente | Estado |
|---|---|---|
| Asignados, asistieron y faltas por proceso y turno (todos los días) | Hub `AsistenciaOperaciones.csv` (= `DS_AsistenciaOperaciones`) | OK. Sin sábados ni feriados trabajados. El día en curso sale preliminar si el CSV se extrajo antes de las marcaciones |
| Producción y eficiencia de engaste | Hub `Engaste.csv` (= `DS_Engaste`) | OK. Cuadra con PCP INGRESOS (+2.4% en oct) |
| Producto terminado por día | PCP INGRESOS "BOLETA FINAL" hasta su última fecha; después Hub `PedidosProduccion.csv` (`cantidadingresada` por `fechaingreso`) | OK por mes. Por día es irregular (el ingreso se registra al cerrar el lote) |
| Enrollado / ensobrado | Hub `Acondicionado.csv` | **No usable: no trae fecha.** Pedir a TI agregar la fecha (TBMRecordProdCabecera) |
| Sellado SQG/PGA, esterilizado, encajado por turno, metas, merma, paros | **No existe en ningún sistema** | Se llena en `Control_Diario_Produccion.xlsx` |
| Plan diario por proceso | PCP: solo engaste ("Total Programado", semana en curso) | Lo demás lo da la meta del Control diario |
| Pedidos | PCP hoja BD | OK |

Diagnóstico en cualquier momento: `python -m scm.hub` (la misma tabla sale en el monitor, panel "Fuentes de datos y vigencia").

## Control diario (supervisores)

- Generar: `python -m scm.control generar "<ruta>/Control_Diario_Produccion.xlsx"`. Trae precargadas las filas por día × turno × proceso hasta el 05/01, con la meta.
- Se sube a Teams › Proyecto Licitación - México › Torre de control › Seguimiento operativo. Cada supervisor llena las columnas amarillas al cierre de su turno.
- Sin macros: Excel web y Teams no ejecutan VBA, y un `.xlsm` bloquea la coautoría.
- Si el supervisor registra un dato, manda sobre el del sistema (`fuente_*` en `fact_control_proceso_dia`).

## Refresco diario

```bash
cd src
python -m scm.ingest --hub "C:\Unilene\Lakehouse\Datos e IA\Produccion" --control "<Control_Diario_Produccion.xlsx>" [--pcp "<UNIFICADO PCP.xlsm>"]
python -m scm.run
python -m scm.reporte_monitor --copia "<carpeta>/Monitor_Diario_Clase_Mundial.html"
```

Mejor horario: 09:00 (asistencia del T1 ya marcada) y 20:00 (T2). Con OneDrive sincronizando la carpeta del Hub y la de Torre de control, no hay que descargar nada a mano.

## Gold nuevo

- `fact_control_proceso_dia`: día × proceso. Columnas: programados, asistieron, faltaron, meta, producido, eficiencia, brecha, und/persona, merma, minutos de paro y la fuente de cada dato.
- `dim_fuentes_datos`: vigencia de cada dataset.

## Query de asistencia de hoy

`sql/consultas/asistencia_hoy.sql` (contra `DS_AsistenciaOperaciones` en 172.168.60.28).

## Publicar el monitor como link

| Opción | Tiempo | Quién lo ve | Nota |
|---|---|---|---|
| A. Servidor 172.168.20.34 + `docker compose up -d` | 1 día | Red interna: `http://172.168.20.34:8080/monitor` y `/app/monitor` | Ya está el Dockerfile. Sin login: solo dentro de la VPN o la LAN |
| B. A + Entra ID Application Proxy | 2–3 días (TI) | Cualquier cuenta @unilene.com, también en el celular, sin VPN | **Recomendado** (doc 05) |
| C. Pestaña de Teams "Sitio web" apuntando a B | 10 min después de B | Todo el canal Torre de control | El monitor dentro de Teams |
| D. Power BI sobre las tablas `gold_scm` | 1 semana | Licencias Power BI | Para Gerencia, no para operar |

No conviene subir el `.html` a SharePoint como "link": SharePoint descarga los HTML en vez de mostrarlos. Tampoco conviene publicarlo en servicios externos, porque trae clientes y volúmenes.
