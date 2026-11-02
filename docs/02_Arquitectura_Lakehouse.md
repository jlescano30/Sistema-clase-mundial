# 02 · Arquitectura de datos: fuentes → Bronze → Silver → Gold → Dashboard

Principio: **reutilizar** el `medallion_pipeline` y los datasets DS_* que ya corren todos los días a las 02:00. Solo se agregan los inputs del proyecto y las vistas nuevas.

## 1. Mapa

```
FUENTES                                   BRONZE / SILVER (Delta, 172.168.20.34)        GOLD (DWH_DATASET_UNILENE, 172.168.60.28)      CONSUMO
SQL Server 2012 · 172.168.60.20 (lectura)
 SatelliteCore.TBMEngasteDigitador  ───►  silver_satellitecore_tbmengastedigitador ─►  DS_Engaste (existe)          ─┐
 SatelliteCore.TBDRecordProdDetalle ───►  silver_..._tbdrecordproddetalle          ─►  DS_Acondicionado (existe)    ─┼► DS_SCM_ProduccionPersonaDia ─┐
 SatelliteCore.TBMRecordProdCabecera ──►  silver_..._tbmrecordprodcabecera         ─┘                                │                              │
 SatelliteCore.TBMAsignacionArea ──────►  silver_..._tbmasignacionarea             ─►  DS_AsignacionOperaciones     │                              ├► DS_SCM_AvanceDiario ─► Dashboard
 PROD_UNILENE2.AS_AsistenciaDiaria,    ►  silver_prod_unilene2_*                   ─►  DS_AsistenciaOperaciones  ───┘                              │                 Agente IA (Teams)
   AS_MarcaDMS, PersonaMast, HR_Licencias                                                                                                          │                 Power BI
 PROD_UNILENE2.EP_PROGRAMACIONLOTE ────►  silver_prod_unilene2_ep_programacionlote ─►  DS_SCM_PlanDiario ◄── plan por lote                       │
 PROD_UNILENE2.PR_CalendarioFeriados ──►  silver_..._pr_calendarioferiados                                                                         │
SharePoint (Proyecto Licitación - México                                                                                                            │
 › Torre de control › Seguimiento operativo)                                                                                                        │
 inputs_scm.xlsx ──────────────────────►  silver_sharepoint_scm_* ─────────────────►  motor src/scm (escenarios) ─► DS_SCM_Escenarios ────────────┘
```

## 2. Tablas involucradas

### Origen (SQL Server 2012, 172.168.60.20, solo lectura)

| Base | Tabla | Para qué | ¿Ya está en Silver? |
|---|---|---|---|
| SatelliteCore | TBMEngasteDigitador | Tramos de engaste: persona, máquina, cantidad, minutos, paradas | ✅ |
| SatelliteCore | TBDRecordProdDetalle + TBMRecordProdCabecera | Acondicionado: actividad, cantidad, merma, velocidad, máquina/mesa | ✅ (vía DS_Acondicionado) |
| SatelliteCore | TBMAsignacionArea, TBMAreasProduccion, TBMHistoricoPlanilla | Asignación diaria de personal a proceso | ✅ |
| SatelliteCore | TBMHoraExtrasCabecera / Detalle | Horas extra aprobadas | Verificar |
| PROD_UNILENE2 | AS_AsistenciaDiaria, AS_MarcaDMS, PersonaMast, EmpleadoMast, HR_Licencias, PR_VacacionUtilizacion | Asistencia y marcas | ✅ |
| PROD_UNILENE2 | EP_PROGRAMACIONLOTE | **Programación de lotes**: plan por lote | ✅ (lo usa DS_Acondicionado) |
| PROD_UNILENE2 | WH_ItemMast, WH_ClaseSubFamilia | Ítem, familia y calibre | ✅ |
| PROD_UNILENE2 | PR_CalendarioFeriados | Feriados | Verificar |

