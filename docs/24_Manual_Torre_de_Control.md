# Manual de la Torre de Control · Producción de suturas

**Para:** gerencia, jefes de área, PCP, comercial y el equipo de TI que la opera.
**Dirección:** http://172.168.20.34:8280 (red interna de Unilene)
**Responsable:** Data & Analytics

---

## 1. Qué es y para qué sirve

La Torre de Control es **una sola pantalla** que responde una pregunta: **¿llegamos a la meta de producto terminado al 05/01/2027?**

Sigue cada sutura desde que se pide hasta que entra al almacén de producto terminado (PT), pasando por todas las etapas de planta. Así se ve **dónde está el atraso y por qué**.

- Muestra los números de los sistemas (Satélite, Kardex, PCP y los Excel de cada área). **No se digitan a mano** en la Torre.
- Los números los calcula el sistema. El asistente Wilson solo los explica; nunca inventa cifras.
- Cubre cuatro vistas: **Total**, **México licitación** (28 M de suturas, 1.ª entrega de 5.5 M el 05/01/2027), **Nacional** y **Exportación**.

---

## 2. Cómo entrar

1. Desde una PC de la red de Unilene, abre el navegador (Chrome o Edge).
2. Escribe **http://172.168.20.34:8280**.
3. No pide usuario. El aviso «No es seguro» del navegador es normal en la red interna.

En la televisión de planta, pulsa el botón **TV** para ver la pantalla completa y con letra grande.

---

## 3. La barra de arriba

| Botón | Qué hace |
|---|---|
| **⟳ Actualizar** | Trae los datos más recientes de Satélite y los Excel en ese momento (1–2 minutos). Al terminar, la pantalla se recarga sola. |
| **Vista Directorio** | Resumen ejecutivo de una página, listo para imprimir o guardar en PDF. |
| **Programación PCP** | Donde PCP registra el programa del día, las metas y las máquinas paradas. |
| **Glosario** | Qué significa cada término (OF, loteo, dispensado, engaste…). |
| **Torre detalle** | La vista detallada anterior, con todas las tablas. Se abre en otra pestaña. |
| **TV** | Modo pantalla completa para televisores. |
| **◐** | Cambia entre fondo claro y oscuro. |

Debajo del título se lee el estado de los datos:
- **Datos al 25/11**: último día completo.
- **En vivo 25/11 15:30**: hora de la última actualización.
- **meta al 05/01/2027**: fecha de la meta.

El selector **Total · México licitación · Nacional · Exportación** filtra **todas** las pantallas a la vez.

---

## 4. Cómo leer la portada

### 4.1 Meta de producto terminado

Ejemplo real (26/11/2026, vista Total):

| Dato | Valor | Cómo se lee |
|---|---|---|
| META | 9,692,912 | Todo lo que debe estar en almacén de PT al 05/01/2027 |
| ENTREGADO A ALMACÉN | 1,816,331 | Lo que control de calidad ya liberó al almacén de PT (Kardex) |
| FALTA | 7,876,581 | Meta − entregado |
| Barra | 19 % | Avance contra la meta total |

El **recuadro rojo** dice qué pasa si seguimos al mismo ritmo. Por ejemplo: «Ayer 38 % de la meta · faltan 334,002 por día. Con el ritmo actual llegaríamos a 5,752,385 (59 %)». Es el mensaje para Gerencia: al ritmo de hoy **no llegamos**, y dice cuánto hay que producir por día para llegar.

### 4.2 Por proyecto y mes

Cada tarjeta compara un compromiso con lo entregado. Por ejemplo, «Proyecto México · 1.ª entrega: 535,608 de 5,912,912 · 9.1 % · falta 5,377,304».

Haz clic en una tarjeta para ver qué hay en el almacén de ese proyecto.

### 4.3 Del requisito al dispensado

Son los 5 pasos que una orden recorre **antes** de entrar a planta:

