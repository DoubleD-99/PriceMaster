#!/usr/bin/env bash
# Выполняется на VPS: загружает образы, меняет теги в .env и пересоздаёт api/web.
set -euo pipefail

REMOTE_DIR="$1"
COMPOSE_FILE="$2"
ARCHIVE="/tmp/$3"
API_TAG="$4"
WEB_TAG="$5"
REMOVE_OLD="$6"

cd "$REMOTE_DIR"

OLD_API="$(grep -E '^API_IMAGE=' .env | cut -d= -f2-)"
OLD_WEB="$(grep -E '^WEB_IMAGE=' .env | cut -d= -f2-)"

API_IMAGE="pricemaster-api:$API_TAG"
WEB_IMAGE="pricemaster-web:$WEB_TAG"

cp .env ".env.bak.$(date +%Y%m%d%H%M%S)"

docker load -i "$ARCHIVE"

sed -i "s|^API_IMAGE=.*|API_IMAGE=$API_IMAGE|" .env
sed -i "s|^WEB_IMAGE=.*|WEB_IMAGE=$WEB_IMAGE|" .env

docker compose -f "$COMPOSE_FILE" up -d --force-recreate api web

# Ждём здоровья обоих сервисов, иначе деплой считается неуспешным.
for _ in $(seq 1 60); do
  api_status="$(docker inspect -f '{{.State.Health.Status}}' "$(docker compose -f "$COMPOSE_FILE" ps -q api)")"
  web_status="$(docker inspect -f '{{.State.Health.Status}}' "$(docker compose -f "$COMPOSE_FILE" ps -q web)")"
  if [ "$api_status" = healthy ] && [ "$web_status" = healthy ]; then
    break
  fi
  sleep 2
done

if [ "$api_status" != healthy ] || [ "$web_status" != healthy ]; then
  echo "api=$api_status web=$web_status" >&2
  docker compose -f "$COMPOSE_FILE" ps >&2
  exit 1
fi

curl -fsS -o /dev/null http://127.0.0.1:8000/health
curl -fsS -o /dev/null http://127.0.0.1:8080/

docker compose -f "$COMPOSE_FILE" ps

rm -f "$ARCHIVE"

if [ "$REMOVE_OLD" = true ]; then
  for old in $OLD_API $OLD_WEB; do
    if [ "$old" != "$API_IMAGE" ] && [ "$old" != "$WEB_IMAGE" ]; then
      docker rmi "$old" 2>/dev/null || true
    fi
  done
fi
