# Incidente: Torre de Control caída del 26/11 (17:38) al 27/11 (≈08:30)

**Servidor:** `srvunia001` · 172.168.20.34 (máquina virtual, disco de Docker `/dev/vdb1`)
**Sistemas afectados:** Torre de Control y, en el mismo servidor, `marcacion-rrhh` (backend y frontend),
`chatbot-rrhh-alterno` (backend y dashboard) y `ds-to-sharepoint`.
**Datos perdidos:** ninguno. `data/` (incluido `pcp.db`, los registros de PCP), los Excel y el `.env` viven **fuera** de
Docker y no se tocaron.
**Estado:** Torre restablecida el 27/11 a las 08:39 («En vivo 27/11 08:39»).

---

## 1. Resumen en una frase

El 26/11 a las 17:38 el servidor apagó Docker y a las 17:44 lo volvió a encender. En ese apagado el **almacén interno de
Docker quedó corrupto**: Docker «olvidó» los contenedores y el contenido de las imágenes de **todos** los sistemas del
servidor. La causa más probable es el **corte de energía** de ayer (apagado de la máquina virtual sin que el disco
terminara de grabar). La otra posible causa, una actualización automática de Docker, ya quedó bloqueada.

## 2. Qué se vio

| Hora | Qué pasó | Evidencia |
|---|---|---|
| 26/11 17:38:18 | `systemd: Stopping docker.service` | `journalctl -u docker` |
| 26/11 17:44:45 | `systemd: Starting docker.service` (6 minutos después) | `journalctl -u docker` |
| 26/11 17:44 → | Torre fuera de línea: `ERR_CONNECTION_REFUSED` en :8280 | navegador |
| 27/11 07:55 | `docker compose ps -a` vacío: **0 contenedores** en todo el servidor | terminal |
| 27/11 07:55 | `docker images`: las imágenes de los otros sistemas aparecen con **0 B** y «56 years ago» (registro sin contenido) y `scm:latest` ya no existe | terminal |
| 27/11 07:55 | `docker compose up` intenta descargar `scm:latest` de internet (`pull access denied`), porque la imagen ya no está | `journalctl -u docker` |
| 27/11 07:56 | La construcción falla: `snapshots/196: file exists` | build |

## 3. Por qué pasó (explicado simple)

Docker guarda las imágenes en dos partes, dentro de `/var/lib/docker/containerd-data`:

1. **Las capas**, que son carpetas con los archivos.
2. **El índice** (`metadata.db`), que dice qué capa pertenece a qué imagen y a qué contenedor.

Si la máquina se apaga **de golpe** mientras Docker escribe (o el disco virtual no alcanza a grabar lo que tenía en
memoria), el índice y las capas quedan **desincronizados**:

- El índice perdió los contenedores, así que `docker ps -a` salió vacío.
- Las imágenes quedaron como «0 B / 56 years ago»: el nombre sigue, pero su contenido no.
- Las carpetas de capas viejas seguían en el disco y chocaban con las nuevas: `file exists`.
- La caché de construcción (`/var/lib/docker/buildkit`) también apuntaba a capas que ya no existían:
  `content digest … not found` y `parent snapshot … does not exist`.

`restart: unless-stopped` levanta los contenedores después de un reinicio **normal**, pero no puede hacer nada si Docker ya
no sabe que esos contenedores existieron.

## 4. ¿Fue el corte de luz?

**Es la causa más probable.**

- Ayer hubo corte de energía.
- Docker se detuvo y arrancó con **6 minutos** de diferencia. Una actualización de Docker reinicia el servicio en
  segundos; 6 minutos coincide con una máquina que se apaga y vuelve a encender.
- **Todos** los sistemas Docker del servidor se dañaron al mismo tiempo, no solo la Torre.

**La otra posibilidad**, que se descarta solo a medias, es la actualización automática de Docker de 29.9.2 a 29.9.3 que
muestra `/var/log/apt/history.log`. Ya se bloqueó con `apt-mark hold`.

Para confirmarlo, en el servidor:

```bash
last -x reboot shutdown | head -5                      # ¿hubo reinicio el 26/11 ~17:38?
journalctl --list-boots | tail -3                      # arranques recientes
journalctl -b -1 -n 20 --no-pager                      # cómo terminó el arranque anterior (si no hay «Reached target Shutdown» = apagado brusco)
journalctl -k -b --no-pager | grep -iE "ext4|recover|orphan|I/O error"   # el disco tuvo que repararse
grep -B1 -A3 "docker-ce" /var/log/apt/history.log | grep -E "Start-Date|docker-ce:" | tail -4   # fecha de la actualización de Docker
```

**Sobre el incidente anterior (25–26/11):** también desaparecieron los contenedores. Conviene revisar si ese día hubo
otro corte o reinicio con el mismo `last -x`.

## 5. Cómo se arregló (27/11)

Nada se borró: lo dañado se **movió** a carpetas de respaldo.

