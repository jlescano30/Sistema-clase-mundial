#!/usr/bin/env bash
# Despliegue SIMPLE (sin validaciones). Para cuando ya probó en local y solo quiere subir.
#   cd /opt/produccion/sistema-clase-mundial && git pull && bash scripts/desplegar.sh
# Requisitos una sola vez: .env (cp .env.example .env) y data/input/inputs_scm.xlsx
set -e
cd "$(dirname "$0")/.."
[ -f .env ] || { cp .env.example .env; chmod 600 .env; echo "Se creó .env (complete SCM_SATELITE_USER / SCM_SATELITE_PASSWORD)"; }
PUERTO=$(grep -E '^SCM_PUERTO=' .env | tail -1 | cut -d= -f2 | tr -d '"\r'); PUERTO=${PUERTO:-8080}
DATOS=$(grep -E '^SCM_DATOS_HOST=' .env | tail -1 | cut -d= -f2 | tr -d '"\r'); DATOS=${DATOS:-/opt/produccion/scm-datos}
mkdir -p data/input data/gold
[ -d "$DATOS" ] || sudo mkdir -p "$DATOS/hub"

echo "1/3 Construyendo imagen..."
docker compose build
docker compose run --rm --no-deps --user root --entrypoint chown api -R 1000:1000 /app/data
docker compose run --rm --no-deps --user root --entrypoint chown job -R 1000:1000 /datos

echo "2/3 Levantando api + job..."
docker compose up -d --remove-orphans

echo "3/3 Probando..."
for i in $(seq 1 30); do curl -fs "http://localhost:$PUERTO/api/health" >/dev/null && break; sleep 2; done
curl -fs "http://localhost:$PUERTO/api/health" && echo && echo "OK -> http://$(hostname -I | awk '{print $1}'):$PUERTO/torre" \
  || { echo "La API no responde. Ver: docker compose logs --tail 50 api"; exit 1; }
