#!/bin/sh
# Recalcula la Torre dentro del contenedor "job" (docker compose). POSIX sh.
#   Grafana (solo lectura, si hay GRAFANA_TOKEN/GRAFANA_USER) -> ingesta -> Gold -> HTML autocontenido
# Carpeta de datos montada en /datos (SCM_DATOS_HOST en el host):
#   /datos/hub/*.csv                         CSV del Hub de Datos (AsistenciaOperaciones, Engaste, ...)
#   /datos/UNIFICADO PCP.xlsm                plan PCP
#   /datos/cuadro_margenes_mexico ok.xlsx    mix de la licitación (opcional)
#   /datos/Control_Diario_Produccion.xlsx    control diario de planta (opcional)
#   /datos/Reales_Validados.csv              reales de Grafana / manuales (opcional)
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
  reales="$DATOS/Reales_Validados.csv"
  if [ -n "${GRAFANA_TOKEN:-}${GRAFANA_USER:-}" ]; then
    python -m scm.grafana --reales "$reales" || echo "Aviso: Grafana no respondió; se usa Reales_Validados.csv tal como está"
  fi
  if [ -n "${SCM_CLIENT_ID:-}" ] && [ -n "${SCM_CLIENT_SECRET:-}" ]; then
    # modo app (sin persona): PCP + cuadro -> $DATOS ; carpeta Datos e IA del Hub -> $DATOS/sharepoint_hub
    python -m scm.sharepoint --todo --destino "$DATOS" --hub-destino "$DATOS/sharepoint_hub"       || echo "Aviso: SharePoint no respondió (o parcial); se usan los archivos de la última descarga"
  fi
  set -- -m scm.ingest
  if [ -d "$DATOS/sharepoint_hub/Produccion" ]; then set -- "$@" --hub "$DATOS/sharepoint_hub/Produccion"
  elif [ -d "$DATOS/hub" ]; then set -- "$@" --hub "$DATOS/hub"; fi
  [ -f "$DATOS/LC_Engaste.pbix" ] && set -- "$@" --pbix-engaste "$DATOS/LC_Engaste.pbix"
  [ -f "$DATOS/LC_Acondicionado.pbix" ] && set -- "$@" --pbix-acond "$DATOS/LC_Acondicionado.pbix"
  [ -f "$DATOS/UNIFICADO PCP.xlsm" ] && set -- "$@" --pcp "$DATOS/UNIFICADO PCP.xlsm"
  [ -f "$DATOS/Control_Diario_Produccion.xlsx" ] && set -- "$@" --control "$DATOS/Control_Diario_Produccion.xlsx"
  [ -f "$reales" ] && set -- "$@" --reales "$reales"
  [ -f "$DATOS/cuadro_margenes_mexico ok.xlsx" ] && set -- "$@" --cuadro "$DATOS/cuadro_margenes_mexico ok.xlsx"
  python "$@" && python -m scm.run && python -m scm.reporte_torre --copia "$DATOS/Torre_Control_Diaria.html"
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
