# 16 · Consultas de los Power BI de Producción en SQL y seguimiento en vivo (ops)

**Objetivo:** que lo que hoy calculan los Power BI esté en el repo como SQL y que la Torre lo consulte **en vivo** cada vez
que se pulsa «Actualizar», sin pasar por bronce/silver/gold.

- `sql/powerbi/<informe>/` → SQL nativo **tal cual** de cada tabla del .pbix (`.sql`), el M de las tablas que leen
  Excel/SharePoint (`.m`), el modelo (`_modelo.md`) y las medidas DAX comentadas (`medidas_dax.md`).
  Se regenera con `python scripts/extraer_queries_pbix.py` (pbixray, solo lectura del .pbix).
- `sql/ops/` → consultas de seguimiento operativo parametrizadas `@desde/@hasta` (una por métrica) + `00_vistas_ops.sql`
  (vistas `ops.*` para que TI las cree en una BD de reportes; **no se ejecutan desde el repo**) + `permisos.sql`
  (usuario `torre_lector` de mínimo privilegio).
- `src/scm/ops.py` → las ejecuta en vivo (pyodbc, solo lectura, caché 60 s, timeout 20 s) y arma `resumen_hoy()`.

Todos los orígenes están en el mismo servidor: `ERPBD\SQLSERVER` = **172.168.60.20** (verificado con `@@SERVERNAME`).

---

## 1. Catálogo: informe → tabla → origen → métrica → archivo

### Capacidad PCP (`sql/powerbi/Capacidad_PCP/`)

| Tabla | Origen | Alimenta | Archivo |
|---|---|---|---|
| Pedidos | PROD_UNILENE2: EP_PEDIDO (AP) + EP_PEDIDODETALLE + WH_ItemMast (suturas) | Cantidad Pedidos Ingresados | Pedidos.sql |
| PendientesProduccion | PROD_UNILENE2: pedidos 2026 (≠AN) − Kardex NI/CCI acumulado | **Pendiente de producción** | PendientesProduccion.sql |
| EntregaCC | PROD_UNILENE2: Kardex NI/PRI → CONTRCALID | **Cantidad producida** | EntregaCC.sql |
| EntregaAlmacen | PROD_UNILENE2: Kardex NI/CCI → ALMPRT/ALMLICIT/ALMSD/ALMDRO/ALMMAT/ALMPRO | Cantidad entregada almacén | EntregaAlmacen.sql |
| Engaste | SatelliteCore: TBMEngasteDigitador por **FechaEngaste** (desde 05/2026) ∪ TBDEngasteAvances (ene–abr) | Engaste (tabla por fecha) | Engaste.sql |
| Asistencia | SatelliteCore TBMAsignacionArea/TBMArea/TBMCentroProceso + PROD_UNILENE2 AS_MarcaDMS, AS_AsistenciaDiaria, PR_VacacionUtilizacion, HR_Licencias | **Operarios en planilla**, Operarios en Engaste/Enrollado, faltas | Asistencia.sql |
| Enrollado | Excel `\\172.168.20.23\...\INGRESO UNIFICADO AE.xlsm` (hasta 17/05) ∪ Enrollado (2) | Enrollado | Enrollado.m |
| Enrollado (2) | SatelliteCore TBMAcondicionadoDigitador `Cantidad − MermaSobre` | Enrollado (desde 18/05) | Enrollado_2.sql |
| OperariosPCPSuturas | SharePoint `Información operarios PCP Suturas.xlsx` (Tabla1) | Services (horas/8), producción estimada operario·día | OperariosPCPSuturas.m |
| PCP / evolutivoPCP / INGRESOS / Sin MP | SharePoint `UNIFICADO PCP.xlsm` (hojas PCP, evol, INGRESOS, SIN MP) | Pendientes por etapa, sin MP, x lotear | PCP.m, evolutivoPCP.m, INGRESOS.m, Sin_MP.m |
| SeguimietoProduccion | SatelliteCore + PROD_UNILENE2 + DM_VENTAS + UNILENE_REPORTEADOR (EXEC usp_Satelite_ReporteMateriaPrimaFaltante2) | Falta MP | SeguimietoProduccion.sql |
| OrdFabricacion, TipoVenta, Prog_lote, actualizacion | PROD_UNILENE2 | relaciones / dimensiones | *.sql |

### LC_Engaste (`sql/powerbi/LC_Engaste/`)

| Tabla | Origen | Alimenta | Archivo |
|---|---|---|---|
| Engaste | TBMEngasteDigitador (Estado≠E, por FechaEngaste) + EP_PROGRAMACIONLOTE + ISTAG + AlambresBonoCP | Engastes, Eficiencia, Productividad, Máquinas, Uso, Disponibilidad, OEE | Engaste.sql |
| MermaEngaste | TBDEngasteAvances (Estado I) + TBMEngaste | Merma | MermaEngaste.sql |
| BonoEngaste | TBMEngasteDigitador + AlambresBonoCP (cuotas) | Bono | BonoEngaste.sql |
| Asistencia | igual a Capacidad PCP pero con EXISTS por persona, centro 4 | Asistencia / Inasistencia por turno (ENGASTE - TURNO 1, TURNO 2, ESPECIALIDAD, PROBADO…) | Asistencia.sql |
| MetaEngaste | SharePoint UNIFICADO PCP.xlsm hoja PCP (columna ENGASTE) | Meta / avance | MetaEngaste.m |
| Engastador, Item, Actualizacion | PersonaMast (nombres), DIM_PRODUCTO, getdate() | dimensiones | *.sql |

