#!/bin/sh
# Recalcula la Torre dentro del contenedor "job" (docker compose). POSIX sh.
#   Satélite directo (SP oficial de engaste, solo lectura) + SharePoint + Hub + PCP -> Gold -> HTML (python -m scm.actualizar)
# Carpeta de datos montada en /datos (SCM_DATOS_HOST en el host):
#   /datos/hub/*.csv                         CSV del Hub de Datos (AsistenciaOperaciones, Engaste, ...)
#   /datos/UNIFICADO PCP.xlsm                plan PCP
#   /datos/cuadro_margenes_mexico ok.xlsx    mix de la licitación (opcional)
#   /datos/Control_Diario_Produccion.xlsx    control diario de planta (opcional)
#   /datos/Reales_Validados.csv              correcciones manuales (opcional)
# Uso: job_torre.sh            -> bucle: cada hora entre SCM_HORA_INI y SCM_HORA_FIN
#      job_torre.sh --una-vez  -> una sola corrida (la usa deploy_ubuntu.sh)
# Frecuencia: SCM_JOB_MINUTOS (por defecto 30). La pestaña "En vivo" consulta SQL directo (caché 5 min).
set -u
DATOS=${SCM_DATOS:-/datos}
HORA_INI=${SCM_HORA_INI:-6}
HORA_FIN=${SCM_HORA_FIN:-22}
cd "${SCM_APP:-/app}/src" || exit 1

corrida() {
  echo "=== $(date '+%F %T') recalculando la Torre ==="
  # SharePoint (modo app) -> $DATOS ; Hub -> $DATOS/sharepoint_hub ; Satélite si hay SCM_SATELITE_* / SCM_VIVO_*
  if [ -n "${SCM_CLIENT_ID:-}" ] && [ -n "${SCM_CLIENT_SECRET:-}" ]; then
    python -m scm.sharepoint --todo --destino "$DATOS" --hub-destino "$DATOS/sharepoint_hub"       || echo "Aviso: SharePoint no respondió (o parcial); se usan los archivos de la última descarga"
    python -m scm.proceso_productivo --sincronizar --carpeta "$DATOS/proceso_productivo" >/dev/null || echo "Aviso: Excel de Proceso productivo no se pudieron bajar"
  fi
  SCM_DATOS="$DATOS" python -m scm.actualizar --sin-sharepoint
}

if [ "${1:-}" = "--una-vez" ]; then
  corrida
  exit $?
fi

while true; do
  h=$(date +%H | sed 's/^0//')
  if [ "${h:-0}" -ge "$HORA_INI" ] && [ "${h:-0}" -le "$HORA_FIN" ]; then
    corrida || echo "=== $(date '+%F %T') la corrida falló; se reintenta en 1 h ==="
  fi
  sleep $(( ${SCM_JOB_MINUTOS:-30} * 60 ))
done
