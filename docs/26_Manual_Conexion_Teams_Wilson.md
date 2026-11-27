# Manual: conectar Wilson (Teams) con la Torre de Control, paso a paso

Para: quien despliega en el servidor (Data & Analytics / Infraestructura).
Servidor de pruebas: `172.168.20.34` · carpeta `/opt/produccion/sistema-clase-mundial`.

```
Persona en Teams ─► Teams ◄── socket de SALIDA (443) ── contenedor wilson-teams
                                                          │  POST http://api:8080/api/wilson/canal  (con SCM_API_KEY)
                                                          ▼
                                             contenedor api (Torre): lista blanca, límite, auditoría, números
```

No se abre ningún puerto de entrada ni se publica nada a internet.

---

## 0. Qué es cada variable y de dónde sale

| Variable | Qué es | De dónde se obtiene | ¿Cuesta? |
|---|---|---|---|
| `SCM_TEAMS_APP_ID` | Id. del bot (Bot ID) | Teams Developer Portal → Tools → Bot management (paso 1) | No |
| `SCM_TEAMS_APP_SECRET` | Secreto del bot (Client secret) | El mismo bot → Client secrets → Add (se ve **una sola vez**) | No |
| `SCM_TEAMS_TENANT_ID` | Id. del tenant de Unilene | Entra ID (portal.azure.com) → Información general → **Id. de inquilino** | No |
| `SCM_API_KEY` | Clave **interna** que inventamos nosotros para que `wilson-teams` hable con la Torre | Se genera en el servidor con `openssl rand -hex 32` (paso 3). No viene de Microsoft ni de Anthropic | No |
| `SCM_WILSON_TEAMS` | Lista blanca: Object ID de las personas que pueden preguntar | Entra ID → Usuarios → la persona → **Id. de objeto** (paso 2) | No |
| `SCM_TORRE_URL` | Enlace «Ver en la Torre» en las respuestas | `http://172.168.20.34:8280` (o el DNS de producción) | No |
| `ANTHROPIC_API_KEY` | **Opcional.** Activa las preguntas libres con Claude | Claude Console (platform.claude.com) → API keys (sección 9) | **Sí, se paga por uso** |
| `SCM_MODELO_IA` | **Opcional.** Qué modelo de Claude usar si hay `ANTHROPIC_API_KEY` | No se obtiene de ningún lado: es un nombre fijo, p. ej. `claude-sonnet-5-5` | Define el precio |

**Sin `ANTHROPIC_API_KEY` Wilson funciona igual** para las preguntas de la Torre (engaste, acondicionado, ayer, hoy,
semana, personas, productividad, ¿cumpliremos?): las responde con reglas fijas sobre el tablero, gratis.
Recomendación para el piloto: **no ponerla todavía** (ver sección 9).

---

## 1. Crear el bot en Teams (una sola vez)

1. Entrar a **https://dev.teams.microsoft.com** con la cuenta de Unilene.
2. **Tools → Bot management → + New Bot** → nombre `Wilson` → Add.
3. En el bot: **Configure → Delivery method → Socket mode** (si no aparece, el bot no es nuevo: crear otro).
4. **Client secrets → Add a client secret for your bot** → copiar el valor **en ese momento** (después no se vuelve a ver).
5. Copiar el **Bot ID** (aparece en la lista de bots).
6. **Apps → + New app** → nombre `Wilson Torre`:
   - *Basic information*: completar descripción corta/larga, nombre del desarrollador `Unilene` y las URL que pida
     (pueden ser la de la Torre). Guardar.
   - *App features → Bot → Select an existing bot* → `Wilson` → alcance **Personal** → Save.
7. **Publish → Download the app package** (zip) para la prueba, o **Publish to your org** para que el administrador de
   Teams lo apruebe (Teams admin center → Aplicaciones administradas).

> Los nombres de los menús del Developer Portal pueden variar un poco; lo importante es: bot nuevo, **Socket mode**,
> secreto copiado, app con ese bot en alcance Personal.

## 2. Sacar el Tenant ID y los Object ID

