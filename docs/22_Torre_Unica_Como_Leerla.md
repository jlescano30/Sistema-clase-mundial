# Torre de Control única: cómo se lee y de dónde sale cada número

Dirección: `http://172.168.20.34:8280/`. Es la única pantalla de monitoreo. Las páginas anteriores redirigen a la Torre:

| Antes | Ahora |
|---|---|
| `/torre` (Torre del Gold) | `/` |
| `/menu` | `/` |
| `/detalle` (Torre detallada) | `/`; cada bloque está en su caja |
| `/directorio` | `/#/directorio` (Vista Directorio) |
| `/directorio/plan` («Plan anterior») | `/#/directorio` |

Hasta que se apruebe su retiro, las páginas viejas se pueden consultar en `/legado/torre`, `/legado/detalle`, `/legado/directorio`, `/legado/menu` y `/legado/plan`.

## Portada
1. **Meta de PT**: meta vigente, entregado, falta y proyección al ritmo actual.
2. **Del requisito al dispensado**: Requisitos · Pedidos · Loteo/OF · PCP programado · Dispensado. Cada caja lleva:
   - el semáforo y su %;
   - el chip «falta N», que lleva a la lista de lo que espera.
3. **Producción y herramientas**:
   - Producción (6 cajas: Engaste, Acondicionado, Esterilizado, Encajado, Control de calidad, Almacén PT);
   - Programación PCP;
   - Flujo E2E;
   - Pregúntale a Wilson.
4. **Números diarios por proyecto**: ayer contra su meta del día y hoy en curso, por etapa, para Total, México, Nacional y Exportación.

El selector de arriba (Total, México licitación, Nacional, Exportación) filtra todas las pantallas.

## Plantilla de cada caja (siempre en este orden)
1. **KPIs con semáforo**:
   - hoy en curso, ayer, últimos 7 días, mes y acumulado desde el 01/11;
   - % de lo debido o eficiencia;
   - personas y máquinas.
2. **Gráfico diario**:
   - barra con el número encima, coloreada según el semáforo;
   - meta del día como línea roja punteada con su valor;
   - al pasar el mouse: real, meta, diferencia y %.
3. **Día × proyecto**: ayer, 7 días, mes y cada día, con la meta de cada celda.
4. **¿Por qué falta?**: OF que esperan esa etapa, con sus días de espera.
5. **Detalle del área**. En Engaste: hora por hora contra el plan por hora, y producción por turno y planta.
6. **Fuente y cuadre** (plegable): de qué tabla sale cada número, y los Excel del área comparados con el sistema.

## Semáforo único
Regla: verde ≥ 100 % de lo debido · ámbar 90–99 % · rojo < 90 % · gris sin meta. Siempre se muestra con su número.
La regla vive en el backend (`tablero.SEMAFORO`) y el front solo la aplica.

## De dónde sale cada número
| Número | Fuente |
|---|---|
| Engaste por día | Satélite `TBMEngasteDigitador` (estado R, día 07:00–06:59); es el mismo dato que Grafana |
| Engaste por hora | Satélite `TBDEngasteAvances` (probado) |
| Acondicionado / ensachetado | Satélite, acondicionado digitador; ensachetado = mesas 101–103 |
| Esterilizado / secado | Programación de ciclos de esterilización y de secado |
| Control de calidad | Kardex PRI a CONTRCALID (ingreso a cuarentena) |
| Entregado (PT) | Kardex NI/CCI a almacenes de PT (liberado por control de calidad) |
| Transferido | «Reporte de transferencia PT» de Satélite: va unos días antes que el entregado (la diferencia está en cuarentena) |
| Proyecto | México = pedido en la lista 86 · Exportación = OF que empieza con PE · Nacional = el resto |
| Meta del día | Excel 01.Original repartido por día hábil |
| Encajado | Excel 13.Encajado (Satélite no lo registra) |

Toda serie diaria por proyecto sale de una sola función (`tablero._flujo` → `flujo.etapas[].proyectos[p].dias`). Con ella se dibujan el gráfico, la tabla día × proyecto, la portada y la Vista Directorio.

## Vista Directorio (`/#/directorio`)
Página ejecutiva que se puede imprimir o guardar en PDF. Tiene cuatro partes:
1. ¿Llegamos a la meta?: semáforo grande, meta, entregado, falta y proyección.
2. Ayer y últimos 7 días por área y proyecto.
3. Los 3 riesgos principales: las áreas más atrasadas, con su responsable.
4. Las decisiones que se necesitan.

## Programación PCP (`/pcp`)
- **Qué registra PCP.** Solo lo que ningún sistema tiene: el programa del día por etapa y canal, las metas y las máquinas paradas.
- **Prioridad en la Torre.** El programa de PCP manda en el plan por hora de Engaste. Si no hay programa, se usa el Excel 05; si tampoco hay Excel, la capacidad de las máquinas. La Torre muestra qué fuente usó.
- **«Anular».** Es un borrado lógico. La fila queda en la base con quién y cuándo la anuló, y deja de contar. Si se vuelve a registrar, se reactiva.
- **Dónde se guarda hoy.** En `data/pcp.db` (SQLite).
- **Para pasar a SQL Server 60.28**, en este orden:
  1. El DBA corre `sql/pcp/01..04`.
  2. Se define `SCM_PCP_DB_URL` en el `.env` del servidor.
- **Pestañas ocultas.** «Registro del turno» y «Asistencia» están ocultas porque Satélite ya lo registra. Se ven con `/pcp?todo=1`.

## Rendimiento
- `/api/resumen` (~85 KB, ~19 KB comprimido) carga la portada al instante.
- `/api/tablero` (detalle) llega después. Con gzip baja de 1,7 MB a ~150 KB por la red.
- La Torre se recalcula sola cada 10 minutos. Si producción no responde, se muestra el último dato bueno con el aviso «reintentando».

## Wilson
Es el mismo motor en la web («Pregúntale a Wilson»), Teams y WhatsApp. Cada respuesta indica la caja de la Torre donde verla. En Teams y WhatsApp, la línea «Ver en la Torre» aparece solo si `SCM_TORRE_URL` está definido en el `.env`.
