# 14 · Modelo de datos y agente de la Torre de Control

Para: Gerencia de Operaciones, el equipo de Data & Analytics y TI. Las secciones 1 y 2 son para la Gerencia; desde la 3, el detalle técnico.
Fecha: 06/11/2026. Diagramas en `Sistema Produccion Clase Mundial/`:
- `14_Modelo_Datos_Torre.html`: modelo de datos.
- `15_Flujo_Datos_Agente_Torre.html`: flujo de datos.
- `11_Arquitectura_Objetivo_Torre.html`: arquitectura.

## 1. Qué responde la Torre cada día

Cada vez que alguien pulsa **⟳ Actualizar**, o cada 30 minutos en el servidor, la Torre:
- lee Satélite directamente (el SP que llenan los digitadores), SharePoint y el PCP;
- recalcula todo;
- muestra arriba el panel **«🤖 Asistente · parte del día»**, que responde lo siguiente:

| Pregunta | De dónde sale |
|---|---|
| ¿Cuántas suturas engastamos ayer? ¿Y en el turno día y en el noche? | Satélite: SP `usp_Satelite_ReporteEngasteDigitador` + `TBMEngasteDigitador` |
| ¿Cuántas fueron de México y cuántas regulares? | Satélite cruzado con el PCP (OF de Birmex / Insomed / Impoexpo) |
| ¿Cuántas máquinas y engastadores trabajaron? | Satélite (código de máquina y de engastador por registro) |
| ¿Cuántas suturas terminamos (PT)? | Hub de Datos / ERP |
| ¿Cuántos trabajadores asistieron? | Hub de Datos (asistencia) y ReporteAsignacion |
| ¿Cuánto faltó ayer y cuánto llevamos desde el lunes y desde el 02/11? | Meta unificada contra lo real |
| ¿Cuánto hay que hacer por día para cumplir? | Lo que falta ÷ días hábiles que quedan |
| ¿Qué recomienda hacer? | Reglas cuantificadas: noche, máquinas, sábados, México, cuello de botella |

**Ejemplo real del 06/11/2026** (parte generado por el sistema):

> Ayer (jue 05/11) engastamos **93,230** suturas de **213,443** que pedía la meta (44 %): faltaron 120,213.
> - Turno día: 83,898, con 38 máquinas.
> - Turno noche: 9,332, con 11 máquinas.
> - De México salieron solo **3,788** de 137,253 (3 %).
> - Producto terminado: 49,828.
>
> Desde el 02/11 llevamos 398,124 engastadas de 853,772: brecha de 455,648.
>
> Faltan engastar 7,792,693. Para llegar a 9,064,608 al 04/01 hay que engastar **236,142 por día hábil** durante 33 días, y hoy el ritmo es 99,531.
>
> **Recomienda:**
> 1. Subir el engaste en ~136,600 por día.
> 2. En la noche trabajan ~14 máquinas y hay 23 libres: cada máquina extra aporta ~1,570.
> 3. Reparar las 5 inoperativas aporta ~10,400.
> 4. Un sábado al 30 % aporta ~30,000.
> 5. Asignar OF de México a más máquinas: hoy México es solo el 11 % del engaste.

## 2. La meta unificada

| Componente | Suturas | Base |
|---|---|---|
| Proyecto México, 1.ª entrega | 5,764,608 | Cuadro «Diseño vista general» |
| Regulares, noviembre | 1,600,000 | Gerencia Comercial |
| Regulares, diciembre | 1,700,000 | Gerencia Comercial |
| **Total al 05/01/2027** | **9,064,608** | El PT debe estar listo el 04/01 |

**Calendario de la meta:** de lunes a viernes, del 02/11 al 04/01. No cuenta los feriados 08/12, 09/12, 25/12 y 01/01. Son **42 días**.

**Meta por día:**

| Concepto | Noviembre | Diciembre |
|---|---|---|
| México | 137,253 | 137,253 |
| Regulares | 76,190 | 85,000 |
| **Total** | **213,443** | **222,253** |

Los sábados y domingos que se trabajan suman al avance, pero no tienen meta propia.