| Paso | Qué cuenta | Pregunta que responde |
|---|---|---|
| 1. Requisitos | La meta del periodo | ¿Cuánto nos piden? |
| 2. Pedidos | Unidades con pedido registrado | ¿Comercial ya cargó todos los pedidos? |
| 3. Loteo / OF | Unidades con orden de fabricación | ¿Planeamiento ya abrió las OF? |
| 4. PCP · programado | OF programadas por PCP | ¿PCP ya las programó? |
| 5. Dispensado | OF con material entregado | ¿Almacén ya entregó la materia prima? |

Cada caja lleva el semáforo con su % y un chip **«falta N»**. Al hacer clic en el chip se ve la lista exacta de lo que está esperando ese paso.

> Ejemplo: Loteo / OF al 88 % de lo pedido, **falta 682,182 sin lote**. Hay pedidos que todavía no tienen orden de fabricación, y ninguna planta puede producirlos.

### 4.4 Producción y herramientas

Hay una caja por etapa de planta:

**Engaste → Acondicionado → Esterilizado → Encajado → Control de calidad → Almacén PT**

Al lado están Programación PCP, Flujo E2E y **Pregúntale a Wilson**.

### 4.5 Números diarios por proyecto

Muestra **ayer** contra su meta del día y **hoy en curso**, por etapa y proyecto.

---

## 5. Al entrar a una etapa (por ejemplo, Engaste)

Todas las etapas usan la misma plantilla y el mismo orden:

1. **Todo el proceso.** Franja con las 6 etapas y la actual resaltada; con un clic se salta a otra.
2. **Indicadores con semáforo.** Hoy en curso, ayer, últimos 7 días, mes y acumulado desde el 01/11; % de lo debido; personas y máquinas.
3. **Gráfico diario.** Barra con el número encima y la meta del día como línea roja punteada. Al pasar el mouse se ven el real, la meta, la diferencia y el %.
4. **Acumulado desde el 01/11.** Curva del real acumulado contra la meta acumulada, más una tabla por día: meta, real, % del día, acumulados y brecha. **La brecha acumulada dice cuánto debemos recuperar.**
5. **Por hora** (solo Engaste, el cuello de botella). Las 24 horas desde las 07:00 contra el plan por hora, con su curva acumulada del día.
6. **Día × proyecto.** Cada día separado en México, Nacional y Exportación, con su meta.
7. **¿Por qué falta?** Las OF que esperan esa etapa y cuántos días llevan esperando.
8. **Detalle del área.** En Engaste, por turno y planta.
9. **Fuente y cuadre** (plegable). De qué tabla sale cada número, y el Excel del área comparado con el sistema.

**Cómo se calcula la meta del día.** Todas las etapas (engaste, acondicionado, esterilizado, secado, encajado) cierran el **31/12**. Del 01 al 05/01 quedan 5 días para revisar y liberar.
Meta del día = lo que faltaba al empezar el día ÷ los días que quedaban hasta el 31/12. Si un día no se cumple, lo que faltó se reparte entre los días que quedan y la meta de los días siguientes sube.

**El día de planta va de 07:00 a 06:59.** Lo que se registra de madrugada cuenta en el día anterior, igual que en Satélite. Turnos de engaste: T1 07–17, HE 17–20 y T2 19–05.

---

## 6. El semáforo (igual en toda la Torre)

| Color | Regla |
|---|---|
| 🟢 Verde | ≥ 100 % de lo debido |
| 🟡 Ámbar | 90 – 99 % |
| 🔴 Rojo | < 90 % |
| ⚪ Gris | No hay meta definida |

El color siempre va acompañado de su número.

La **eficiencia** se calcula como producción real total ÷ producción esperada total. **Nunca se promedian eficiencias.**

---

## 7. De dónde sale cada número

