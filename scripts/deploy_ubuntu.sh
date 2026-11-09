#!/usr/bin/env bash
# Despliega la Torre de Control (sistema-clase-mundial) en un servidor Ubuntu con Docker.
#
#   Primera vez (servidor limpio):  sudo bash deploy_ubuntu.sh --instalar-docker
#   Cada despliegue:                 bash /opt/produccion/sistema-clase-mundial/scripts/deploy_ubuntu.sh
#   Ver estado:                      bash .../deploy_ubuntu.sh --estado
#
# Qué hace (idempotente):
#   1. (opcional) instala Docker Engine + compose plugin y agrega tu usuario al grupo docker
#   2. clona o actualiza el repo en APP_DIR, rama BRANCH (git pull --ff-only)
#   3. crea .env desde .env.example si no existe (chmod 600) y crea las carpetas de datos
#   4. construye la imagen, levanta api + job, espera el healthcheck
#   5. corre una vez el job (Satélite -> ingesta -> Gold -> HTML) y prueba /api/health, /api/torre y /torre
#   6. si algo falla, vuelve al último commit que se desplegó bien (.git/last-good-deploy)
#
# Nunca escribe secretos en el repo ni en la salida. Las fuentes se leen en solo lectura.
set -euo pipefail

APP_DIR=${APP_DIR:-/opt/produccion/sistema-clase-mundial}
REPO_URL=${REPO_URL:-https://github.com/unilene-ia/sistema-clase-mundial.git}
BRANCH=${BRANCH:-main}                          # mientras el PR no esté en main: BRANCH=feat/produccion
# puerto y carpeta de datos: variable de entorno > .env del repo > valor por defecto
leer_env() { [ -f "$APP_DIR/.env" ] && grep -E "^$1=" "$APP_DIR/.env" | tail -1 | cut -d= -f2- | tr -d '"\r' || true; }
DATOS_DIR=${SCM_DATOS_HOST:-$(leer_env SCM_DATOS_HOST)}; DATOS_DIR=${DATOS_DIR:-/opt/produccion/scm-datos}
PUERTO=${SCM_PUERTO:-$(leer_env SCM_PUERTO)}; PUERTO=${PUERTO:-8280}   # 80, 8080 y 8180 ya los usan otros contenedores
UID_CONTENEDOR=1000                             # usuario "scm" de la imagen

ok()   { printf '\033[32m✔ %s\033[0m\n' "$*"; }
info() { printf '\033[36m→ %s\033[0m\n' "$*"; }
warn() { printf '\033[33m▲ %s\033[0m\n' "$*" >&2; }
die()  { printf '\033[31m✖ %s\033[0m\n' "$*" >&2; exit 1; }

instalar_docker() {
  [ "$(id -u)" -eq 0 ] || die "--instalar-docker necesita sudo"
  if command -v docker >/dev/null && docker compose version >/dev/null 2>&1; then ok "Docker ya instalado: $(docker --version)"; else
    info "Instalando Docker Engine y compose plugin (repositorio oficial de Docker)"
    apt-get update -y
    apt-get install -y ca-certificates curl git gnupg
    install -m 0755 -d /etc/apt/keyrings
    curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
    chmod a+r /etc/apt/keyrings/docker.asc
    . /etc/os-release
    echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu ${VERSION_CODENAME} stable" \
      > /etc/apt/sources.list.d/docker.list
    apt-get update -y
    apt-get install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
    systemctl enable --now docker
    ok "Docker instalado: $(docker --version)"
  fi
  usuario=${SUDO_USER:-}
  if [ -n "$usuario" ] && ! id -nG "$usuario" | grep -qw docker; then
    usermod -aG docker "$usuario"
    warn "Se agregó $usuario al grupo docker: cierre sesión y vuelva a entrar antes de desplegar"
  fi
  mkdir -p "$(dirname "$APP_DIR")" "$DATOS_DIR/hub"
  [ -n "$usuario" ] && chown "$usuario" "$(dirname "$APP_DIR")"
  chown -R "$UID_CONTENEDOR:$UID_CONTENEDOR" "$DATOS_DIR"
  ok "Carpetas: $(dirname "$APP_DIR") y $DATOS_DIR"
  exit 0
}

case "${1:-}" in
  --instalar-docker) instalar_docker ;;
  --estado)
    cd "$APP_DIR" && docker compose ps && docker compose logs --tail 30 job
    curl -fsS "http://localhost:$PUERTO/api/health" && echo; exit 0 ;;
  ""|--deploy) ;;
  *) die "Opción desconocida: $1 (use --instalar-docker, --estado o nada)" ;;