El BD del Power BI "App Proceso Operaciones" (columnas Fecha, OrdenFabricacion, CodItem, CodSut, Actividad, Cantidad, Merma, Tipo, Maquina, CodPersona, Persona, HoraInicioProceso, HoraFinProceso, TiempoSegundos, Velocidad, CantidadEsperada) sale de **DS_Engaste + DS_Acondicionado**. La hoja `produccion_real` del Excel de inputs tiene exactamente esas columnas, así que se puede pegar el export mientras se termina la conexión automática.

### Gold nuevo (DWH_DATASET_UNILENE, 172.168.60.28)

| Dataset | Grano | SQL |
|---|---|---|
| DS_SCM_ProduccionPersonaDia | fecha × turno × persona × proceso | [load_DS_SCM_ProduccionPersonaDia.sql](../sql/gold/load_DS_SCM_ProduccionPersonaDia.sql) |
| DS_SCM_PlanDiario | fecha × turno × proceso (× lote) | Desde EP_PROGRAMACIONLOTE + inputs (sprint 2) |
| DS_SCM_AvanceDiario | fecha × turno × proceso | [load_DS_SCM_AvanceDiario.sql](../sql/gold/load_DS_SCM_AvanceDiario.sql) |
| DS_SCM_Escenarios | escenario × fecha | Lo escribe `src/scm/run.py` |

Las entradas para el pipeline están en [sql/metadatos/metadatos_scm.json](../sql/metadatos/metadatos_scm.json).

## 3. Migración por etapas

| Etapa | Gold vive en | Real | Inputs | Dashboard lee |
|---|---|---|---|---|
| **Sprint 0 (hoy)** | `data/gold/gold_scm.xlsx` generado con `python -m scm.run` | Se pega en `produccion_real` (export del BD de Power BI) | `inputs_scm.xlsx` local o en SharePoint | El archivo Gold (lo cargas en el navegador) |
| Sprint 1 | El mismo Excel Gold, generado desde SharePoint | `run.py` lee DS_Engaste/DS_Acondicionado (60.28, solo lectura) | `inputs_scm.xlsx` en SharePoint, leído por Graph (ver §4) | El mismo |
| Sprint 2 | Tablas `DS_SCM_*` en 60.28 + CSV en HubdeDatos | Pipeline diario + carril intradía de 15 min | Pipeline (`metadatos_origen_sharepoint`) | CSV del Hub o API |
| Sprint 3+ | Igual | Igual | Igual | Web + Power BI + agente |

Las columnas son las mismas en todas las etapas: migrar no rompe el dashboard.

## 4. Conectarse al Excel de SharePoint sin descargarlo

El archivo vive en el equipo **Proyecto Licitación - México**, canal **Torre de control**, carpeta **Seguimiento operativo**. Igual que en el Dashboard Licitaciones:

1. Registrar una app en Entra ID con el permiso `Sites.Selected` (lectura) sobre ese sitio. Pedirlo a TI.
2. Fijar el archivo por `driveId` e `itemId`; no por nombre, porque los nombres cambian.
3. `GET /drives/{driveId}/items/{itemId}/content` descarga el binario en memoria y `pandas.read_excel(BytesIO(...))` lo lee. No se guarda copia local.
4. Variables en `.env`: `SCM_TENANT_ID`, `SCM_CLIENT_ID`, `SCM_CLIENT_SECRET`, `SCM_DRIVE_ID`, `SCM_ITEM_ID`. Nunca en el código.

Hoy el conector de Microsoft 365 de Claude no encontró la carpeta (quizá falta indexar o hay permisos). Por eso el Sprint 0 usa la copia local.

## 5. Seguridad

- Cuenta de servicio de **solo lectura** en 60.20 y 60.28. Credenciales en variables de entorno. La credencial `usrUSER2` sigue pendiente de rotar.
- Nombres de personas: solo en Gold restringido y en el Excel local. **Nunca en git** (ver `.gitignore`).
- El agente IA consume vistas agregadas o por código de persona, no datos sensibles de RRHH.