- **Tenant ID**: https://portal.azure.com → Microsoft Entra ID → Información general → **Id. de inquilino**.
- **Object ID** de cada persona de prueba (empieza contigo): Entra ID → Usuarios → buscar → la persona → **Id. de objeto**.
  Varias personas se separan con coma y sin espacios: `id1,id2,id3`.

Si una persona **no** está en la lista, Wilson se queda callado con ella (a propósito: no filtra datos).

---

## 3. Poner las credenciales en el `.env` del SERVIDOR

> Las credenciales van **solo** en el `.env` del servidor (y en tu `.env` local si quieres). Nunca en git, en el chat
> ni en capturas de pantalla.

### 3.1 Entrar al servidor y respaldar el `.env`

Desde PowerShell en tu PC:

```powershell
ssh rquispel@UNILENELAB.NET@172.168.20.34
```

En el servidor:

```bash
cd /opt/produccion/sistema-clase-mundial
cp .env .env.bak_$(date +%F_%H%M)          # respaldo (no borra nada)
grep -E '^(SCM_TEAMS_|SCM_API_KEY|SCM_WILSON_TEAMS|SCM_TORRE_URL|ANTHROPIC|SCM_MODELO)' .env | sed 's/=.*/=***/'
```

El último comando muestra **solo los nombres** de lo que ya existe (sin valores). Si alguna ya está, en el paso 3.3 se
corrige esa línea en vez de agregar otra (no puede haber dos líneas con el mismo nombre).

### 3.2 Generar `SCM_API_KEY` directamente en el servidor

Así la clave nunca viaja por la red ni pasa por tu PC:

```bash
echo "SCM_API_KEY=$(openssl rand -hex 32)" >> .env
```

### 3.3 Pegar las credenciales de Teams — elige UNA forma

**Forma A (recomendada, la más simple): editar con `nano` y pegar**

1. En tu PC abre `C:\Unilene\Proyectos IA\sistema-clase-mundial\.env` en VS Code y copia (Ctrl+C) solo estas líneas,
   **ya con los valores reales y sin comentarios al final de la línea**:

   ```
   SCM_TEAMS_APP_ID=xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx
   SCM_TEAMS_APP_SECRET=el-secreto-del-bot
   SCM_TEAMS_TENANT_ID=xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx
   SCM_WILSON_TEAMS=tu-object-id
   SCM_TORRE_URL=http://172.168.20.34:8280
   ```

2. En el servidor:

   ```bash
   nano .env
   ```

3. Baja al final con las flechas (o `Alt+/`), **clic derecho** en la terminal para pegar (en Windows Terminal también
   `Ctrl+Shift+V`).
4. Guardar: `Ctrl+O` → Enter. Salir: `Ctrl+X`.

**Forma B: copiar un archivo con `scp` desde tu PC**

1. En tu PC crea `C:\Users\rquispel\teams.env` con las mismas 5 líneas de arriba.
2. En PowerShell **de tu PC** (no en el servidor):

   ```powershell
   scp -o User=rquispel@UNILENELAB.NET "C:\Users\rquispel\teams.env" 172.168.20.34:~/teams.env
   ```

3. En el servidor:

   ```bash
   cd /opt/produccion/sistema-clase-mundial
   cat ~/teams.env >> .env
   shred -u ~/teams.env            # elimina la copia temporal (solo ese archivo temporal)
   ```

4. En tu PC elimina también `C:\Users\rquispel\teams.env`.

### 3.4 Dejar el `.env` limpio y protegido (siempre)

```bash
sed -i 's/\r$//' .env           # quita los saltos de línea de Windows (si no, el secreto queda con un carácter extra)
chmod 600 .env
grep -E '^(SCM_TEAMS_|SCM_API_KEY|SCM_WILSON_TEAMS|SCM_TORRE_URL)' .env | sed 's/=.*/=***/' | sort | uniq -c
```

Debe salir cada nombre **una sola vez** (`1 SCM_API_KEY=***`, `1 SCM_TEAMS_APP_ID=***`, …).

---

