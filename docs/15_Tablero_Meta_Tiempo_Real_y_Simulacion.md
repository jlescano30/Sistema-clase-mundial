# 15 · Tablero «Meta 05/01», tiempo real, simulación diaria y conexiones

Para: el equipo de Data & Analytics y TI, y como referencia para la Gerencia. Fecha: 08/11/2026.
Documentos relacionados:
- [16](16_Queries_PowerBI_en_SQL.md): queries de los Power BI en SQL.
- [17](17_Cerebro_Agentes_y_MCP.md): cerebro, agentes y MCP.
- [18](18_PCP_en_Base_de_Datos.md): el PCP en base de datos.

## 1. ¿Tiempo real directo o capas bronce, silver y gold?

**Recomendación: las dos cosas, cada una para lo suyo.**

| Necesidad | Camino | Por qué |
|---|---|---|
| Seguimiento operativo del día: cuánto se engastó, quién vino, máquinas en uso | **Directo a producción, en vivo.** `sql/ops/*.sql` y `scm.ops`, con un usuario de solo lectura, `ApplicationIntent=ReadOnly` y caché de 60 s | El líder necesita el dato de hace minutos. Pasar por tres capas agrega horas de retraso |
| Meta, brecha acumulada, simulación, recomendaciones, histórico | **Gold** (`scm.actualizar`: Satélite + PCP + Hub → Gold), recalculado con cada «⟳ Actualizar» y cada 30 min | Son cálculos sobre varios días y fuentes. Deben ser reproducibles y auditables |
| Análisis mensual, Power BI corporativo, Lakehouse | Bronce / silver / gold en 60.28 | Calidad y gobierno de datos de largo plazo |

**El «⟳ Actualizar» del tablero:**
1. Ejecuta el SP de Satélite al momento.
2. Recalcula el Gold en 1–2 minutos.
3. Recarga la pantalla.

El retraso real queda en minutos, no en horas. No hace falta eliminar las capas: el Gold de la Torre ya es un «gold operativo» que se recalcula a pedido.

**Buenas prácticas mínimas para no frenar el avance:**
- Usuario de solo lectura en producción (`sql/ops/permisos.sql`).
- Credenciales solo en `.env`.
- Consultas con `NOLOCK` y timeout de 20 s.
- Nada más que eso por ahora.

## 2. El tablero `/tablero` (diseño del boceto)

| Bloque | Qué muestra | Fuente |
|---|---|---|
| Total a entregar al 05/01 | **9,064,608**: entregado (PT) y lo que falta | Meta unificada (`scm.monitor.META_DEFECTO`) |
| Alerta | Semáforo, «ayer X % de la meta» y lo que hay que hacer hoy frente al ritmo | `scm.parte` |
| México 5,764,608 · Regulares nov 1,600,000 · Regulares dic 1,700,000 | **Vamos** y **Nos falta**, cada uno con su barra de avance | PT de OF México (Hub); PT ingresado a almacén en noviembre (PCP) |
| Flujo pendiente | Por etapa: hecho desde el 02/11, falta, hoy debe y ritmo | Gold + PCP |
| Debimos vs hicimos por líder | Una tarjeta por área: hoy debes hacer, ayer hiciste y lo que debías, personas, eficiencia, y la tabla día por día | Gold y el registro de la BD del PCP (`/pcp`) |
| Simulador diario 02/11 → 05/01 | Operarios por turno, editables para L-V, sábado y domingo. Además: eficiencia, probadores, feriados y escenarios | `scm.simulacion` (también en JS) |
| Qué hacemos para cumplir | Recomendaciones y comparación de escenarios | `scm.parte` + `scm.simulacion` |
| Backlog: qué va y qué no va | En fabricación frente a sin MP, control de calidad, por lotear y stand by | Foto del PCP (`config/directorio_pcp.json`, que pasará a la BD del PCP) |
| Personas que asistieron | Por proceso (Hub) y la foto de Producción | Hub y foto |
| Asistente IA | Chat con preguntas rápidas: feriados, calor, 3 turnos, bono | `POST /api/asistente` |

## 3. Simulación diaria (`scm.simulacion`)

Usa la misma regla que el cuadro de Producción: **engaste del turno = operarios × estándar (8 h) × horas ÷ 8 × eficiencia.**

| Grupo | Máquinas | Estándar por turno de 8 h | Por hora |
|---|---|---|---|
| Planta 1 · Napo 450 (dado redondo) | 23 | 2,500 | 313 |
| Planta 2 · Napo 476 | 17 | 3,500 | 438 |
| Turno noche | 12 | 2,000 | 250 |
| Turno tarde 15–23 (solo con 3 turnos) | 39 operativas | 2,910 (mezcla P1 y P2) | 364 |

- **Horas:** L-V 8, sábado 6 y domingo 5. Los feriados (08/12, 09/12, 25/12, 01/01) no se trabajan salvo que se elija.
- **Capacidad con todo completo:** 141,000 por día.
- **Tope de probado:** probadores × 6,338 por turno. Hay 18 probadores (7 P1, 7 P2, 4 noche), cada uno con biotensil, que prueban, digitan y suben a Satélite.

**Lectura del 08/11:**

| Escenario | Eficiencia 100 % (cuadro) | Eficiencia real 72 % (Satélite) |
|---|---|---|
| Como hoy: día P1+P2 y noche 12 | 5.44 M — no llega | 4.82 M — no llega |
| Plan del cuadro de Producción | 6.00 M — no llega | 5.67 M — no llega |
| **3 turnos 07–15 · 15–23 · 23–07** | 11.7 M — llega el 16/12 | **9.64 M — llega el 24/12** |