| Número | Fuente |
|---|---|
| Engaste por día | Satélite: `TBMEngasteDigitador` (registros cerrados, día 07:00–06:59) |
| Engaste por hora | Satélite: `TBDEngasteAvances` (probado) |
| Acondicionado / ensachetado | Satélite: digitador de acondicionado (ensachetado = mesas 101–103) |
| Esterilizado / secado | Programación de ciclos de esterilización y secado |
| Encajado | Excel 13.Encajado, porque Satélite no lo registra |
| Control de calidad | Kardex: ingreso a cuarentena (CONTRCALID) |
| Entregado (PT) | Kardex: ingreso a almacenes de PT, ya liberado por calidad |
| Transferido | Reporte de transferencia PT de Satélite. Va unos días antes que «entregado»; la diferencia está en cuarentena |
| Proyecto | México = pedido en la lista 86 · Exportación = OF que empieza con PE · Nacional = el resto |
| Meta del día | Lo que falta de la meta (Excel 01.Original) ÷ los días que quedan hasta el **31/12**, con su peso (lun–vie 1 · sáb 0.25 · dom 0.20). Se recalcula cada día |

Las fuentes de producción se leen **solo en modo lectura**: la Torre nunca escribe en Satélite ni en el ERP.

Cuando algo es un **SUPUESTO** o está por **CONFIRMAR**, la Torre lo dice en pantalla.

---

## 8. Cada cuánto se actualiza

- **Sola:** cada 30 minutos, de 06:00 a 22:00.
- **Manual:** con el botón **⟳ Actualizar**, en cualquier momento.
- Si Satélite no responde, la Torre muestra **el último dato bueno** con el aviso «reintentando». Nunca deja la pantalla en blanco por eso.

---

## 9. Wilson, el asistente

Para usarlo, pulsa **«Pregúntale a Wilson»** (abajo a la derecha). Pronto también estará en **Teams**.

Ejemplos de preguntas:
- «¿Cómo vamos?»
- «¿Cuánto engastamos ayer?»
- «¿Qué falta para México?»
- «¿Dónde está el atraso?»

Wilson responde con los mismos números de la pantalla e indica en qué caja verlos. No cambia nada: solo consulta.

---

## 10. Otras pantallas

- **Vista Directorio** (`/#/directorio`). Para el comité: ¿llegamos?, ayer y últimos 7 días por área, los 3 riesgos principales con su responsable, y las decisiones que se necesitan.
- **Programación PCP** (`/pcp`). PCP registra el programa del día por etapa y canal, las metas y las máquinas paradas. **«Anular» no borra el registro:** queda guardado quién lo anuló y cuándo, y deja de contar.

---

## 11. Preguntas frecuentes

**¿Por qué «entregado» es menor que lo producido?**
Lo producido pasa por esterilización, encajado y control de calidad antes de entrar al almacén de PT. «Entregado» cuenta solo lo **liberado** al almacén.

**¿Por qué «Datos al» muestra ayer?**
Porque es el último día de planta completo (07:00 a 06:59). Lo de hoy aparece como «hoy en curso».

**El número de mi Excel no coincide con la Torre.**
Abre la etapa y luego «Fuente y cuadre»: ahí está tu Excel comparado con el sistema, día por día. Si sigue sin cuadrar, avisa a Data & Analytics con la fecha y la OF.

**¿Puedo cambiar un número en la Torre?**
No. Los números se corrigen en el sistema de origen (Satélite, Kardex o PCP) y la Torre los toma en la siguiente actualización.

**La página no abre (ERR_CONNECTION_REFUSED).**
Avisa a Data & Analytics o a TI. Mira la sección 12.3.

---

## 12. Para TI: operación

### 12.1 Cómo está montada

```
Servidor Ubuntu 172.168.20.34 · carpeta /opt/produccion/sistema-clase-mundial
  ├─ contenedor api   → la web y la API (puerto 8280)
  ├─ contenedor job   → recalcula cada 30 min (Satélite → Gold → HTML)
  ├─ contenedor wilson-teams (opcional, perfil «teams») → Wilson en Teams
  ├─ .env             → credenciales (chmod 600, nunca en git)
  ├─ data/            → Gold y bases locales (se conserva aunque se quiten los contenedores)
  └─ /opt/produccion/scm-datos → Excel de entrada
```

### 12.2 Comandos de uso diario

Todos se ejecutan dentro de `cd /opt/produccion/sistema-clase-mundial`.