esac

# ---------------------------------------------------------------- 1. requisitos
[ "$(id -u)" -ne 0 ] || warn "Mejor ejecutar como usuario del grupo docker, no como root"
command -v git >/dev/null || die "Falta git (sudo apt-get install -y git)"
command -v curl >/dev/null || die "Falta curl (sudo apt-get install -y curl)"
docker compose version >/dev/null 2>&1 || die "Falta Docker o compose plugin: sudo bash $0 --instalar-docker"
docker info >/dev/null 2>&1 || die "Su usuario no puede usar Docker (grupo docker). Cierre sesión y entre de nuevo."

# ---------------------------------------------------------------- 2. código
if [ ! -d "$APP_DIR/.git" ]; then
  info "Clonando $REPO_URL ($BRANCH) en $APP_DIR"
  git clone --branch "$BRANCH" "$REPO_URL" "$APP_DIR"
fi
cd "$APP_DIR"
[ -z "$(git status --porcelain --untracked-files=no)" ] || die "Hay cambios sin commit en $APP_DIR: haga commit, stash o descártelos"
actual=$(git rev-parse --abbrev-ref HEAD)
if [ "$actual" != "$BRANCH" ]; then
  info "Cambiando de $actual a $BRANCH"
  git fetch origin "$BRANCH" && git checkout "$BRANCH"
fi
git pull --ff-only origin "$BRANCH"
nuevo=$(git rev-parse HEAD)
ok "Código en ${nuevo:0:7} ($(git log -1 --format=%s))"

# ---------------------------------------------------------------- 3. configuración y datos
if [ ! -f .env ]; then
  cp .env.example .env
  warn "Se creó .env desde .env.example: complete SCM_SATELITE_USER/PASSWORD, ANTHROPIC_API_KEY, SCM_API_KEY (opcional) y vuelva a correr"
fi
chmod 600 .env
grep -q '^SCM_DATOS_HOST=' .env || echo "SCM_DATOS_HOST=$DATOS_DIR" >> .env
grep -q '^TZ=' .env || echo "TZ=America/Lima" >> .env
grep -q '^SCM_PUERTO=' .env || echo "SCM_PUERTO=$PUERTO" >> .env
grep -Eq '^(SCM_SATELITE_USER|SCM_VIVO_USER)=.+' .env || warn "Satélite sin credenciales en .env: el engaste sale del Hub / Power BI"
grep -Eq '^ANTHROPIC_API_KEY=.+' .env || warn "ANTHROPIC_API_KEY vacío: el asistente responde por reglas (sin Claude)"

mkdir -p data/input data/gold
# Los datos NO van en git ni bloquean el despliegue: el tablero lee producción en vivo (SQL, solo lectura)
mkdir -p "$DATOS_DIR/hub" 2>/dev/null || sudo mkdir -p "$DATOS_DIR/hub" || warn "No se pudo crear $DATOS_DIR (se crea con --instalar-docker)"
if ss -ltn 2>/dev/null | awk '{print $4}' | grep -qE "[:.]${PUERTO}\$" && ! docker ps --filter "publish=$PUERTO" --format '{{.Names}}' | grep -qE 'sistema-clase-mundial|scm'; then
  die "El puerto $PUERTO ya lo usa otro servicio (docker ps / sudo ss -ltnp | grep :$PUERTO). Ponga otro libre en .env: SCM_PUERTO=8281"