### LC_Acondicionado (`sql/powerbi/LC_Acondicionado/`)

| Tabla | Origen | Alimenta | Archivo |
|---|---|---|---|
| Acondicionado | TBDRecordProdDetalle/Cabecera + TBDConfiguracion (break/almuerzo) + tiemposAcond_Det | Acondicionado, Eficiencia, Merma, Productividad | Acondicionado.sql |
| Asistencia | igual a LC_Engaste, centro 21 | Asistencia / Inasistencia | Asistencia.sql |
| MetaAcondicionado | SharePoint UNIFICADO PCP.xlsm (columna ACOND,) | Meta | MetaAcondicionado.m |
| Personas, Item, Actualizacion | dimensiones | | *.sql |

### Tiempos PCP (`sql/powerbi/Tiempos_PCP/`)

| Tabla | Origen | Alimenta | Archivo |
|---|---|---|---|
| SeguimietoProduccion | mismo SQL que Capacidad PCP | Tiempo pedido→activación, activación→loteo, loteo→entrega, pedido→entrega | SeguimietoProduccion.sql |
| Producto | WH_ItemMast + DM_VENTAS.DIM_PRODUCTO (suturas PT) | filtros familia/subfamilia | Producto.sql |
| TipoVenta | CO_TipoVenta | filtro | TipoVenta.sql |

---

## 2. Cómo se calculan los KPI de las capturas

### Capacidad PCP

| KPI | Cálculo | Prueba en vivo 08/11/2026 |
|---|---|---|
| **Operarios en planilla 45** | `Operarios Planta hoy` = Σ asistió (marcó reloj) de los 6 centros de proceso **en la última fecha del filtro (hoy)** + horas de services / 8 | 08/11 (domingo): 7 engaste + 2 probado + 20 acondicionado + 11 encajado + 4 secado + 1 adm = **45** ✔ |
| **Pendiente de producción 3.533.452** | pedido acumulado (pedidos 2026, estado ≠ AN, suturas) − entregado a almacén acumulado (Kardex CCI de esas OF), al cierre de la última fecha | ops 08/11: **3 533 308** (diferencia de 144 und = movimientos posteriores a la captura). 07/11: 3 598 078 |
| **Cantidad producida** | Σ Kardex NI/PRI → CONTRCALID en el rango | 02/11 30 444 · 03/11 20 900 · 04/11 29 316 · 05/11 44 275 · 06/11 67 542 · 07/11 137 948 |
| Engaste (tabla) | Σ TBMEngasteDigitador.Cantidad por **FechaEngaste** (día calendario), Estado ≠ E | 02/11 **86 134** ✔ · 03/11 **105 977** ✔ · 04/11 **115 070** ✔ · 05/11 **103 788** ✔ · 06/11 109 133 (captura 108 900) · 07/11 22 266 (captura 19 622): siguen entrando registros digitados después |
| Operarios en Engaste | asistió del centro 4 (todas sus áreas, incluido probado) + services/8 | 07/11 = **28** ✔ (23 engaste + 5 probado) |
| Engaste real operario día | Engaste / Operarios en Engaste | 07/11: 19 622 / 28 ≈ 701 |
| Enrollado / Operarios en Enrollado | TBMAcondicionadoDigitador `Cantidad − MermaSobre` / asistió centro 21 | 07/11: 35 626 / 34 |

### LC_Engaste

Engastes, Eficiencia (Σcant / Σ cantidad esperada por und/h teórica), Merma (Σmerma / (Σmerma + Σcant)), Bono, Máquinas
(distintas PREE-nn), Uso (horas máquina / (máquinas × 9,1 h)), Disponibilidad (máquinas / 36), OEE = Eficiencia × Uso × (1 − Merma),
Asistencia por área (ENGASTE - TURNO 1 / ENGASTE - TURNO 2 / ESPECIALIDAD - TURNO 1 / PROBADO TURNO 1…), con Hoy / Ayer / Mes.
Detalle de fórmulas: `sql/powerbi/LC_Engaste/medidas_dax.md`.
Prueba ops del 07/11 (día Satélite): 20 579 und, eficiencia 65,8 %, merma 4,6 %, 23 máquinas, uso 45,9 %,
disponibilidad 63,9 %, OEE 28,8 %, 28 presentes (programados 58, 29 faltas injustificadas, 1 vacaciones).

### LC_Acondicionado

Acondicionado (record de producción ENR/ENS/ALU/ETI), Eficiencia = Σcant / Σ(segundos netos / segundos estándar),
Merma, Productividad (und / operario / 9,1 h). Verificado: Enrollado 02/11 36 308 · 03/11 38 391 · 04/11 35 290 · 05/11 36 721,
misma cantidad esperada que el .pbix. El record va con retraso (al 08/11 lo último cargado era el 05/11).

### Tiempos PCP

