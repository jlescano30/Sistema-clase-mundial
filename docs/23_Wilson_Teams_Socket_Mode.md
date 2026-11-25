# Wilson en Teams por Socket Mode

Wilson responde en Teams con los mismos números de la Torre. En **Socket Mode** el contenedor `wilson-teams` abre una
conexión de **salida** hacia Teams (WebSocket, 443): no se publica nada a internet, ni DNS, ni certificado, ni puertos de entrada.

```
Usuario en Teams ─► Teams (Socket Mode) ◄── socket de salida ── contenedor wilson-teams
                                                                   │ POST http://api:8080/api/wilson/canal (red interna, SCM_API_KEY)
                                                                   ▼
                                                      contenedor api (Torre): lista blanca, límite, auditoría, números
```

- `wilson-teams` no recibe credenciales de SQL Server ni SharePoint: solo las del bot y la clave interna.
- Solo lectura (techo L1). Solo responde a personas del tenant de Unilene y de la lista blanca.
- Socket Mode está en **preview** (Teams SDK de Python 2.2.1) y solo funciona con bots **nuevos**. Para producción
  masiva Microsoft recomienda el endpoint HTTPS (`/api/wilson/teams`, ya programado): se cambia sin tocar la lógica.

## 1. Variables en el `.env` del servidor (nunca en git ni en el chat)

```
SCM_TEAMS_APP_ID=<Bot ID>
SCM_TEAMS_APP_SECRET=<Client Secret>
SCM_TEAMS_TENANT_ID=<Tenant ID de Unilene>
SCM_API_KEY=<clave interna larga y aleatoria>      # openssl rand -hex 32
SCM_WILSON_TEAMS=<objectId1>,<objectId2>           # usuarios de prueba; luego * = todo Unilene
SCM_TORRE_URL=http://172.168.20.34:8280            # enlace «Ver en la Torre»
# opcional, activa las preguntas libres con Claude:
# ANTHROPIC_API_KEY=...
# SCM_MODELO_IA=claude-sonnet-5-5
```

Object ID de una persona: Entra ID → Usuarios → la persona → **Id. de objeto**.

## 2. Probar la conexión (sin abrir el socket)

```bash
cd /opt/produccion/sistema-clase-mundial && git pull
docker compose up -d --build api                                   # la api toma SCM_API_KEY y el endpoint nuevo
docker compose --profile teams build wilson-teams
docker compose --profile teams run --rm wilson-teams python -m scm.wilson_teams_socket --probar
```

Debe decir `OK credenciales del bot`, `OK Torre alcanzable`, `OK endpoint interno de Wilson` y `Listo`.

| Mensaje | Causa |
|---|---|
| `ERROR credenciales: invalid_client` | Client Secret incorrecto o vencido |
| `ERROR credenciales: unauthorized_client` / `AADSTS700016` | Bot ID no existe en ese tenant |
| `ERROR la Torre rechazó SCM_API_KEY` | falta `SCM_API_KEY` o la api no se reconstruyó |
| `ERROR sin salida a login.microsoftonline.com` | firewall / proxy de salida |

## 3. Conectar

```bash
docker compose --profile teams up -d wilson-teams
docker compose logs -f --tail 50 wilson-teams      # esperar «socket ready» de amer, emea y apac
```

`403 Socket mode is not enabled for this bot` → en el Developer Portal de Teams (Tools › Bot management › el bot ›
Configure › Delivery method) elegir **Socket mode**, o con la CLI `teams app update <app-id> --messaging-mode socket`.

## 4. Red (solo salida, 443)

`login.microsoftonline.com` · `*.botapi.skype.com` · `*.service.signalr.net` (permitir WebSocket) · `smba.trafficmanager.net`.

## 5. Abrir a más personas

1. Infraestructura habilita la app de Teams para los usuarios de prueba.
2. Se agregan sus Object ID a `SCM_WILSON_TEAMS` y `docker compose up -d api`.
3. Para todo Unilene: `SCM_WILSON_TEAMS=*` (quién ve la app lo decide la directiva de Teams).