| Para | Comando |
|---|---|
| Ver el estado | `docker compose ps` |
| Ver los logs | `docker compose logs --tail 60 api` (o `job`) |
| Levantar la Torre | `docker compose up -d api job` |
| Reiniciar sin perder nada | `docker compose restart api job` |
| Probar la salud | `curl -s http://localhost:8280/api/health` |

⚠️ **No uses `docker compose down`, `docker rm` ni `docker system prune`** en este servidor. Quitan la Torre, y no vuelve sola.

### 12.3 Incidente del 25–26/11/2026: la Torre no abría

**Qué se vio.** El 26/11 por la mañana, `http://172.168.20.34:8280` respondía «ERR_CONNECTION_REFUSED». Las otras apps del mismo servidor (Trazabilidad E2E, puerto 80) funcionaban.

**Qué encontramos.**
- `docker compose ps -a` no mostraba **ningún** contenedor de la Torre, ni siquiera detenido.
- La imagen `scm:latest` seguía en el servidor.
- La última actualización de datos fue el **25/11 a las 15:30**.

**Causa.** Los contenedores **fueron quitados**, no se cayeron por un error. Un contenedor que falla queda en el listado como «Exited» o «Restarting», y aquí no había nada. Un reinicio del servidor tampoco los quita, porque tienen `restart: unless-stopped`.

Lo que pasó encaja con alguien que ejecutó `docker compose down` (o `docker rm` / `docker system prune` con la Torre detenida) el 25/11 después de las 15:30. Ninguno de los scripts del proyecto hace eso.

Para confirmar quién o qué fue:
```bash
last -x | head -20                                         # reinicios y sesiones del 25/11
grep -i docker /var/log/apt/history.log | tail             # ¿se actualizó Docker?
sudo journalctl -u docker --since "2026-11-25 15:00" --until "2026-11-26 08:00" | tail -50
history | grep -E "compose (down|rm|stop)|docker (rm|stop|system prune)"
```

**Solución aplicada.** `docker compose up -d api job` con la imagen existente. **No se perdió ningún dato**, porque `data/` y los Excel viven fuera del contenedor.

**¿Puede volver a pasar?** Sí, si alguien vuelve a quitar los contenedores. Para que la Torre se recupere sola hay un **vigilante**:

```bash
crontab -e
# agregar esta línea, guardar y salir:
*/5 * * * * /bin/sh /opt/produccion/sistema-clase-mundial/scripts/vigilante_torre.sh
```

Cada 5 minutos revisa que `api` y `job` estén corriendo; si no, los levanta y lo anota en `~/vigilante_torre.log`. Para un mantenimiento planificado, crea primero el archivo `.mantenimiento` en la carpeta (`touch .mantenimiento`) y quítalo al terminar.

Además, acuerda con Infraestructura que nadie ejecute `down`, `rm` ni `prune` en este servidor sin avisar a Data & Analytics.

### 12.4 Lista de chequeo si la Torre no abre

1. `docker compose ps -a`
   - Vacío → `docker compose up -d api job`.
   - `Restarting` o `Exited` → `docker compose logs --tail 60 api` y enviar el error a Data & Analytics.
2. `docker compose config --quiet && echo OK` → si falla, hay una línea mal escrita en `.env`.
3. `Cannot connect to the Docker daemon` → `sudo systemctl start docker`.
4. Al terminar, `curl -s http://localhost:8280/api/health` debe responder `ok`.

---

## 13. Glosario corto

| Término | Significado |
|---|---|
| **OF** | Orden de fabricación |
| **Loteo** | Asignar lote y OF a lo pedido |
| **PCP** | Planeamiento y Control de la Producción |
| **Dispensado** | Entrega de materia prima a planta para una OF |
| **Engaste** | Unión de aguja e hilo. Es el **cuello de botella** (45 máquinas) |
| **Acondicionado** | Empaque primario (sobre o sachet) |
| **PT** | Producto terminado |
| **Cuarentena** | Producto esperando la liberación de control de calidad |
| **Brecha acumulada** | Meta acumulada − real acumulado: lo que hay que recuperar |
| **Lo debido** | La meta que correspondía hasta ese día, no la meta total |