**Por qué el Directorio y la Torre dan la misma cifra.** Los dos calculan «lo que falta engastar» igual:

- **Fórmula:** México pendiente (5,764,608 − lo engastado de México desde el 02/11) + regulares de noviembre pendientes + diciembre completo.
- **Regulares de noviembre:** se toma el «falta engastar» del PCP (hoja REPORTE DE BACKLOG). Se ajusta de la meta del PCP (1.65 M) a 1.6 M y se le resta lo engastado después de la fecha de la foto.
- **Plazo:** el engaste debe terminar 8 días antes del último día de PT, por el ciclo de probado, acondicionado, esterilizado y encajado.

Para cambiar la meta se edita la hoja `cfg_monitor_meta` del Excel de inputs. Las columnas son: `mes`, `desde`, `hasta`, `licitacion`, `regulares`, `eficiencia_plan`, `no_laborables` y `calendario`. Si la hoja no existe, se usan los valores de `scm/monitor.py` (`META_DEFECTO`).

## 3. Arquitectura en capas (medallón)

```
FUENTES (solo lectura)            BRONCE / SILVER                 GOLD (gold_scm)                  CONSUMO
Satélite SP + TBMEngasteDigitador  scm.satelite ─┐                monitor  (meta, personas)        Torre /torre  (panel parte)
ERP PROD_UNILENE2 (vía SP)                       ├─ inputs_scm.xlsx  ciclo  (real por etapa)       Directorio /directorio
SharePoint: PCP, cuadro, Hub,     scm.sharepoint ┤  (hojas silver)  capacidad (turno día/noche)     Asistente IA /api/asistente
  ReporteAsignacion               scm.ingest ────┘                asesor  (semáforo, planes)       Power BI / SQL 60.28
Manual: Control diario, Reales                                    parte   (parte diario agente)
```

- **Una sola corrida:** `python -m scm.actualizar`. La usan el botón, el job y el script de la PC.
- **Satélite manda en el engaste:** en los días que trae el SP, reemplaza al Hub y al Power BI.
- **Día de Satélite:** va de 07:00 a 06:59. El turno noche, de 19:00 a 06:59, se cuenta en el día en que empezó.

## 4. Modelo de datos Gold

Diagrama: `14_Modelo_Datos_Torre.html`. **Hoy** el Gold vive en `data/gold/gold_scm.xlsx`, una hoja por tabla. **El destino** es el esquema `gold_scm` en SQL Server 172.168.60.28 (`SCM_GOLD_SOURCE=sql`).

### 4.1 Tablas que existen

| Tabla | Grano (1 fila por…) | Clave | Qué guarda | Calcula |
|---|---|---|---|---|
| `fact_monitor_dia` | día | fecha | Meta del día (México + regulares), personas requeridas y presentes, producción, brecha acumulada | `scm.monitor` |
| `fact_ciclo_dia` | día × etapa | fecha, etapa | Meta, plan PCP, real (engaste, acondicionado, esterilizado, encajado), asignados y presentes | `scm.ciclo` |
| `fact_engaste_turno_dia` | día × turno × segmento | fecha, turno, segmento | Engaste por turno día/noche y por segmento (México / otras licitaciones / regular), máquinas y engastadores | `scm.capacidad` |
| `fact_parte_diario` | día desde el 02/11 | fecha | Todo lo del parte: meta, engaste total, de México, día y noche, máquinas, PT, presentes, falta, acumulados, brecha y requerido | `scm.parte` |
| `dim_parte_hoy` | corrida | fecha | Mensaje del asistente, recomendaciones, requerido por día (engaste, México, PT), rendimiento por máquina | `scm.parte` |
| `dim_estado_general` | corrida | fecha | Semáforo, titular, ritmo frente a requerido, cuello de botella y por qué no se cumplió ayer | `scm.asesor` |
| `fact_recomendaciones` | acción | orden | Acciones priorizadas con impacto en und/día | `scm.asesor` |
| `fact_planes_operativos` | calendario × HE × contratación | — | Combinaciones L-V / L-S / L-D, con o sin horas extra y con o sin contratar: si llega o no | `scm.asesor` |
| `fact_headcount_proceso_turno` | día × proceso × turno × rol | — | Asignados, presentes, injustificados y vacaciones | `scm.ingest` (Hub) |
| `agg_personal_proceso` | proceso | proceso_scm | Asignados y presentes hoy, und/persona, requeridos, faltan, cobertura | `scm.monitor` |
| `dim_productividad_proceso` | proceso | proceso_scm | Und por persona por día (ERP de octubre) | `scm.monitor` |
| `dim_proceso_scm` | centro de costo | — | Mapeo de centro de costo a proceso (7 procesos) | `scm.mapping` |
| `plan_pcp_of` | orden de fabricación | orden_fabricacion | Plan del PCP por OF: cantidades y fechas por etapa, cliente, canal, si es México | `scm.pcp` |
| `fact_pedidos` | pedido | pedido | Pedido, ingresado, pendiente, avance, fecha de entrega | `scm.monitor` |
| `fact_semana_dia` | día × etapa × segmento | — | Programado del PCP frente a real desde el lunes | `scm.semana` |
| `dim_fuente_engaste_dia` | día | fecha | Qué fuente se usó cada día (Satélite / Hub / Power BI) | `scm.ingest` |
| `faq_asistente` | pregunta | pregunta | Respuestas deterministas; con ellas el asistente funciona sin IA | `scm.asesor` y `scm.parte` |

