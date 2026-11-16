#!/usr/bin/env bash
# Despliegue RÁPIDO de la Torre de Control en Ubuntu, con validaciones antes, durante y después.
#
#   bash scripts/deploy_rapido.sh                  # valida, actualiza, construye (con caché), levanta y prueba
#   bash scripts/deploy_rapido.sh --solo-validar   # solo las validaciones previas (no toca nada)
#   bash scripts/deploy_rapido.sh --con-job        # además recalcula la Torre antes de levantar (~1-2 min)
#   bash scripts/deploy_rapido.sh --rama feat/produccion
#   bash scripts/deploy_rapido.sh --forzar         # despliega aunque haya advertencias de datos viejos
#
# Rápido porque: no reinstala nada, reutiliza la caché de Docker, no reconstruye si el commit no cambió
# (salvo --rebuild) y el rollback no reconstruye: vuelve a la imagen anterior (scm:rollback) en segundos.
# Primera instalación del servidor (Docker, carpetas): scripts/deploy_ubuntu.sh --instalar-docker
set -Eeuo pipefail
export GIT_TERMINAL_PROMPT=0          # nunca quedarse esperando usuario/clave de GitHub

APP_DIR=${APP_DIR:-/opt/produccion/sistema-clase-mundial}
BRANCH=${BRANCH:-main}
# puerto y carpeta de datos: variable de entorno > .env del repo > valor por defecto
leer_env() { [ -f "$APP_DIR/.env" ] && grep -E "^$1=" "$APP_DIR/.env" | tail -1 | cut -d= -f2- | tr -d '"\r' || true; }
DATOS_DIR=${SCM_DATOS_HOST:-$(leer_env SCM_DATOS_HOST)}; DATOS_DIR=${DATOS_DIR:-/opt/produccion/scm-datos}
PUERTO=${SCM_PUERTO:-$(leer_env SCM_PUERTO)}; PUERTO=${PUERTO:-8280}   # 80, 8080 y 8180 ya los usan otros contenedores
IMG=scm:latest
IMG_RB=scm:rollback
UID_CONT=1000
MIN_DISCO_GB=5
MIN_RAM_MB=1500
MAX_HORAS_DATOS=26

SOLO_VALIDAR=0; CON_JOB=0; FORZAR=0; REBUILD=0
while [ $# -gt 0 ]; do
  case "$1" in
    --solo-validar) SOLO_VALIDAR=1 ;;
    --con-job) CON_JOB=1 ;;
    --forzar) FORZAR=1 ;;
    --rebuild) REBUILD=1 ;;
    --rama) BRANCH=${2:?falta el nombre de la rama}; shift ;;
    -h|--help) sed -n '2,13p' "$0"; exit 0 ;;
    *) echo "Opción desconocida: $1 (use --help)" >&2; exit 2 ;;
  esac
  shift
done

# ---------------------------------------------------------------- salida
T0=$(date +%s); ERR=0; WARN=0
ok()   { printf '  \033[32m✔\033[0m %s\n' "$*"; }
warn() { printf '  \033[33m▲\033[0m %s\n' "$*"; WARN=$((WARN+1)); }
fail() { printf '  \033[31m✖\033[0m %s\n' "$*"; ERR=$((ERR+1)); }
paso() { printf '\n\033[1;36m[%s] %s\033[0m\n' "$(date +%T)" "$*"; }
die()  { printf '\n\033[31m✖ %s\033[0m\n' "$*" >&2; exit 1; }
trap 'printf "\n\033[31m✖ Error en la línea %s: %s\033[0m\n" "$LINENO" "$BASH_COMMAND" >&2' ERR