Tiempo pedido→activación = promedio por pedido del máximo de días entre la fecha del pedido y la activación (última vez
que el pedido figuró con MP faltante; si nunca faltó, el mismo día). Si falta la fecha final se cuenta hasta ayer.
Prueba ops (pedidos del 02 al 07/11, 71 pedidos): pedido→activación 1,6 d · activación→loteo 0,4 d · loteo→entrega 9,3 d.
(Con un rango tan corto los tiempos que «cuentan hasta ayer» son indicativos; usar meses completos para comparar con el informe.)

---

## 3. ¿Por qué el engaste de Power BI difiere del de Satélite? ¿Cuál usar?

| | Power BI (Capacidad PCP, LC_Engaste) | Satélite (SP `usp_Satelite_ReporteEngasteDigitador`) = **ops** |
|---|---|---|
| Día | `FechaEngaste` = fecha **calendario** de FechaInicio (00:00–23:59) | `FechaInicio − 7 h` → día de **07:00 a 06:59** |
| Estado | `<> 'E'` | `= 'R'` |
| OF | Capacidad PCP: todas · LC_Engaste: solo con ítem PS% + ISTAG | solo OF que existen en EP_ProgramacionLote + WH_ItemMast + familia/subfamilia |

Consecuencia: la **madrugada del turno noche (00:00–06:59)** cae en Power BI en el día **siguiente**; en Satélite, en el día en
que empezó el turno. Ejemplo verificado (día Satélite / corte Power BI): 02/11 85 001 / 86 134 · 03/11 109 454 / 105 977 ·
04/11 110 439 / 115 070 · 05/11 106 487 / 103 788 · 06/11 97 715 / 109 133. Además el SP descarta OF mal digitadas
(p. ej. «PE117-26», 480 und el 04/11, que no existe en el ERP).

**Usar el de Satélite (ops)** para el seguimiento diario y la meta: un turno de producción queda entero en un solo día,
cuadra al 100 % con la cifra oficial que ve planta (y con Grafana), y no castiga el día actual con la madrugada del anterior.
`06_engaste_corte_powerbi.sql` queda solo para conciliar contra los informes.

Prueba en vivo `python -m scm.ops --probar --desde 2026-11-02 --hasta 2026-11-07`:

| Día | DIA | NOCHE | ops (Satélite) | SP oficial | Power BI (calendario) |
|---|---|---|---|---|---|
| 02/11 | 61 097 | 23 904 | 85 001 | 85 001 | 86 134 |
| 03/11 | 80 575 | 28 879 | 109 454 | 109 454 | 105 977 |
| 04/11 | 84 692 | 25 747 | 110 439 | 110 439 | 115 070 |
| 05/11 | 83 728 | 22 759 | 106 487 | 106 487 | 103 788 |
| 06/11 | 82 984 | 14 731 | 97 715 | 97 715 | 109 133 |
| 07/11* | 19 697 | 882 | 20 579 | 20 579 | 22 266 |

\* 07/11 (sábado) aún recibía registros digitados el 08/11.

---

## 4. Consultas ops (`sql/ops/`)

| Archivo | Función `scm.ops` | Contenido |
|---|---|---|
| 01_engaste_dia_turno.sql | `engaste_dia_turno` | cantidad, engastadores, probadores, máquinas, minutos, cantidad esperada por día Satélite y turno DIA/NOCHE |
| 02_engaste_maquina.sql | `engaste_maquina` | por máquina PREE-nn (uso, disponibilidad, OEE) |
| 03_engaste_operarios_dia.sql | `engaste_operarios` | por engastador (código) y día |
| 04_probado_probador.sql | `probado_probador` | por probador (código) y máquina de probado |
| 05_merma_engaste.sql | (`resumen_hoy`) | merma de probado |
| 06_engaste_corte_powerbi.sql | — | corte de Power BI, solo para conciliar |
| 07_acondicionado_dia.sql | `acondicionado_dia` | record de producción por actividad + digitador de acondicionado (sellado) |
| 08_asistencia_area.sql | `asistencia_area` | programados, asistió, faltó, vacaciones, permisos, injustificados por centro/área |
| 09_pendiente_produccion.sql | `pendiente_produccion` | pendiente al cierre de cada día (≈5 s) |
| 10_pedidos_ingresados.sql | `pedidos_ingresados` | por día y tipo de venta |
| 11_entregado_almacen.sql | `entregado_almacen` | producido (PRI→CC) y entregado (CCI→almacén) |
| 12_tiempos_activacion.sql | `tiempos_activacion` + `resumen_tiempos` | pedido → activación → loteo → entrega |

Cada archivo corre tal cual en SSMS (el bloque `-- <parametros>` trae fechas de ejemplo); `ops.py` reemplaza ese bloque por
`DECLARE @desde date = ?, @hasta date = ?;`. Todas son SELECT con `NOLOCK`; las pruebas (`tests/test_ops.py`) fallan si
aparece INSERT/UPDATE/DELETE/DDL/EXEC o NombreCompleto.

`resumen_hoy(fecha)` devuelve por área (ENGASTE, ACONDICIONADO, ENCAJADO, SECADO_SELLADO): `hicimos`, `personas_presentes`,
`asistencia`, `eficiencia` (+ turnos, merma, máquinas, uso, OEE para engaste), y además producido a CC, entregado a almacén
y pendiente. Eficiencia = Σcantidad con estándar / Σesperada (regla del repo; `eficiencia_pbi` = Σcantidad / Σesperada como Power BI).

