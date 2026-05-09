#!/usr/bin/env bash
# DataCop: Alembic'i backend container içinde çalıştırır (Python 3.11 + psycopg2 hazır).
# Host'ta Python 3.9 ve eksik sürücülerle uğraşmamak için kullanın.
#
# Kullanım (depo kökünden, docker compose ile aynı dizin):
#   ./backend/scripts/run_alembic_docker.sh
#   ./backend/scripts/run_alembic_docker.sh upgrade head
#   ./backend/scripts/run_alembic_docker.sh current
#
# Ortam: DATACOP_BACKEND_CONTAINER (varsayılan: fastapi-backend)
#        DATACOP_COMPOSE_FILE    (varsayılan: <repo>/docker-compose.yml)

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BACKEND_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
ROOT_DIR="$(cd "$BACKEND_DIR/.." && pwd)"
CONTAINER="${DATACOP_BACKEND_CONTAINER:-fastapi-backend}"
COMPOSE_FILE="${DATACOP_COMPOSE_FILE:-$ROOT_DIR/docker-compose.yml}"

if ! docker info >/dev/null 2>&1; then
  echo "run_alembic_docker.sh: Docker erişilebilir değil (docker info başarısız)." >&2
  exit 1
fi

if [[ ! -f "$COMPOSE_FILE" ]]; then
  echo "run_alembic_docker.sh: Compose dosyası yok: $COMPOSE_FILE" >&2
  exit 1
fi

if docker compose version >/dev/null 2>&1; then
  DC=(docker compose -f "$COMPOSE_FILE")
elif docker-compose version >/dev/null 2>&1; then
  DC=(docker-compose -f "$COMPOSE_FILE")
else
  echo "run_alembic_docker.sh: 'docker compose' veya 'docker-compose' gerekli." >&2
  exit 1
fi

if [[ $# -eq 0 ]]; then
  set -- upgrade head
fi

cd "$ROOT_DIR"
exec "${DC[@]}" exec -T "$CONTAINER" alembic "$@"