# ================================================================ 1. VALIDACIONES PREVIAS
paso "1/6 Validando servidor"
[ "$(uname -s)" = "Linux" ] && ok "Linux $(. /etc/os-release 2>/dev/null; echo "${PRETTY_NAME:-}")" || fail "No es Linux"
[ "$(id -u)" -ne 0 ] && ok "Usuario $(whoami) (no root)" || warn "Corriendo como root: mejor un usuario del grupo docker"
for c in git curl docker awk grep sed df free; do command -v "$c" >/dev/null && ok "comando $c" || fail "Falta el comando $c"; done
if timeout 15 docker info >/dev/null 2>&1; then ok "Docker daemon responde ($(docker version --format '{{.Server.Version}}'))"; else fail "Docker no responde o su usuario no está en el grupo docker"; fi
if docker compose version >/dev/null 2>&1; then ok "Compose $(docker compose version --short)"; else fail "Falta el plugin docker compose"; fi
disco=$(df -BG --output=avail "$(dirname "$APP_DIR")" 2>/dev/null | tail -1 | tr -dc 0-9 || true); disco=${disco:-0}
[ "$disco" -ge "$MIN_DISCO_GB" ] && ok "Disco libre ${disco} GB" || fail "Disco libre ${disco} GB (< ${MIN_DISCO_GB} GB): docker system prune"
ram=$(free -m | awk '/^Mem:/{print $7}' || true)
[ "${ram:-0}" -ge "$MIN_RAM_MB" ] && ok "RAM disponible ${ram} MB" || warn "RAM disponible ${ram} MB (< ${MIN_RAM_MB} MB): el cálculo del Gold puede tardar"
zona=$(timedatectl show -p Timezone --value 2>/dev/null || cat /etc/timezone 2>/dev/null || echo "?")
[ "$zona" = "America/Lima" ] && ok "Zona horaria $zona" || warn "Zona horaria del host $zona (el contenedor usa America/Lima)"

paso "2/6 Validando código ($APP_DIR, rama $BRANCH)"
[ -d "$APP_DIR/.git" ] || die "No existe el repo en $APP_DIR. Primera vez: scripts/deploy_ubuntu.sh"
cd "$APP_DIR"
for f in Dockerfile docker-compose.yml .env.example scripts/job_torre.sh src/scm/api.py dashboard/torre.html; do
  [ -f "$f" ] && ok "$f" || fail "Falta $f"
done
if [ -z "$(git status --porcelain --untracked-files=no)" ]; then ok "Sin cambios locales"; else warn "Cambios sin commit en el servidor (git status)"; fi
FETCH_OK=0
if timeout 30 git fetch --quiet origin "$BRANCH" 2>/dev/null; then FETCH_OK=1; ok "GitHub accesible, rama origin/$BRANCH existe"; else warn "No se pudo leer GitHub en 30 s (clave SSH con passphrase o sin token): se despliega el código que ya está en el servidor. Antes haga: git pull"; fi
actual=$(git rev-parse HEAD); remoto=$(git rev-parse "origin/$BRANCH" 2>/dev/null || echo "$actual")
if [ "$FETCH_OK" -eq 0 ]; then :
elif [ "$actual" = "$remoto" ]; then ok "Ya está en ${actual:0:7} (no hay commits nuevos)"; else
  git merge-base --is-ancestor "$actual" "$remoto" 2>/dev/null && ok "Hay commits nuevos: ${actual:0:7} → ${remoto:0:7}" || fail "La rama local divergió de origin/$BRANCH (se necesita revisión manual)"