## 4. ⚠ Efecto en la página PCP (avisar antes)

Con `SCM_API_KEY` definida, **guardar en `/pcp`** (registros, asistencia, metas) pide la clave mientras la Torre no esté
detrás del inicio de sesión de Entra ID. Ver la Torre y el botón **Actualizar** del tablero **no** cambian.

Qué hacer: dar la clave a las personas de PCP **una sola vez** por un canal privado. En `/pcp`, al final, está el campo
**«Clave de API»**: la pegan ahí y su navegador la recuerda. Para verla en el servidor:

```bash
grep '^SCM_API_KEY=' .env | cut -d= -f2
```

(Es una mejora de seguridad: hoy cualquiera en la red interna puede escribir en PCP.)

---

## 5. Levantar la Torre con la clave nueva

```bash
cd /opt/produccion/sistema-clase-mundial
git pull
docker compose up -d --build api job
docker compose ps                                  # api «healthy» y job «running»
curl -s http://localhost:8280/api/health
```

> Ojo: es `docker compose` (con **o**). `docker compuse` da el error *unknown shorthand flag: 'd'*.
> Nunca usar `docker compose down`, `rm` ni `prune`.

### 5.1 Probar a Wilson sin Teams (desde el servidor)

```bash
KEY=$(grep '^SCM_API_KEY=' .env | cut -d= -f2)
curl -s -X POST http://localhost:8280/api/wilson -H "X-Api-Key: $KEY" -H "Content-Type: application/json" \
     -d '{"pregunta":"engaste ayer"}'
```

Debe devolver `{"respuesta":"…"}` con los números de engaste. Si da `401`, la api no tomó la clave: repetir el paso 5.

---

## 6. Probar la conexión del bot (sin abrir el socket todavía)

```bash
docker compose --profile teams build wilson-teams
docker compose --profile teams run --rm wilson-teams python -m scm.wilson_teams_socket --probar
```

Resultado esperado:

```
OK  credenciales del bot: token de Entra emitido (vence en 3599 s)
OK  Torre alcanzable (http://api:8080/api/health → 200)
OK  endpoint interno de Wilson responde (200)
OK  salida a https://login.botframework.com
OK  salida a https://smba.trafficmanager.net
Listo: ya puede conectarse el socket.
```

## 7. Conectar el socket

```bash
docker compose --profile teams up -d wilson-teams
docker compose logs -f --tail 50 wilson-teams      # esperar «socket ready»; salir con Ctrl+C (no apaga nada)
```

**Solo un servidor** puede tener `wilson-teams` encendido por bot. Si después se migra a producción, primero
`docker compose --profile teams stop wilson-teams` en desarrollo.

---

## 8. Probar desde Teams

1. Instalar la app: en Teams → **Aplicaciones → Administrar sus aplicaciones → Cargar una aplicación → Cargar una
   aplicación personalizada** → el zip del paso 1.7 (o buscar `Wilson Torre` si el administrador ya la publicó).
2. Abrir el chat con **Wilson** y escribir, una por una:

| Escribe | Debe responder |
|---|---|
| `menu` | la lista de cosas que se pueden preguntar |
| `engaste ayer` | real vs meta de ayer, corto |
| `engaste hoy` | lo que va del día y la meta de hoy |
| `acondicionado semana` | acumulado de la semana |
| `detalle engaste` | la respuesta completa con más filas |
| `productividad engaste` | unidades por persona |
| `personas acondicionado` | personas que registraron producción |
| `cumpliremos?` | proyección al 31/12 |

3. Confirmar en el servidor que quedó auditado (el usuario aparece con hash, no con su nombre):

```bash
tail -5 data/wilson/auditoria.jsonl
```

---

## 9. ¿Y `ANTHROPIC_API_KEY` / `SCM_MODELO_IA`? (opcional, cuesta)

- **Para qué sirve**: preguntas libres que no son de la lista (“¿por qué bajó engaste el martes y qué harías?”). Sin
  ella, Wilson responde esas con el menú o con reglas.