### Configuración (.env)

`SCM_OPS_USER`, `SCM_OPS_PASSWORD`, `SCM_OPS_SERVER` (respaldo `SCM_VIVO_*`), `SCM_OPS_DATABASE` (SatelliteCore por
defecto), `SCM_OPS_TTL` (60), `SCM_OPS_TIMEOUT` (20). Sin red o sin respuesta → `OpsError` con mensaje claro, sin colgar.

### Relación con lo existente

- `scm/satelite.py` (SP + detalle) sigue siendo la fuente del parte de engaste del Gold; ops usa la misma regla de día.
- `sql/vivo/01_vistas_torre_vivo.sql` + `scm/vivo.py` (vistas `torre.*`, aún no creadas por TI): usan FechaEngaste (corte
  calendario) y Estado ≠ 'E', por lo que **no cuadran con Satélite**. Recomendación: que TI cree `ops.*` en lugar de
  `torre.vw_produccion_registro`, y que la pestaña «En vivo» de la Torre (api.py/vivo.py, fuera del alcance de este cambio)
  pase a leer `scm.ops`. No se borró nada de `torre.*`.

## 5. Pendientes / CONFIRMAR

- Disponibilidad de máquinas: el informe divide entre **36**; la Torre modela **45** máquinas de engaste.
- Bono (LC_Engaste): los IIF están anidados de menor a mayor → siempre aplica la cuota del 65 %. Validar con RRHH.
- MetaEngaste/MetaAcondicionado: fecha de 9 dígitos en oct–dic (meta vacía). Corrección: `Date.ToText([Fecha], "yyyyMMdd")`.
- «Enrollado» de Capacidad PCP es en realidad el digitador de acondicionado (TBMAcondicionadoDigitador, `Cantidad − MermaSobre`);
  02/11 y 07/11 tienen MermaSobre atípica (26 128 y 25 593): revisar digitación.
- Services (horas/8) y «producción estimada operario día» vienen de un Excel manual en SharePoint: no tienen equivalente SQL.
- Asistencia de Capacidad PCP con LEFT JOIN a marcaciones tarda > 5 min en vivo; ops usa la versión EXISTS de LC_Engaste.
  Diferencia de definición: en ops, permisos/vacaciones solo cuentan a quien **no** marcó (en el .pbix se cuentan aunque haya marcado).
- `torre_lector` todavía no existe: hoy se prueba con `usrData`.

## Actualización 09/11/2026: el tablero toma todo de producción, no del Hub

El Hub llega con unas 2 horas de atraso, y algunos archivos, como el PT por OF, con días. Por eso el tablero `/tablero` toma cada etapa **directo de producción** con `scm.ops`. Todas las consultas son de solo lectura y usan una sola conexión con caché de 60 s.

| Etapa | Consulta | Tabla de producción | Cuadra con |
|---|---|---|---|
| Engaste | SP de Satélite | `usp_Satelite_ReporteEngasteDigitador` (día 07:00–06:59) | Satélite (Power BI corta el día a medianoche: 08/11 PBI 2,279 = 1,397 + 882 del turno noche) |
| Enrollado | `07_acondicionado_dia` | `TBDRecordProdDetalle`, actividad ENR | LC_Acondicionado |
| Acondicionado (sellado) | `07_acondicionado_dia` | `TBMAcondicionadoDigitador` | Capacidad PCP, que lo rotula «Enrollado» |
| **Esterilizado** (nueva) | `13_esterilizacion_dia` | `TBMEsterilizacionProgramacion` + `TBDEsterilizacionProgramacionDetalle` | Ciclos y contenedores. **No registra unidades** |
| Etiquetado y troquelado | — | **No existe tabla.** El record `ETI` (Etiquetado AluPol) no se usa desde el 20/08/2026 | El líder registra en `/pcp` |
| PT entregado | `11_entregado_almacen` | Kardex NI/CCI hacia almacenes de PT | Capacidad PCP «Cantidad Entregada Almacén» |
| **PT México / regulares** (nueva) | `14_entregado_almacen_lote` | El mismo Kardex, por lote. El lote es la OF; se cruza con el PCP (OF → LICITACION_MX / REGULAR) | Del 02/11 al 08/11: México 152,316; regulares y otras licitaciones 153,327; total 305,643 |
| Personas de engaste y encajado | `08_asistencia_area` | Asistencia del ERP | — |

**Rendimiento medido el 09/11 con la VPN:**
- La mayoría de las consultas tarda menos de 1 s.
- `14_entregado_almacen_lote` tarda 1.5 s.
- `09_pendiente_produccion` tarda unos 4.8 s. Solo la usa `/api/ops/hoy`, con caché.
- El tablero completo se arma en unos 4 s; con la caché, en menos de 1 s.

Si no hay VPN, el tablero vuelve solo al Gold.

---

## 7. Eficiencia del tablero = medida de Power BI con datos de producción (09/11/2026)

Antes el tablero mostraba «Efic. vs oct.» = hicimos ÷ (personas × und/persona promedio de octubre del Gold). No era la
medida de Power BI y dependía de cuántas personas se contaban (acondicionado salía 778 % con 15 selladores). Se reemplazó por:

| Área | Medida Power BI | Cálculo en vivo (scm.ops) |
|---|---|---|
| Engaste | LC_Engaste `Eficiencia = DIVIDE([Engastes], SUM(Engaste[TiempoMin]))` | Σ `cantidad_pbi` (ítems PS% con ISTAG) ÷ Σ `cantidad_esperada` (minutos × und/h teórica AlambresBonoCP ÷ 60) · `01_engaste_dia_turno.sql`, día Satélite |
| Enrollado y ensobrado | LC_Acondicionado `Eficiencia = DIVIDE([Acondicionado], SUM(CantidadEsperada))` | Σ cantidad ÷ Σ esperada (segundos netos ÷ segundos estándar tiemposAcond_Det), todas las actividades del record · `07_acondicionado_dia.sql` |
| Acondicionado (sellado), esterilizado, etiquetado, encajado | — (Power BI no tiene estándar de tiempo) | «—»: no se inventa |

Meta 65 % (Reporte de Producción.xlsx, hoja «Producción- Eficiencia»). Semáforo: ≥ 65 % verde · 55–65 % ámbar · < 55 % rojo.
«acum.» = Σ/Σ desde el 02/11 (nunca promedio de porcentajes). Personas necesarias = hoy debe ÷ und/persona real de los
últimos 5 días hábiles cerrados (producción), ya no el estándar de octubre.

Validado en vivo 09/11: Engaste 02/11 85,0 % · 03/11 84,6 % · 04/11 77,7 % · 05/11 77,5 % · 06/11 69,0 %;
Enrollado 54,9 % · 56,4 % · 64,1 % · 66,0 % · 53,7 %.
Ojo: ~25 % de las unidades de engaste no encuentran su alambre en AlambresBonoCP; Power BI las cuenta arriba pero no abajo,
lo que infla la eficiencia (con solo unidades con estándar daría ~59 %). Se replica a Power BI; corregir AlambresBonoCP es tarea de Producción/TI.

### 7.1 Todo el tablero con el corte de Power BI (09/11/2026, 12:32)

El tablero ahora usa las consultas de Capacidad PCP tal cual (en vivo, solo lectura):

| Área | Hicimos | Personas |
|---|---|---|
| Engaste | `06_engaste_corte_powerbi.sql` = Capacidad PCP[Engaste] (FechaEngaste, día calendario, Estado ≠ E) | Asistió centro 4 completo = «Operarios en Engaste» |
| Acondicionado | TBMAcondicionadoDigitador Cantidad − MermaSobre = Capacidad PCP[Enrollado] | Asistió centro 21 = «Operarios en Enrollado» |
| PT (encajado) | Kardex NI/CCI = «Cantidad Entregada Almacén» | Asistió centro 7 |

Und/pers. = «Engaste Real Operario Dia» / «Enrollado Real Operario Dia». Eficiencia de engaste = LC_Engaste sobre el mismo día calendario.
Comparado con la captura de Capacidad PCP (actualizada 09/11 12:14): 02–08/11 idéntico en engaste, operarios, und/operario,
enrollado y entregado a almacén; el 09/11 sigue entrando (día en curso). El día de Satélite (07:00–06:59, `01_engaste_dia_turno.sql`)
queda para el parte diario y la simulación del Gold.

---

## 8. Tablero según el flujo de fabricación y las pantallas de Satélite (11/11/2026)

Orden de áreas = `FlujoFabricacionSutura.png`: Engaste → Acondicionado (enrollado, ensobrado, etiquetado, sellado) →
Esterilizado → Secado → Producto terminado. Cada número replica la pantalla de Satélite indicada, con SELECT + NOLOCK.
**El tablero no ejecuta ningún SP de Satélite**: varios escriben en la base (p. ej. `usp_Secado_Programacion_Listar` hace
UPDATE de INI a SEC cada vez que se abre la pantalla; los «Registrar/Eliminar/Finalizar» modifican datos).