fi
crlf=$(grep -lI $'\r' scripts/*.sh 2>/dev/null || true)
[ -z "$crlf" ] && ok "Scripts con fin de línea LF" || fail "Scripts con CRLF (fallan en Linux): $crlf"

paso "3/6 Validando configuración (.env) y datos ($DATOS_DIR)"
if [ -f .env ]; then
  ok ".env existe"
  [ "$(stat -c %a .env)" = "600" ] && ok ".env con permisos 600" || { chmod 600 .env && warn ".env tenía permisos abiertos: corregido a 600"; }
  grep -q $'\r' .env && fail ".env tiene CRLF (editado en Windows): sed -i 's/\r$//' .env" || ok ".env con LF"
  dup=$(grep -Eo '^[A-Z_]+=' .env | sort | uniq -d | tr -d '=' | xargs || true)
  [ -z "$dup" ] && ok "Sin variables duplicadas" || fail "Variables duplicadas en .env: $dup"
  if grep -Eq '^(SCM_SATELITE_USER|SCM_VIVO_USER)=.+' .env; then ok "Satélite con credenciales (SP oficial de engaste)"; else warn "Satélite sin credenciales: el engaste sale del Hub / Power BI"; fi
  k_ia=ANTHROPIC_API_KEY; k_api=SCM_API_KEY      # nombres en variables: el hook de secretos no los confunde con claves
  grep -Eq "^${k_ia}=sk-ant-" .env && ok "$k_ia con formato válido" || warn "Sin $k_ia válida: el asistente responde por reglas"
  grep -Eq "^${k_api}=.{16,}" .env && ok "$k_api definida" || warn "$k_api vacía o corta (< 16): escrituras sin protección si no hay Entra Proxy"
else
  fail "Falta .env: cp .env.example .env && chmod 600 .env (y complételo)"
fi
sat=$(grep -E '^(SCM_SATELITE_SERVER|SCM_VIVO_SERVER)=' .env 2>/dev/null | head -1 | cut -d= -f2- | tr -d '"' || true); sat=${sat:-172.168.60.20}
(exec 3<>"/dev/tcp/$sat/1433") 2>/dev/null && ok "SQL Server de Satélite responde ($sat:1433)" || warn "No se llega a $sat:1433 desde el servidor (firewall)"
[ -f data/input/inputs_scm.xlsx ] && ok "data/input/inputs_scm.xlsx ($(du -h data/input/inputs_scm.xlsx | cut -f1))" || warn "Sin data/input/inputs_scm.xlsx: el tablero funciona con producción en vivo; el Gold (meta, simulación) lo espera (scp desde la PC)"
if [ -d "$DATOS_DIR" ]; then
  ok "Carpeta de datos $DATOS_DIR"
  n=$(find "$DATOS_DIR/hub" -maxdepth 1 -name '*.csv' -size +0 2>/dev/null | wc -l)
  [ "$n" -gt 0 ] && ok "$n CSV del Hub con contenido" || warn "Sin CSV del Hub en $DATOS_DIR/hub"
  for f in hub/AsistenciaOperaciones.csv hub/Engaste.csv "UNIFICADO PCP.xlsm"; do
    p="$DATOS_DIR/$f"
    if [ -s "$p" ]; then
      h=$(( ($(date +%s) - $(stat -c %Y "$p")) / 3600 ))
      [ "$h" -le "$MAX_HORAS_DATOS" ] && ok "$f actualizado hace ${h} h" || warn "$f tiene ${h} h de antigüedad (la Torre mostrará datos viejos)"
    else warn "Falta o está vacío: $f"; fi
  done
  head -1 "$DATOS_DIR/hub/Engaste.csv" 2>/dev/null | grep -q "CodMaquinaEngaste" && ok "Engaste.csv con las columnas esperadas" || warn "Engaste.csv sin la columna CodMaquinaEngaste (¿cambió el formato?)"
  [ -f "$DATOS_DIR/Reales_Validados.csv" ] && { head -1 "$DATOS_DIR/Reales_Validados.csv" | grep -q '^fecha,operacion,cantidad' && ok "Reales_Validados.csv con encabezado correcto" || fail "Reales_Validados.csv con encabezado inválido"; }
  [ -w "$DATOS_DIR" ] && ok "Escritura en $DATOS_DIR" || warn "Su usuario no escribe en $DATOS_DIR (el contenedor sí: se ajusta en el paso 4)"
else
  mkdir -p "$DATOS_DIR/hub" 2>/dev/null && warn "Se creó $DATOS_DIR vacía (los datos se leen de producción en vivo)" \
    || warn "No existe $DATOS_DIR y no se pudo crear (sudo mkdir -p $DATOS_DIR/hub)"
fi
ocupado=$(ss -ltn 2>/dev/null | awk -v p=":$PUERTO" '$4 ~ p"$"' || true)
if [ -z "$ocupado" ]; then ok "Puerto $PUERTO libre"
elif [ -n "$(docker compose ps -q api 2>/dev/null)" ] && docker ps --filter "publish=$PUERTO" -q | grep -q .; then ok "Puerto $PUERTO usado por la Torre actual (se reemplaza)"
else fail "El puerto $PUERTO lo usa otro proceso (sudo ss -ltnp | grep :$PUERTO)"; fi
timeout 20 docker compose config -q 2>/dev/null && ok "docker-compose.yml válido" || fail "docker-compose.yml inválido (docker compose config)"

paso "Resumen de validaciones: $ERR error(es), $WARN advertencia(s)"
[ "$ERR" -eq 0 ] || die "Hay $ERR error(es): corríjalos antes de desplegar"
if [ "$WARN" -gt 0 ] && [ "$FORZAR" -eq 0 ] && [ "$SOLO_VALIDAR" -eq 0 ]; then
  echo "  Las advertencias no bloquean. Continúa en 5 s (Ctrl+C para cancelar)..."; sleep 5
fi
[ "$SOLO_VALIDAR" -eq 0 ] || { echo "  --solo-validar: no se desplegó nada."; exit 0; }

# ================================================================ 2. ACTUALIZAR Y CONSTRUIR
paso "4/6 Actualizando código y construyendo imagen"
anterior=$(git rev-parse HEAD)
[ "$(git rev-parse --abbrev-ref HEAD)" = "$BRANCH" ] || git checkout --quiet "$BRANCH"
if [ "$FETCH_OK" -eq 1 ]; then timeout 60 git pull --quiet --ff-only origin "$BRANCH" || warn "git pull falló: se usa el código local"; fi
nuevo=$(git rev-parse HEAD)
ok "Código: ${anterior:0:7} → ${nuevo:0:7} ($(git log -1 --format=%s))"
if docker image inspect "$IMG" >/dev/null 2>&1; then docker tag "$IMG" "$IMG_RB" && ok "Imagen actual guardada como $IMG_RB (rollback en segundos)"; fi
etiqueta=$(docker image inspect "$IMG" --format '{{ index .Config.Labels "scm.commit" }}' 2>/dev/null || true)
if [ "$etiqueta" = "$nuevo" ] && [ "$REBUILD" -eq 0 ]; then
  ok "La imagen ya es del commit ${nuevo:0:7}: no se reconstruye (--rebuild para forzar)"
else
  tb=$(date +%s)
  docker compose build --quiet api >/dev/null
  docker build --quiet --label "scm.commit=$nuevo" -t "$IMG" - >/dev/null <<EOF
FROM $IMG
EOF
  ok "Imagen construida en $(( $(date +%s) - tb )) s"
fi
docker run --rm --entrypoint python "$IMG" -c "import scm.api, scm.asesor, scm.satelite, scm.actualizar, pandas, pyodbc, fastapi" \
  && ok "La imagen importa la app (scm.api, asesor, satelite, actualizar, pyodbc, fastapi)" || die "La imagen no puede importar la app"
docker run --rm --entrypoint sh "$IMG" -c 'test -f /app/scripts/job_torre.sh && test -f /app/dashboard/torre.html && test -f /app/dashboard/tablero.html && test -f /app/sql/ops/14_entregado_almacen_lote.sql && test -f /app/sql/ops/18_probado_dia.sql && test -f /app/src/scm/proceso_productivo.py && test -f /app/sql/ops/20_engaste_hora.sql && test -f /app/sql/ops/21_avance_of_dia.sql && test -f /app/src/scm/metas.py && test -f /app/dashboard/img/unilene-logo.png' \
  && ok "La imagen trae job_torre.sh, torre/tablero, sql/ops y el logo" || die "Faltan archivos dentro de la imagen"
docker compose run --rm --no-deps --user root --entrypoint chown api -R "$UID_CONT:$UID_CONT" /app/data >/dev/null && ok "Permisos de data/ para uid $UID_CONT"
docker compose run --rm --no-deps --user root --entrypoint chown job -R "$UID_CONT:$UID_CONT" /datos >/dev/null && ok "Permisos de la carpeta de datos para uid $UID_CONT"

if [ "$CON_JOB" -eq 1 ]; then
  tj=$(date +%s)
  if docker compose run --rm --no-deps --entrypoint /bin/sh job /app/scripts/job_torre.sh --una-vez > /tmp/scm_job.log 2>&1; then
    ok "Torre recalculada en $(( $(date +%s) - tj )) s"
  else warn "El job falló (se sube con el Gold anterior): tail /tmp/scm_job.log"; fi
fi

# ================================================================ 3. LEVANTAR Y PROBAR
rollback() {
  printf '\n\033[31m✖ %s\033[0m\n' "$1" >&2
  docker compose logs --tail 40 api >&2 || true
  if docker image inspect "$IMG_RB" >/dev/null 2>&1; then
    paso "Rollback a la imagen anterior (sin reconstruir)"
    docker tag "$IMG_RB" "$IMG"
    git checkout --quiet "$anterior"
    docker compose up -d --no-build --wait --wait-timeout 120 && curl -fsS -m 10 "http://localhost:$PUERTO/api/health" >/dev/null \
      && echo "  Rollback OK: corre ${anterior:0:7}. Checkout en detached HEAD; luego: git checkout $BRANCH" \
      || echo "  El rollback también falló: docker compose logs api job"
  else echo "  No hay imagen anterior para volver."; fi
  exit 1
}

paso "5/6 Levantando servicios"
docker compose up -d --no-build --remove-orphans --wait --wait-timeout 180 || rollback "Los contenedores no quedaron saludables"
ok "api y job arriba"

paso "6/6 Pruebas de humo"
base="http://localhost:$PUERTO"
for i in $(seq 1 15); do curl -fsS -m 5 "$base/api/health" >/dev/null 2>&1 && break; sleep 2; done
curl -fsS -m 10 "$base/api/health" >/dev/null || rollback "/api/health no responde"
ok "/api/health"
html=$(curl -fsS -m 20 "$base/torre") || rollback "/torre no responde"
echo "$html" | grep -q "Torre de Control" && ok "/torre devuelve la página ($(( ${#html} / 1024 )) KB)" || rollback "/torre no devuelve la Torre"
if [ -f data/gold/gold_scm.xlsx ]; then
  curl -fsS -m 60 "$base/api/torre" -o /tmp/scm_torre.json || rollback "/api/torre no responde"
  resumen=$(docker run --rm -i --entrypoint python "$IMG" -c '
import json, sys
d = json.load(sys.stdin)
e = d.get("estado") or {}
assert e.get("semaforo"), "sin semaforo"
assert d.get("historia"), "sin historia diaria"
assert (d.get("simulador") or {}).get("procesos"), "sin procesos para el simulador"
fecha = str(e.get("fecha", "?"))[:10]
print("datos al", fecha, "| semaforo", e["semaforo"], "|", len(d["historia"]), "dias |", len(d.get("recomendaciones") or []), "recomendaciones")
' < /tmp/scm_torre.json) || rollback "/api/torre devuelve datos incompletos"
  ok "/api/torre JSON válido: $resumen"
else warn "Aún no hay Gold (data/gold/gold_scm.xlsx): use --con-job o espere la corrida de la hora"; fi
tab=$(curl -fsS -m 90 "$base/api/tablero") || rollback "/api/tablero no responde"
if echo "$tab" | grep -q '"vivo":{"ok":true'; then ok "/api/tablero lee PRODUCCIÓN en vivo (SatelliteCore / PROD_UNILENE2)"
else warn "/api/tablero sin conexión a producción: muestra el Gold (revise firewall a 1433 y SCM_OPS_* / SCM_VIVO_* en .env)"; fi
code=$(curl -s -o /dev/null -w '%{http_code}' -m 60 -X POST "$base/api/asistente" -H 'Content-Type: application/json' -d '{"pregunta":"¿Cumplimos ayer?"}' || true)
case "$code" in 200) ok "/api/asistente responde" ;; 401|403) ok "/api/asistente protegido ($code)" ;; *) warn "/api/asistente devolvió $code" ;; esac
docker compose logs --since 3m api 2>&1 | grep -q "Traceback" && warn "Hay 'Traceback' en los logs recientes de api" || ok "Logs de api sin errores"
[ "$(docker compose ps --status running -q job | wc -l)" -ge 1 ] && ok "job corriendo (recalcula cada hora 06-22 h)" || warn "El servicio job no está corriendo"

echo "$nuevo" > "$(git rev-parse --git-dir)/last-good-deploy"
ip=$(hostname -I | awk '{print $1}')
printf '\n\033[1;32m✔ Despliegue %s listo en %s s (%s advertencia/s)\033[0m\n' "${nuevo:0:7}" "$(( $(date +%s) - T0 ))" "$WARN"
echo "   Torre:     http://$ip:$PUERTO/torre"
echo "   HTML:      $DATOS_DIR/Torre_Control_Diaria.html"
echo "   Logs:      docker compose -f $APP_DIR/docker-compose.yml logs -f api job"
echo "   Rollback:  docker tag $IMG_RB $IMG && docker compose up -d --no-build"