- **No viene incluida en el plan Team de claude.ai** (los puestos de Claude son para personas). La API se paga aparte,
  por uso, con tarjeta o crédito prepagado.
- **Cómo se obtiene**: https://platform.claude.com (es el «Obtener claves de API» del menú de Claude) → organización
  de Unilene → **Billing**: cargar crédito y poner un **límite de gasto mensual** → **API keys → Create key** → copiar
  (empieza con `sk-ant-…`, se ve una sola vez) → pegarla en el `.env` del servidor igual que en el paso 3.3.
- **`SCM_MODELO_IA`**: nombre del modelo. Si no se pone, el código usa `claude-opus-5-5` (el más caro de los tres).
  Precios por millón de tokens (entrada / salida):

  | Modelo (`SCM_MODELO_IA`) | Precio | Uso sugerido |
  |---|---|---|
  | `claude-haiku-5-5` | US$ 0,10 / 0,50 | el más barato |
  | `claude-sonnet-5-5` | US$ 2 / 10 | **recomendado** |
  | `claude-opus-5-5` | US$ 4 / 20 | el valor por defecto del código |

  Estimado grueso (a confirmar con el uso real en la consola): una pregunta libre con herramientas ≈ 10–20 mil tokens
  → con Sonnet ≈ US$ 0,03–0,05 cada una; 100 preguntas libres al día ≈ US$ 3–5 al día. Las preguntas de la lista
  (sección 8) **no usan Claude** y no cuestan.
- **Antes de activarla**: las preguntas y los datos del tablero salen hacia Anthropic. La regla del proyecto es **no
  enviar nombres de personas a APIs externas**: validar con Seguridad/TI y revisar que las herramientas no manden
  nombres antes de encenderla.
- Para activarla: agregar `ANTHROPIC_API_KEY=…` y `SCM_MODELO_IA=claude-sonnet-5-5` al `.env` y
  `docker compose up -d api`. Para apagarla: borrar esas dos líneas del `.env` y `docker compose up -d api`.

---

## 10. Si algo falla

| Mensaje / síntoma | Causa | Solución |
|---|---|---|
| `FALTA en el .env: CLIENT_ID, CLIENT_SECRET, TENANT_ID, SCM_API_KEY` | En el `.env` no están `SCM_TEAMS_APP_ID`, `SCM_TEAMS_APP_SECRET`, `SCM_TEAMS_TENANT_ID`, `SCM_API_KEY` (el contenedor las renombra), o el comando se corrió fuera de la carpeta | Paso 3 y correr desde `/opt/produccion/sistema-clase-mundial` |
| `ERROR credenciales: invalid_client` | Secreto mal copiado, con espacio o `\r`, o vencido | Paso 3.4 (`sed`) o crear otro secreto |
| `AADSTS700016` / `unauthorized_client` | El Bot ID no es de ese tenant | Revisar Bot ID y Tenant ID |
| `ERROR la Torre rechazó SCM_API_KEY` | La api no se recreó después de agregar la clave | `docker compose up -d --build api job` |
| `ERROR sin salida a login.microsoftonline.com` | Firewall de salida | TI: abrir 443 a `login.microsoftonline.com`, `*.botapi.skype.com`, `*.service.signalr.net` (WebSocket), `smba.trafficmanager.net` |
| `403 Socket mode is not enabled for this bot` | El bot no está en Socket mode | Paso 1.3 |
| Wilson no contesta en Teams | Tu Object ID no está en `SCM_WILSON_TEAMS` o eres de otro tenant | Agregarlo y `docker compose up -d api` |
| `/pcp` dice «No autenticado» al guardar | Falta la clave en el campo «Clave de API» | Sección 4 |
| `unknown shorthand flag: 'd'` | Se escribió `docker compuse` | `docker compose` |

## 11. Agregar más personas o abrir a todo Unilene

1. `nano .env` → agregar Object IDs a `SCM_WILSON_TEAMS` separados por coma.
2. `docker compose up -d api`.
3. Para todo Unilene: `SCM_WILSON_TEAMS=*` (quién ve la app lo decide la directiva de Teams del administrador).