fi
[ -f data/input/inputs_scm.xlsx ] || warn "Sin data/input/inputs_scm.xlsx: el tablero funciona igual con producción en vivo; el recálculo del Gold (meta, simulación, Torre detalle) lo espera. Cópielo una vez desde la PC:
  scp \"C:\\Unilene\\Proyectos IA\\sistema-clase-mundial\\data\\input\\inputs_scm.xlsx\" $USER@$(hostname -I | awk '{print $1}'):$APP_DIR/data/input/"
n_hub=$(find "$DATOS_DIR/hub" -maxdepth 1 -name '*.csv' 2>/dev/null | wc -l)
[ "$n_hub" -gt 0 ] || warn "$DATOS_DIR/hub no tiene CSV del Hub de Datos (ver 'Cómo llegan los datos' en docs/10_Despliegue_Ubuntu.md)"
[ -f "$DATOS_DIR/UNIFICADO PCP.xlsm" ] || warn "Falta $DATOS_DIR/UNIFICADO PCP.xlsm"
ok "Datos: $n_hub CSV del Hub en $DATOS_DIR/hub"

# ---------------------------------------------------------------- 4-5. construir, levantar y probar
DC=(docker compose)
LAST_GOOD="$(git rev-parse --git-dir)/last-good-deploy"

permisos() {  # el contenedor corre como uid 1000: data/ y la carpeta de datos deben ser suyas
  "${DC[@]}" run --rm --no-deps --user root --entrypoint chown api -R "$UID_CONTENEDOR:$UID_CONTENEDOR" /app/data >/dev/null
  "${DC[@]}" run --rm --no-deps --user root --entrypoint chown job -R "$UID_CONTENEDOR:$UID_CONTENEDOR" /datos >/dev/null
}

smoke() {
  local base="http://localhost:$PUERTO"
  curl -fsS "$base/api/health" >/dev/null || { warn "/api/health no responde"; return 1; }
  curl -fsS "$base/torre" | grep -q "Torre de Control" || { warn "/torre no devuelve la página"; return 1; }
  curl -fsS -m 90 "$base/api/tablero" | grep -q '"meta"' || { warn "/api/tablero no devuelve datos"; return 1; }
  if [ -f data/gold/gold_scm.xlsx ]; then
    curl -fsS "$base/api/torre" | grep -q '"estado"' || { warn "/api/torre no devuelve datos"; return 1; }
  fi
  ok "Pruebas OK: /api/health, /torre, /api/tablero"
}

desplegar() {
  "${DC[@]}" config -q &&
    "${DC[@]}" build &&
    permisos &&
    { info "Corrida del job antes de levantar (Satélite -> ingesta -> Gold -> HTML, ~1-2 min)";
      "${DC[@]}" run --rm --no-deps --entrypoint /bin/sh job /app/scripts/job_torre.sh --una-vez || warn "El job falló: la app sube con el Gold anterior"; } &&
    "${DC[@]}" up -d --remove-orphans --wait --wait-timeout 180 &&
    smoke
}

if desplegar; then
  echo "$nuevo" > "$LAST_GOOD"
  "${DC[@]}" ps
  ok "Despliegue ${nuevo:0:7} terminado"
  echo "   Tablero:    http://$(hostname -I | awk '{print $1}'):$PUERTO/tablero"
  echo "   Torre:      http://$(hostname -I | awk '{print $1}'):$PUERTO/torre"
  echo "   HTML:       $DATOS_DIR/Torre_Control_Diaria.html (se regenera cada hora 06-22 h)"
  echo "   Logs job:   docker compose -f $APP_DIR/docker-compose.yml logs -f job"
  exit 0
fi

warn "El despliegue de ${nuevo:0:7} FALLÓ"
previo=$(cat "$LAST_GOOD" 2>/dev/null || true)
if [ -z "$previo" ] || [ "$previo" = "$nuevo" ]; then
  warn "No hay un despliegue anterior distinto al cual volver. Revise: docker compose logs api job"
  exit 1
fi
warn "Volviendo a ${previo:0:7} (último despliegue bueno)"
git checkout --quiet "$previo"
if desplegar; then
  warn "Rollback OK: corre ${previo:0:7}. El checkout quedó en detached HEAD; corrija y luego: git checkout $BRANCH"
else
  warn "El rollback también falló. Revise: docker compose logs api job"
fi
exit 1