| Área / columna | Pantalla Satélite (SP) | Consulta ops | Regla |
|---|---|---|---|
| Engaste · Hicimos | Listado de engaste digitador (`usp_Satelite_ListaEngasteDigitador`) = Power BI Capacidad PCP «Engaste» | `06_engaste_corte_powerbi.sql` | FechaEngaste, Estado R |
| Engaste · Probado | Engastes probados (`usp_ReporteEngastesProbados`) | `18_probado_dia.sql` | TBDEngasteAvances Estado I, por fecha de registro, mismos INNER JOIN |
| Acondicionado · Hicimos | Acondicionado digitador (`usp_Satelite_ListaAcondicionadoDigitador`) | `07_acondicionado_dia.sql` | Cantidad − MermaSobre con la merma topada a la cantidad del registro |
| Acondicionado · Sellado (Satélite) / Merma sobre / Power BI | mismo | `07` | bruto de la pantalla / merma / neto como Capacidad PCP «Enrollado» |
| Acondicionado · Enrollado, Ensobrado, Etiquetado | Record productividad (`usp_listado_TBMRecordProd`, `usp_Satelite_ReporteRecordProductividad`) | `07` | cabecera y detalle Estado R, por Fecha; ENR / ENS+ALU / ETI |
| Esterilizado · Hicimos, Ciclos, Contenedores | Módulo de Esterilización (`usp_Esterilizacion_Esterilizacion_Listar`) | `13_esterilizacion_dia.sql` | Σ cantidad acondicionada de las bolsas/bandejas del ciclo (PRO/EST/DET/FIN), día de HoraInicio |
| Esterilizado · En cola | Esterilizado › Recoger (`usp_Esterilizacion_Recoger_ListarDisponibles`) | `16_cola_esterilizacion.sql` | foto actual |
| Secado · Hicimos, Ciclos, Bandejas | Módulo de Secado / reporte (`usp_Secado_Reporte`) | `15_secado_dia.sql` | ProgramacionSecadoDet, día de FechaInicio, sin ELI |
| Secado · En cola | Módulo de Secado › Pendientes (`SecadoPendiente_List`) | `17_cola_secado.sql` | foto actual; verificado 39 bolsas · 11 770 = pantalla |
| PT · Hicimos | Power BI «Cantidad Entregada Almacén» | `14_entregado_almacen_lote.sql` | Kardex NI/CCI |
| PT · Caja final (PCP) | UNIFICADO PCP (encajado real) = columna «entrega listo en caja final» de los Excel de SharePoint | foto PCP | manual del PCP |
| PT · Producido a CC | Power BI «Cantidad Producida» | `11_entregado_almacen.sql` | Kardex NI/PRI → CONTRCALID |

Personas = asistencia por centro: 4 engaste, 21 acondicionado, 6 secado, 7 encajado (= «Operarios en …» de Capacidad PCP).

**Anomalía detectada (Satélite > Acondicionado digitador):** dos registros con MermaSobre = 23 927 (mayor que su cantidad):
CodigoAcondicionado 29561 (02/11, OF 20802286, bolsa 02-NA4, cantidad 105) y 30802 (07/11, OF 21001246, bolsa 07-SA5,
cantidad 360). Power BI los resta completos (02/11 muestra 28 161 cuando se sellaron 54 289). El tablero topa la merma a
la cantidad del registro y muestra el aviso «Datos a corregir en Satélite» hasta que Producción los corrija.

Los registros digitados tarde (record de enrollado, engaste del turno noche) hacen que el último día suba durante el día
siguiente: el tablero siempre muestra lo que hay en la base en ese momento, igual que Satélite y Power BI al refrescar.

### 8.1 Cruce con los Excel de SharePoint «Torre de control / Seguimiento operativo / Proceso productivo» (11/11/2026)

| Excel | Columna real | Sistema | Resultado |
|---|---|---|---|
| 05.Engaste N | cantidad de engaste | engaste del universo Power BI (ítems PS% con ISTAG, `cantidad_pbi`) | 02/11 85 935 · 04/11 114 590 · 09/11 113 800 ✔ (05 y 07/11 suben luego por digitación tardía) |
| 06.Engaste Ch | cantidad de engaste | engaste total (FechaEngaste, Estado R) = Capacidad PCP | 86 134 · 105 977 · 115 070 ✔ |
| 06 / plantilla | entrega listo en caja final | encajado real de UNIFICADO PCP | 31 744 · 20 996 · 24 312 · 49 671 · 66 654 ✔ |
| 07.Enrollado | cantidad enrollado | sellado del digitador, solo TipoProceso P (pantalla con filtro Producción) | 07/11 61 219 · 08/11 23 763 · 09/11 89 555 ✔; 02–06/11 se tomaron del PCP e incluyen registros luego eliminados |
| 12.Esterilización | cantidad esterilizado | `13_esterilizacion_dia.sql` (día de inicio del ciclo) | 07/11 81 391 · 08/11 24 263 · 09/11 99 370 ✔ (02–06/11 cargados a mano, difieren) |
| 04.Impresión | soporte, caja, troquelado | no hay tabla en Satélite ni ERP | solo Excel |
| 08.Ensobrado | 09/11 54 000 | record ENS casi no se usa | solo Excel |
| 03 Dispensación, 10 Sobre manual, 13 Encajado | — | — | copias sin llenar de la plantilla «Sobre Neumatico» |
| 11.Secado | — | — | la tabla diaria es copia de la plantilla; el sistema sí tiene secado (`15_secado_dia.sql`) |

Ojo: en las copias de la plantilla, el 09/11 «caja final» = 198 070 es la meta diaria (198 070 × peso 1), no un real.

---

## 9. Satélite corregido · SP oficiales con tipo P (18/11/2026)

Satélite corrigió sus pantallas. Desde hoy la Torre replica, con SELECT y NOLOCK (sin ejecutar los SP), estos dos SP con
`@TipoProceso = 'P'` (Producción):

| Área | SP de Satélite | Consulta ops | Regla |
|---|---|---|---|
| Engaste · Hicimos | `usp_Satelite_ReporteEngasteDigitador` | `01_engaste_dia_turno.sql` (por día y turno) · `21` por OF · `19` ciclo | Estado R, TipoProceso P, día = FechaInicio − 7 h (07:00–06:59), INNER JOIN OF / ítem / familia / subfamilia |
| Acondicionado · Hicimos | `usp_Satelite_ReporteAcondicionadoDigitador` | `07_acondicionado_dia.sql` (`cantidad_produccion`) · `21` por OF | Estado R, TipoProceso P, CAST(FechaProduccion AS date), mismos INNER JOIN |

