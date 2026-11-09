# 18 · PCP en base de datos (salir del «UNIFICADO PCP.xlsm»)

## 1. Por qué salir del Excel

| Problema hoy (Excel) | Con base de datos |
|---|---|
| Un solo archivo `.xlsm` en OneDrive. Lo edita una persona a la vez, hay copias locales distintas y se rompen fórmulas (`#REF!`, `#DIV/0!` en la hoja PROGRAMACIÓN). | Varios líderes registran al mismo tiempo desde el celular. Cada dato está en una fila con su clave. |
| No queda quién cambió qué ni cuándo. | Cada fila guarda `creado_por`, `creado_en`, `modificado_en` y `registrado_por` (usuario de Entra ID). |
| La producción del día se teclea a mano en la tabla PRODUCCIÓN y el «debimos» no tiene dueño. | Cada área registra su turno: **debimos / hicimos / personas / horas / merma / causa de la brecha**. El dueño del área responde por el número. |
| La Torre de Control y Power BI leen el Excel con parsers frágiles (`scm/pcp.py`) que dependen de filas y columnas fijas. | Vistas SQL estables: `pcp.v_debimos_hicimos`, `pcp.v_backlog_ultimo`, `pcp.v_avance_meta`. |
| La causa de una brecha queda en un comentario o en un chat. | La causa se elige de un catálogo (falta de MP / máquina / personal / calidad / otro) y es **obligatoria** si hicimos < debimos. |

## 2. Modelo

Scripts: `sql/pcp/01_esquema_pcp.sql` (tablas y vistas), `02_datos_iniciales.sql` (catálogos y foto del 08/11/2026), `03_permisos.sql` (roles).
La versión SQLite de pruebas usa los mismos nombres de tablas y columnas (`src/scm/pcp_db.py`).

**Convención:** en el backlog y en el programa, `canal_codigo` (o `familia_codigo`) en NULL significa «total reportado por PCP». Así se puede cuadrar ese total contra la suma de los canales.

### Catálogos

| Tabla | Grano | Clave | Contenido |
|---|---|---|---|
| `pcp.canal` | canal de venta | `codigo` | CD Compra Directa, EXP Exportación, LIC Licitaciones, SP Stock Permanente, VH Venta Horizontal |
| `pcp.etapa` | etapa del backlog | `codigo` | ENGASTE, ACONDICIONADO (= enrollar), ENCAJADO, PT |
| `pcp.familia` | familia de sutura | `codigo` | ÁCIDOS, NO ABSORBIBLES, CATGUT, OFTÁLMICO, MULTIEMPAQUE |
| `pcp.planta` | planta | `codigo` | P1 Napo 450 |
| `pcp.area` | área de planta | `codigo` | engaste, probado, enrollado, acondicionado, sellado, esterilizado, etiquetado, troquelado y encajado/PT. Cada una tiene su etapa, **dueño** y **líder** (nombre y correo) |
| `pcp.turno` | turno | `codigo` | DIA 07–19, NOCHE 19–07, T1 07–15, T2 15–23, T3 23–07 y DIA24 (consolidado del día, solo para lo importado del Excel) |
| `pcp.causa_brecha` | causa | `codigo` | FALTA_MP, MAQUINA, PERSONAL, CALIDAD, OTRO |
| `pcp.maquina` | máquina | `codigo` (PREE-NN) | Planta, área, tipo de dado (REDONDO / CUADRADO), estándar por turno, si está operativa |
| `pcp.capacidad_dado` | dado (calibre de aguja) | `dado` | Máximo por día (columna «MÁX X DÍA» del Excel) |

### Metas y programa

| Tabla | Grano | Clave |
|---|---|---|
| `pcp.meta_mes` | mes × segmento (MEXICO / REGULAR / TOTAL) | (`mes`, `segmento`) |
| `pcp.meta_dia` | día × área | (`fecha`, `area_codigo`) |
| `pcp.programa_dia` | día × etapa × (canal ó familia ó total) | `id`; UNIQUE (`fecha`, `etapa_codigo`, `canal_codigo`, `familia_codigo`). La fila total (ambos NULL) lleva cantidad, horas programadas, horas instaladas y máquinas |
| `pcp.plan_capacidad_dia` | día × planta × turno | PK compuesta. Máquinas y operarios planificados para la simulación |

### Backlog (foto de PCP)

