#!/bin/sh
# Vigilante de la Torre de Control: si los contenedores api o job no están corriendo, los vuelve a levantar.
# No borra ni reconstruye nada: solo «docker compose up -d api job» con la imagen que ya existe en el servidor.
#
# Instalar (una vez, en el servidor):   crontab -e   y agregar la línea
#   */5 * * * * /bin/sh /opt/produccion/sistema-clase-mundial/scripts/vigilante_torre.sh
# Pausar por mantenimiento:  touch /opt/produccion/sistema-clase-mundial/.mantenimiento
# Reanudar:                  rm /opt/produccion/sistema-clase-mundial/.mantenimiento
# Ver lo que hizo:           cat ~/vigilante_torre.log
set -u
APP=${SCM_APP_DIR:-/opt/produccion/sistema-clase-mundial}
LOG=${SCM_VIGILANTE_LOG:-$HOME/vigilante_torre.log}
cd "$APP" || exit 1
[ -f .mantenimiento ] && exit 0

corriendo=$(docker compose ps --status running --services 2>/dev/null)
echo "$corriendo" | grep -qx api && echo "$corriendo" | grep -qx job && exit 0

echo "$(date '+%F %T') Torre caída (corriendo: $(echo $corriendo)). Se levanta api y job." >> "$LOG"
docker compose up -d api job >> "$LOG" 2>&1