### 4.2 Tablas objetivo (siguiente paso en SQL)

| Tabla | Grano | Por qué hace falta |
|---|---|---|
| `dim_fecha` | día | Calendario único: laborable, feriado, semana, ventana del día de Satélite (07:00–06:59). Hoy cada módulo arma el suyo |
| `fact_engaste_registro` | registro de Satélite (`CodigoEngaste`) | El grano más fino: OF, hora, máquina, engastador, probador, cantidad. Hoy vive en la hoja `produccion_real` del Excel de inputs |
| `dim_maquina` | máquina (`PREE-NN`) | Tipo de dado (redondo 2,500 / cuadrado 3,500), si está operativa, planta. Hoy son constantes en `scm/capacidad.py` |

### 4.3 Reglas de datos

- **Nombres de personas:**
  - Las tablas que el asistente IA consulta solo tienen códigos (`cod_engastador`, `cod_persona`).
  - Las tablas con nombres (`dim_persona` y `fact_real_persona_dia`, del simulador) **no** están entre las herramientas del agente.
- **Máquinas:** Satélite deja escribir el código a mano ('PREE11', '11', '023'). Se normaliza a `PREE-NN` y lo que no trae número se descarta.
- **El día en curso** queda marcado `EN CURSO`: el día de Satélite cierra a las 06:59 del día siguiente y la noche se digita con retraso.

## 5. El agente

Tiene dos capas, para que nunca invente números:

1. **Capa determinista** (`scm.parte` y `scm.asesor`):
   - Calcula todas las cifras y redacta el parte y las recomendaciones con reglas.
   - Funciona sin internet y sin clave de API.
   - Es lo que muestra el panel de la Torre y lo que queda en `faq_asistente`.
2. **Capa conversacional** (`scm.agente`, Claude con herramientas, `POST /api/asistente`):
   - El gerente pregunta en lenguaje natural.
   - El modelo llama herramientas que leen el Gold y explica. No calcula.
   - Sin `ANTHROPIC_API_KEY` responde con la capa determinista.

| Herramienta | Para qué pregunta |
|---|---|
| `parte_diario` (**nueva**) | «¿Cuánto hicimos ayer?», «¿cuánto faltó?», «¿cuánto llevamos desde el lunes?», «¿cuánto hay que hacer por día?» |
| `estado_general` | «¿Vamos a cumplir?» |
| `porque_ayer` | «¿Por qué no cumplimos ayer?» |
| `produccion_periodo` / `ciclo_por_dia` | Ayer, semana, mes, rango de fechas por etapa |
| `personas_por_proceso` | «¿Cuántas personas faltan?» |
| `simular_plan` / `planes_operativos` | «¿Y si trabajamos sábados / con horas extra / contratando N?» |
| `plan_mensual`, `pedidos`, `recomendaciones`, `datos_faltantes` | Mes, pedidos, acciones, calidad de datos |