| Tabla | Grano | Clave |
|---|---|---|
| `pcp.backlog_foto` | fecha de corte | `foto_id`; UNIQUE `fecha_corte`. También guarda la meta del mes y las cifras «Falta engastar / enrollar / encajar» de PCP |
| `pcp.backlog_foto_detalle` | foto × etapa × canal | `id`; UNIQUE (`foto_id`, `etapa_codigo`, `canal_codigo`). Columnas `cantidad` y `stand_by` |
| `pcp.backlog_estado` | foto × estado × canal | `id`; estados SIN_MP, CONTROL_CALIDAD, POR_LOTEAR, EN_FABRICACION, TOTAL_PEDIDO |

### Registro diario

| Tabla | Grano | Clave |
|---|---|---|
| `pcp.registro_area_dia` | día × turno × área | `id`; UNIQUE (`fecha`, `turno_codigo`, `area_codigo`). Guarda debimos, hicimos, personas asignadas y presentes, horas, merma, causa y observación. `eficiencia` es una columna calculada (hicimos / debimos). `fuente` vale APP o EXCEL |
| `pcp.asistencia_area_dia` | día × turno × área | UNIQUE igual. Guarda asignados, asistieron, vacaciones, permiso, descanso médico e injustificado |
| `pcp.maquina_estado_dia` | día × máquina | PK (`fecha`, `maquina_codigo`). Si la máquina está inoperativa, el motivo es obligatorio |

### Vistas

- **`pcp.v_debimos_hicimos`:** día × área con Σ debimos, Σ hicimos, brecha y eficiencia (= Σ hicimos / Σ debimos, nunca un promedio).
  - Semáforo: VERDE ≥ 95 %, AMARILLO ≥ 85 %, ROJO por debajo (**SUPUESTO**, lo valida Producción).
  - Si un área registró por turnos, su consolidado DIA24 de ese día no se suma.
- **`pcp.v_backlog_ultimo`:** última foto, por etapa × canal.
- **`pcp.v_avance_meta`:** meta del mes, producido por etapa, falta calculada y falta reportada por PCP.

## 3. Flujo diario

| Cuándo | Quién (dueño) | Qué registra | Dónde |
|---|---|---|---|
| Inicio del día | PCP | Programa del día por etapa, canal y familia, horas y máquinas; meta diaria | `/pcp` › Programa del día (o `POST /api/pcp/programa`, `/meta-dia`) |
| Inicio del turno | Mantenimiento / líder de engaste | Máquinas inoperativas y su motivo | `/pcp` › Máquinas |
| Inicio del turno | Líder de cada área | Asistencia: asistieron, vacaciones, permiso, descanso médico, injustificado | `/pcp` › Asistencia |
| Cierre del turno | Líder de cada área (engaste, probado, enrollado, acondicionado, sellado, esterilizado, etiquetado, troquelado, encajado/PT) | Debimos (viene precargado), hicimos, personas, horas, merma y causa si hubo brecha | `/pcp` › Registro del turno |
| Fin del día / corte | PCP | Foto de backlog: etapa × canal, stand by, estados y «falta …» | `/pcp` › Backlog PCP › Registrar nueva foto |
| Reunión diaria | Jefe de Producción / dueños de área | Revisión de debimos vs hicimos con semáforo y causas | `/pcp` › Debimos vs hicimos (y Torre de Control) |

Cómo se precarga **debimos**:
1. Se toma la meta del día del área.
2. Si no hay meta, se toma el programa del día de su etapa (la fila total o la suma de los canales).
3. El valor se prorratea por las horas del turno: un turno de 12 h recibe 1/2 y uno de 8 h recibe 1/3.

El líder puede corregir el valor precargado.

Los dueños y líderes de área están en NULL hasta que Producción los confirme (**CONFIRMAR**). Se cargan con un `UPDATE pcp.area SET dueno_nombre = …, lider_nombre = …`.

## 4. Migración

- **Fase 0 · siembra:** `python -m scm.pcp_db --importar "UNIFICADO PCP.xlsm"`. El Excel se lee en modo solo lectura y se cargan:
  - el backlog del corte;
  - la producción por día (turno DIA24);
  - la meta diaria de engaste y la meta del mes;
  - el programa por etapa, canal y familia;
  - la capacidad por dado.
- **Fase 1 · doble registro (1 semana):**
  - Los líderes registran en `/pcp` y PCP sigue llenando el Excel.
  - Cada día se compara la producción registrada contra la tabla PRODUCCIÓN del Excel, y la foto de backlog contra el REPORTE DE BACKLOG.
  - Las diferencias se anotan y se corrigen: catálogos, metas y quién registra.
- **Fase 2 · solo BD:**
  - El Excel queda como histórico de solo lectura.
  - PCP registra el programa y la foto en `/pcp`.
  - La Torre y Power BI leen las vistas `pcp.*`.