Necesario de engaste: 8.09 M (engastado desde el 02/11 más lo que falta).

**Tres conclusiones para la Gerencia:**
1. **El cuadro supone 100 % de eficiencia, pero la real es 72 %.** Hay que planificar con la real.
2. **El probado ya es el tope:** unas 114,000 por día con 18 probadores. Sin más probadores y biotensiles, más máquinas no suben lo registrado.
3. **Con 2 turnos no se llega.** Con 3 turnos sí, pero se necesitan unos 117 engastadores y 42 probadores.

## 4. Conexión a SharePoint (UNIFICADO PCP y el sitio Proyecto Licitación México)

El módulo `scm.sharepoint` ya acepta los enlaces tal como se copian del navegador (`SCM_SP_PCP_URL`, `SCM_SP_CUADRO_URL`).

**Corrección hecha el 08/11:** el `SCM_TENANT_ID` del `.env` no era el tenant de Unilene. El correcto es `e8c4e852-5fb0-422b-99a5-3377121c6422`, verificado con `login.microsoftonline.com/unilene.com`.

| Modo | Para qué | Qué falta |
|---|---|---|
| **Usuario** (ya funciona hasta el login) | Tu PC | Ejecutar **una vez** `cd src; python -m scm.sharepoint --login`, abrir https://microsoft.com/devicelogin, poner el código y entrar con desarrollotic@unilene.com. El token queda en `~/.scm/msal_cache.json` |
| **App** (servidor, sin persona) | Job cada 30 min en Ubuntu | En Entra ID, en la app `7c100955…`: crear un **secreto de cliente** y poner su VALOR en `SCM_CLIENT_SECRET`. Dar el permiso de aplicación `Sites.Selected` y conceder lectura a los sitios ProyectoLicitacin-Mxico y HubdeDatos y al OneDrive de desarrollotic (o `Files.Read.All`). Lo hace TI con un administrador global |

Para el archivo del sitio Proyecto Licitación México, pega el enlace en `.env` y verifícalo:

```ini
SCM_SP_CUADRO_URL=https://unilene.sharepoint.com/:x:/s/ProyectoLicitacin-Mxico/IQAIdVs74O97Q7TcWZ2L55wxARpZJv-3IILKPPOJKhSBGvg
```

```powershell
cd src; python -m scm.sharepoint --probar    # lista cada fuente con su fecha en SharePoint
```

## 5. Power BI

Hay dos formas. Recomendamos la primera:
1. **Llevar las queries al repo y consultarlas directo** (`sql/powerbi/`, `sql/ops/`, `scm.ops`).
   - Es lo que pediste: las consultas de los .pbix quedan versionadas y la Torre las ejecuta en vivo.
   - Detalle en [docs/16](16_Queries_PowerBI_en_SQL.md).
2. **Leer el modelo publicado con la API de Power BI** (`executeQueries` con DAX).
   - **Necesita:**
     - una app de Entra con `Dataset.Read.All`, o un principal de servicio agregado al área de trabajo `ed9153d3-38b1-49c8-95e3-54e18d7248c6`;
     - el ajuste del tenant «Dataset Execute Queries REST API» activado;
     - el ID del modelo semántico del informe «Capacidad PCP».
   - Sirve para leer exactamente lo que muestra el informe, pero depende del refresco de Power BI, que no es tiempo real.

**Sobre «07/11 engastaron 19,622».**
- **Power BI:** Capacidad PCP muestra 19,622, porque corta el día a medianoche.
- **Satélite (SP oficial):** da 20,579 para el sábado 07/11, porque su día va de 07:00 a 06:59.
- **Cuál usar:** la Torre usa el SP, que es la cifra oficial de Satélite.

## 6. Probar en tu PC

```powershell
cd "C:\Unilene\Proyectos IA\sistema-clase-mundial"
python -m pip install -e ".[api,lakehouse,sharepoint,mcp]"
cd src; python -m pytest -q ..\tests; cd ..             # todas las pruebas deben pasar
cd src; python -m scm.satelite --probar; cd ..          # Satélite responde
cd src; python -m scm.ops --probar; cd ..               # consultas en vivo (doc 16)
cd src; python -m scm.pcp_db --init; cd ..              # BD del PCP local en SQLite (doc 18)
cd src; python -m scm.sharepoint --login; cd ..         # una vez: inicio de sesión de SharePoint
.\scripts\actualizar_torre.ps1 -Servidor                # actualiza todo y levanta http://localhost:8080
```

| Abrir | Qué ver |
|---|---|
| http://localhost:8080/tablero | **El tablero nuevo** (Meta 05/01) |
| http://localhost:8080/torre | La Torre con todo el detalle |
| http://localhost:8080/directorio | La página del Directorio |
| http://localhost:8080/pcp | Registro de los líderes, que reemplaza al Excel |
| http://localhost:8080/api/tablero | Los datos del tablero en JSON |

**Para comprobar que funciona:**
1. Pulsa «⟳ Actualizar»: el botón cuenta los segundos y al terminar recarga los datos.
2. En el simulador, elige «3 turnos»: debe decir que se llega.
3. Baja la eficiencia a 60 %: debe decir que no se llega.

## 7. Subir a GitHub (lo haces tú)

```powershell
cd "C:\Unilene\Proyectos IA\sistema-clase-mundial"
git status                       # revisar: no deben aparecer .env ni data/
git add -A
git commit -m "Tablero Meta 05/01, simulación diaria, queries Power BI en SQL, PCP en BD, cerebro y MCP"
git push origin main
```

En el servidor:

```bash
cd /opt/produccion/sistema-clase-mundial && git pull origin main && bash scripts/deploy_rapido.sh
```