```bash
# 1. Bloquear actualizaciones automáticas de Docker
sudo apt-mark hold docker-ce docker-ce-cli containerd.io docker-compose-plugin docker-buildx-plugin docker-ce-rootless-extras

# 2. Apartar el almacén dañado (Docker crea uno nuevo y limpio)
sudo systemctl stop docker docker.socket
sudo systemctl stop containerd
sudo mv /var/lib/docker/containerd-data /var/lib/docker/containerd-data.respaldo_2026-11-27
sudo mkdir -p /var/lib/docker/containerd-data/io.containerd.snapshotter.v1.overlayfs/snapshots

# 3. Apartar la caché de construcción dañada
sudo mv /var/lib/docker/buildkit /var/lib/docker/buildkit.respaldo_2026-11-27
sudo systemctl start containerd
sudo systemctl start docker

# 4. Bajar imágenes base y reconstruir la Torre sin caché
docker pull python:3.12-slim
docker pull node:20-alpine
cd /opt/produccion/sistema-clase-mundial
docker compose build --no-cache --pull api
docker compose up -d --no-build api job
```

**Lección del arreglo:** después de mover carpetas de Docker hay que reiniciar **también `containerd`**, no solo
`docker`; si no, sigue usando las carpetas viejas.

---

## 6. Qué hacemos para que no vuelva a pasar

### Infraestructura (lo más importante)

| # | Acción | Por qué |
|---|---|---|
| 1 | **UPS con apagado ordenado** del host de virtualización y de la VM `srvunia001` | Un apagado ordenado deja que Docker grabe su índice y no se corrompe |
| 2 | Revisar el **modo de caché del disco virtual** (`/dev/vdb1`); preferir *writethrough* / *none* en lugar de *writeback* sin batería | Con *writeback*, lo que estaba en memoria se pierde en un corte |
| 3 | Mantener **bloqueadas** las actualizaciones de Docker (`apt-mark hold`, ya hecho) y actualizar solo en una ventana coordinada | Evita reinicios de Docker no planificados |
| 4 | Avisar a los dueños de `marcacion-rrhh`, `chatbot-rrhh-alterno` y `ds-to-sharepoint`: **siguen caídos** y deben reconstruir con `docker compose build --no-cache --pull` y `docker compose up -d` | Sus imágenes se dañaron igual |
| 5 | Pasar la Torre al **servidor de producción** (guía `docs/25_Migracion_a_Produccion.md`), con UPS y Docker en versión fija | `srvunia001` es de desarrollo |
| 6 | Decidir qué hacer con `containerd-data.respaldo_2026-11-27` y `buildkit.respaldo_2026-11-27` (ocupan espacio). Recomendación: guardarlos 2 semanas y luego liberarlos | Respaldo por si alguien necesita algo de ahí |

### Data & Analytics (en el servidor)

1. **Vigilante** (si la Torre se cae, la vuelve a levantar en menos de 5 minutos):

   ```bash
   (crontab -l 2>/dev/null; echo "*/5 * * * * /bin/sh /opt/produccion/sistema-clase-mundial/scripts/vigilante_torre.sh") | crontab -
   crontab -l
   ```

2. **Copia de la imagen buena** (para no depender de internet ni de reconstruir 15 minutos):

   ```bash
   sudo mkdir -p /opt/produccion/respaldos && sudo chown $USER /opt/produccion/respaldos
   docker save scm:latest | gzip > /opt/produccion/respaldos/scm_latest_$(date +%F).tar.gz
   ```

   Repetir cada vez que se despliegue una versión nueva. Para restaurar: `gunzip -c archivo.tar.gz | docker load`.

3. **Respaldo diario de los datos que no se pueden regenerar** (`pcp.db` y la auditoría de Wilson):

   ```bash
   (crontab -l; echo "30 22 * * * tar czf /opt/produccion/respaldos/torre_datos_\$(date +\%F).tar.gz -C /opt/produccion/sistema-clase-mundial data/pcp.db data/wilson") | crontab -
   ```

4. **Reconstruir la imagen de Wilson para Teams**, que también se perdió:

   ```bash
   docker compose --profile teams build --no-cache --pull wilson-teams
   ```

### Si vuelve a pasar: receta de 15 minutos

1. **Síntoma:** la Torre no abre y `docker compose ps -a` sale vacío.
2. Probar primero lo simple: `docker compose up -d api job`.
3. Si dice `No such image: scm:latest`: restaurar la copia con `gunzip -c /opt/produccion/respaldos/scm_latest_*.tar.gz | docker load`
   y luego `docker compose up -d --no-build api job`.
4. Si `docker load` o el build fallan con `file exists`, `not found` o `snapshot`, el almacén está corrupto: repetir
   la **sección 5** (mover `containerd-data` y `buildkit`, reiniciar **containerd y docker**, construir sin caché).
   ⚠ Esto afecta a todos los sistemas Docker del servidor: avisar a Infraestructura.

## 7. Pendientes

- [ ] Correr los comandos de la sección 4 para confirmar el corte de luz.
- [ ] Instalar el vigilante y los respaldos (sección 6, D&A).
- [ ] Reconstruir `wilson-teams`.
- [ ] Infraestructura: UPS / apagado ordenado, caché del disco y aviso a los otros sistemas.
- [ ] Migración a producción (`docs/25`).