Para reproducir un día D de engaste en Satélite: desde D 07:00 hasta D+1 06:59 con tipo Producción. El turno noche cuenta
para el día en que empieza, y antes de las 07:00 el tablero sigue mostrando como «en curso» el día anterior.

Verificado 02/11–17/11: engaste 1,377,510 y acondicionado 1,404,348; la suma por OF (`21`) = el total del área en los 16 días.
Diferencias contra el corte anterior (día calendario, Estado ≠ E, con reproceso): mismo total de acondicionado y engaste
repartido por día laborable (p. ej. 08/11 11,664 → 28,720; 13/11 120,958 → 107,719).

### Por qué el Excel del «Listado de engastes» no cuadra día por día con la Torre

La pantalla y el «Exportar Excel» del Listado de engastes **filtran por `FechaEngaste`**, la fecha que teclea el
digitador. El SP y la Torre usan el día laborable de `FechaInicio` (07:00–06:59). El turno noche que empieza después de
las 00:00 suele teclearse con la fecha siguiente, así que el Listado lo muestra un día después.

| 17/11/2026 | Registros | Cantidad |
|---|---:|---:|
| Torre (día laborable 17/11) | 279 | **102,384** |
| + turno noche del 16/11 (00:00–06:55 del 17/11), tecleado 17/11 | 35 | 13,201 |
| − inicio 18/11 06:50–06:55 (cuenta para el 17/11), tecleado 18/11 | 4 | 1,203 |
| **= Excel del Listado (filtro 17/11)** | **310** | **114,382** |

Solo cambia el día en que cae el turno noche. Desde el 18/11 la tarjeta de engaste trae la columna **«Listado Satélite»**
(`22_engaste_listado_satelite.sql`), con la cifra exacta de la pantalla para cada día. Para que la pantalla cuadre con el
SP, Satélite debería filtrar el Listado por el día laborable de `FechaInicio`, igual que el SP.

### Inventario de `sql/ops/` (qué usa cada cosa)

| Consulta | La usa |
|---|---|
| 01, 07, 08, 11, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23 | Tablero `/tablero` (en vivo) |
| 01, 02, 03, 04, 05, 08, 09, 10, 11, 12 | `/api/ops/hoy` (`ops.resumen_hoy`) y `python -m scm.ops --probar` |
| 06 | Solo conciliación con Power BI (`--probar`) |
| 00_vistas_ops.sql, permisos.sql | Scripts para TI / DBA (vistas y permisos); la Torre no los ejecuta |

No hay consultas huérfanas: todas tienen un uso.

## 10. Backlog de pedidos en vivo (20/11/2026)

`23_backlog_pedidos.sql` → pestaña **«Backlog de pedidos»** del tablero (`tablero._backlog_pedidos`, clave `backlog_pedidos`).

- **Backlog = pedido − entregado a almacén de PT.** Pedido = `EP_PEDIDO` + `EP_PEDIDODETALLE` (desde el 01/01/2026, estado
  distinto de AN, ítems de sutura). Entregado = Kardex NI/CCI a ALMPRT, ALMLICIT, ALMSD, ALMDRO, ALMMAT, ALMPRO de la OF de la
  línea (`EP_PEDIDODETALLE.NUMEROLOTE`). Si una OF atiende varias líneas, lo entregado se reparte empezando por el pedido más
  antiguo (no se cuenta dos veces).
- **Fecha** = `FECHAREQUERIDA` (año > 2030 = mal digitado → sin fecha). Tramos: antes de este mes, este mes, meses siguientes.
- **Segmento:** México = código de cliente (24326 Impoexpo + clientes de las OF que el PCP marca como Birmex / Insomed /
  Impoexpo + `SCM_CLIENTES_MX`); exportación = TipoVenta EXP; licitaciones = LIC; nacional = el resto. El SQL no lee nombres.
- **«Sin OF»** = línea sin loteo: no se puede fabricar hasta que PCP la lotee.
- **No usar `EP_PEDIDODETALLE.CANTIDADPENDIENTE`:** no descuenta lo entregado a almacén (suma ~14.9 M al 19/11).
- **Validación México:** pedidos de la 1.ª entrega (preparados desde el 01/11, `MX_PEDIDOS_DESDE`) frente a la meta, y de qué
  pedidos sale el PT México del tablero (1.ª entrega / pedidos anteriores / OF sin línea de pedido en el ERP).

Cuadre al 20/11: backlog 4,100,649 (México 2,583,000 · exportación 1,058,431 · nacional 449,570 · licitaciones 9,648). Los
58 pedidos del Excel «Pedidos México al 16-11-2026» (65 líneas, 2,359,584) están todos en el ERP con la misma cantidad e ítem;
el ERP tiene además 3 pedidos de México de noviembre que no están en el Excel (PE00152113, PE00152180, PE00152181 = 264,384).

## 11. Directorio en vivo (20/11/2026)

Página `/directorio` (dashboard/directorio_vivo.html), servida por `/api/directorio`, que es un subconjunto de `/api/tablero` y por eso muestra las mismas cifras. La página anterior sigue en `/directorio/plan`.