**Reglas de las recomendaciones** (en `scm/parte.py`, función `mensaje`):

- **Brecha de ritmo:** requerido por día − ritmo de los últimos 5 días hábiles cerrados.
- **Noche:** máquinas libres = operativas (37) − las que trabajan de noche. Aporte por máquina = engaste de noche ÷ máquinas de noche, ambos reales.
- **Día:** rendimiento por puesto = engaste del turno día ÷ máquinas del turno día. El aporte de reparar las inoperativas se calcula con ese rendimiento.
- **Sábados:** 30 % del ritmo diario por cada sábado que queda antes del cierre de engaste.
- **México:** ritmo de México frente a lo requerido de México, y qué parte del engaste es México.
- **Cuello de botella aguas abajo:** el proceso con menor cobertura de personas (`agg_personal_proceso`).
- **Producto terminado:** lo que falta de PT ÷ días hábiles hasta el 04/01.

## 6. Ciclo diario de operación

| Hora | Qué pasa |
|---|---|
| 06:00–22:00, cada 30 min | El job del servidor corre `scm.actualizar`: Satélite, SharePoint, Gold y HTML |
| A cualquier hora | Cualquier usuario pulsa **⟳ Actualizar** en la Torre (1–2 minutos) |
| 07:30 | La Gerencia lee el parte: ayer cerrado (incluida la noche hasta las 06:59) |
| 07:00–18:59 | El turno día se ve en vivo, con el dato «en curso» |
| Semanal | PCP actualiza la foto del backlog (`config/directorio_pcp.json`; se automatiza en el paso 3 de la sección 7) |

## 7. Pasos para tener la Torre completa

| # | Paso | Estado | Responsable |
|---|---|---|---|
| 1 | Satélite directo con el SP, botón Actualizar, una sola corrida | ✅ Hecho (commit `558c87b` y este) | Data & Analytics |
| 2 | Meta unificada de 9,064,608, parte diario y agente con `parte_diario` | ✅ Hecho | Data & Analytics |
| 3 | Leer la foto del backlog del PCP desde `UNIFICADO PCP.xlsm`, en lugar del JSON | Pendiente | Data & Analytics + PCP |
| 4 | Usuario `torre_lector` de solo lectura en Satélite y en el ERP (`sql/satelite/permisos.sql`); rotar `usrData` | Pendiente | DBA / TI |
| 5 | Crear el esquema `gold_scm` en 60.28 con `dim_fecha`, `fact_engaste_registro` y `dim_maquina`, y publicar el Gold en SQL (`SCM_GOLD_SOURCE=sql`) | Pendiente | Data & Analytics |
| 6 | Acondicionado y PT con fecha diaria desde el ERP; hoy se toman del Hub, que tiene huecos | Pendiente | TI (ERP) |
| 7 | Desplegar en Ubuntu (`deploy_rapido.sh`) con `SCM_API_KEY`, y abrir la red del servidor a 172.168.60.20:1433 | Listo para ejecutar | TI |
| 8 | Enviar el parte por correo o Teams a las 07:30 (job que lee `dim_parte_hoy`) | Opcional | Data & Analytics |

## 8. Cómo probarlo

```powershell
cd "C:\Unilene\Proyectos IA\sistema-clase-mundial"
cd src; python -m pytest -q ..\tests; cd ..          # 34 pruebas
cd src; python -m scm.satelite --probar; cd ..       # Satélite responde
.\scripts\actualizar_torre.ps1 -Servidor             # corre todo y abre http://localhost:8080/torre
```

En la Torre, el panel «🤖 Asistente · parte del día» aparece debajo de los indicadores. «Día por día desde el lunes 02/11» abre la tabla diaria.

En la pestaña «6 · Asistente IA» se puede preguntar «¿cuánto hicimos ayer y qué hacemos?».