## 5. Probar en local (sin servidor SQL)

```powershell
cd src
python -m scm.pcp_db --init                       # crea data/pcp.db: tablas, catálogos y foto del 08/11/2026
python -m scm.pcp_db --importar "C:\Unilene\Proyectos IA\Sistema Produccion Clase Mundial\Proyecto Mexico\UNIFICADO PCP.xlsm"
python -m scm.pcp_db --resumen                    # conteos, backlog, debimos vs hicimos, avance de la meta
uvicorn scm.api:app --port 8080                   # abrir http://localhost:8080/pcp
python -m pytest -q ../tests                      # incluye tests/test_pcp_db.py
```

Notas:
- `--importar` acepta `--fecha-corte AAAA-MM-DD`. Por defecto usa la fecha del archivo.
- Reimportar no duplica: se actualizan las filas existentes.
- Los datos de prueba quedan en `data/`, que no va a git.

## 6. Crear en SQL Server (producción)

1. **DBA:** ejecutar en orden, sobre la base elegida (p. ej. `DWH_DATASET_UNILENE` en 172.168.60.28):
   1. `sql/pcp/01_esquema_pcp.sql`
   2. `sql/pcp/02_datos_iniciales.sql`
   3. `sql/pcp/03_permisos.sql`
2. **Usuario de la app:** crear el login `scm_pcp_app` (las instrucciones comentadas están al final de `03_permisos.sql`) y agregarlo al rol `pcp_registro`. Ese rol solo tiene SELECT más INSERT/UPDATE sobre las tablas de registro: sin DELETE y sin DDL.
3. **Lectores:** Power BI y la Torre van en el rol `pcp_lector` (SELECT).
4. **`.env` del servidor de la app** (nunca en git):
   ```
   SCM_PCP_DB_URL=mssql+pyodbc://scm_pcp_app:<clave>@172.168.60.28/DWH_DATASET_UNILENE?driver=ODBC+Driver+18+for+SQL+Server&TrustServerCertificate=yes
   ```
5. **Sembrar desde el Excel:** un usuario con permisos ejecuta una vez `python -m scm.pcp_db --importar <xlsm>` contra esa URL.
6. **Publicar:** `/pcp` va detrás del proxy de Entra ID, que inyecta `X-MS-CLIENT-PRINCIPAL-NAME`. Sin proxy, definir `SCM_API_KEY`.

## 7. API (`/api/pcp`)

| Método | Ruta | Uso |
|---|---|---|
| GET | `/catalogos` | Áreas, turnos, canales, familias, causas, máquinas, dados y umbrales del semáforo |
| GET | `/debimos-sugerido?fecha&turno&area` | Precarga de «debimos» |
| GET / POST | `/registro` | Registro del turno por área (upsert por fecha, turno y área) |
| GET / POST | `/asistencia` | Asistencia por área |
| GET | `/maquinas?fecha` · POST `/maquinas/estado` | Estado del día de cada máquina |
| GET / POST | `/backlog` | Última foto y nueva foto |
| GET / POST | `/programa` | Programa por día (GET con `fecha` o `desde`/`hasta`; POST con una lista de filas) |
| GET | `/debimos-hicimos?area&desde&hasta` | Debimos vs hicimos con semáforo |
| GET | `/avance-meta?mes` | Meta, producido, falta y ritmo necesario por día |
| POST | `/meta-dia`, `/meta-mes` | Metas |
| GET / POST | `/plan-capacidad` | Plan de máquinas y operarios para la simulación |
| GET | `/resumen` | Conteos por tabla |

Las escrituras usan la misma dependencia de usuario que el resto de la app, definida en `scm/seguridad.py`.

## 8. Pendientes / CONFIRMAR

- **Dueños y líderes de área:** confirmar con Producción.
- **Máquinas:**
  - El tipo de dado y el estado de cada PREE-NN se asignaron por número (**SUPUESTO**): 23 redondo + 14 cuadrado operativas, 5 inoperativas.
  - Mantenimiento debe confirmar la lista real.
- **Backlog de acondicionado del 08/11:** la suma de canales (880,322) no cuadra con el total reportado (856,622). CD y VH no se leían en la imagen. La diferencia queda visible en la app.
- **Metas diarias de acondicionado y encajado:** el Excel no las tiene. Hoy debimos = programa de PCP, o 0 si no hay programa.
- **Plan por OF (hoja PCP):** sigue leyéndose con `scm.pcp.plan_of`. Una tabla `pcp.plan_of` sería el siguiente paso.
- **Semáforo:** validar los umbrales de 95 % y 85 %.