### Consultas y fuentes nuevas

- **`24_engaste_planta_turno.sql`**: engaste del digitador con las reglas del SP del «Listado de engastes», repartido en P1_T1 (Napo 450), P2_T1 (Napo 476) y T2 (noche).
  - La planta sale del área asignada al engastador ese día. Especialidad, líder o sin asignación toman la planta de la máquina.
  - La suma de los tres grupos es el Hicimos de la Torre. Cuadre del 02/11 al 19/11: diferencia 0 los 18 días (1,628,471).
- **`08_asistencia_area.sql`**: se agregan los centros 22 (impresión) y 23 (central de esterilización).
- **Simulador**: `scm.metas.plan_diario()` lee 01.Original › Datos (meta por día, acumulado y personas por proceso).
- **Excel de los líderes**: `proceso_productivo.leer_archivo()` guarda todas las columnas numéricas de los días cerrados (personas de día y de noche, etc.).

### Máquinas

Satélite no tiene un maestro con el estado de cada máquina. Solo hay MaquinaMast (secado, 12 equipos) y TBDEngasteDigitadorParadas.

- **Usadas** = máquinas con producción registrada en el día y turno.
- **Operativas** = parámetros de «Engaste por hora» (25 + 19 por turno, menos inoperativas).
- **Paradas** = operativas − usadas.

### Controles automáticos («¿Cuadra todo?»)

- Engaste por planta y turno = Satélite.
- PT de los proyectos = Kardex.
- Meta de engaste del simulador = meta de Perú.
- Satélite contra el Excel de cada líder: al 19/11, engaste −10 %, acondicionado +2.5 %, esterilizado −4.5 %, secado +8.4 % y PT −7.4 %. Los líderes anotan otro corte de día u otro concepto.

## 12. Grafana «Engaste por Personal» frente a la Torre (20/11/2026)

### Por qué no cuadraban

Las dos leen Satélite, pero con reglas distintas. La Torre usa la regla del SP oficial `usp_Satelite_ReporteEngasteDigitador` 'P'.

| | Grafana anterior | Torre / SP de Satélite |
|---|---|---|
| Día | `FechaEngaste` = fecha que teclea el digitador (día calendario) | Día de Satélite: `FechaInicio` de 07:00 a 06:59 del día siguiente |
| Estado | `<> 'E'` | `'R'` y `TipoProceso = 'P'`, con OF en EP_ProgramacionLote + ítem + familia |
| Eficiencia | Σ cantidad (incluye unidades sin estándar) ÷ Σ esperada | Σ cantidad **con estándar** ÷ Σ esperada |
| Merma | `FechaInicio` tecleada del avance, día calendario | Día de Satélite de la hora de registro del avance |

### Cifras medidas el 20/11 a las 13:08

**Ayer, 19/11.** Grafana mostraba 117,750 = 16,823 (noche del 18/11 tecleada como 19/11) + 80,775 (día 19/11) + 20,152 (noche 19/11).

La Torre muestra 102,576 = 80,775 + 20,152 + 1,649. Esos 1,649 son de la noche del 19/11, tecleados como 20/11.

**Hoy, 20/11.** Grafana mostraba 25,345 = 23,696 (día 20/11) + 1,649 (noche 19/11 tecleada como 20/11). La Torre muestra 23,696.

**El «Real acum. día» del cuadro hora por hora (28,535) es otra cosa:** es el **probado** (`TBDEngasteAvances`), que se registra en el momento. El digitador se carga horas después. Por eso se agregó en Grafana el panel «Probado hoy».

**Eficiencia de noviembre:** 238,877 unidades no tienen estándar en AlambresBonoCP.

| | Eficiencia |
|---|---:|
| Con la fórmula anterior | 60.4 % |
| Corregida | 51.8 % |

Por la misma causa salían personas con 158 %. La Torre usa ahora la fórmula corregida (antes replicaba LC_Engaste, que tiene el mismo problema).

### Consultas corregidas

`sql/grafana/engaste_por_personal.sql` tiene un bloque por panel. La tabla de engastadores lee la base 2 veces; la anterior la leía 9.

Validación en vivo del 20/11:

| | Grafana nuevo = Torre |
|---|---:|
| Engastes hoy | 23,696 |
| Engastes ayer | 102,576 |
| Engastes del mes | 1,670,961 |
| Probado hoy | 28,535 |
| Eficiencia hoy | 68.2 % |
| Eficiencia ayer | 54.7 % |
| Eficiencia del mes | 51.8 % |

En la tabla, la suma de «Engaste Mes» es menor que el total del mes por dos razones:
- solo lista a quienes engastaron hoy o ayer;
- excluye el código 24205, igual que la consulta anterior.

### Semáforo de eficiencia (Torre, Directorio y Grafana)

| Rango | Color |
|---|---|
| ≤ 90 % | Rojo |
| Más de 90 % hasta 105 % | Verde |
| Más de 105 % | Azul |

En Grafana se configura así:
- Unidad «Percent (0.0-1.0)».
- Thresholds: Base = rojo, **0.9001** = verde, **1.0501** = azul.
- En la tabla, para las columnas Eficiencia: Cell display mode «Color background».
