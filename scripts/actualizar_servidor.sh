#!/usr/bin/env bash
# Actualiza la Torre en el servidor con lo último de main y verifica que quedó bien.
#   bash /opt/produccion/sistema-clase-mundial/scripts/actualizar_servidor.sh
# Pide la passphrase de la clave SSH una sola vez (git pull). Si la API no queda sana, vuelve a la versión anterior.
set -euo pipefail
APP_DIR=${APP_DIR:-/opt/produccion/sistema-clase-mundial}
PUERTO=${SCM_PUERTO:-8280}
cd "$APP_DIR"
ok()  { printf '  \033[32m✔\033[0m %s\n' "$*"; }
die() { printf '\n\033[31m✖ %s\033[0m\n' "$*" >&2; exit 1; }

echo "== 1/4 Código"
[ -z "$(git status --porcelain --untracked-files=no)" ] || die "Hay cambios sin commit en el servidor (git status). No se toca nada."
[ "$(git rev-parse --abbrev-ref HEAD)" = "main" ] || git checkout --quiet main
antes=$(git rev-parse HEAD)
git pull --ff-only origin main
despues=$(git rev-parse HEAD)
if [ "$antes" = "$despues" ]; then ok "Sin commits nuevos (${despues:0:7}); se reconstruye igual"; else ok "${antes:0:7} → ${despues:0:7}"; git log --oneline "${antes}..${despues}" | sed 's/^/     /'; fi

echo "== 2/4 Imagen y contenedores"
docker tag scm:latest scm:rollback 2>/dev/null || true   # para volver atrás si algo sale mal
docker compose up -d --build
ok "docker compose up -d --build"

echo "== 3/4 Verificación"
for i in $(seq 1 30); do
  if curl -fs "http://localhost:${PUERTO}/api/health" >/dev/null; then ok "API responde en :${PUERTO}"; break; fi
  sleep 3
  if [ "$i" = 30 ]; then
    echo "  ✖ La API no respondió en 90 s: vuelvo a la versión anterior (${antes:0:7})"
    git checkout --quiet "$antes" && docker tag scm:rollback scm:latest && docker compose up -d
    die "Rollback hecho. Revise: docker compose logs --tail=100 api   (luego: git checkout main)"
  fi
done
for p in / /tablero /directorio /ciclo; do
  code=$(curl -s -o /dev/null -w '%{http_code}' "http://localhost:${PUERTO}${p}")
  [ "$code" = "200" ] && ok "página ${p} → 200" || echo "  ▲ página ${p} → ${code}"
done
docker compose ps --format 'table {{.Name}}\t{{.Status}}'

echo "== 4/4 Listo: ${despues:0:7} en http://$(hostname -I | awk '{print $1}'):${PUERTO}/"
echo "   El job recalcula al arrancar (unos minutos). Para seguirlo: docker compose logs -f job   (Ctrl+C para salir)"
