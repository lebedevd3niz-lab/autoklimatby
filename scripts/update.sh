#!/bin/sh
set -eu
[ -f .env ] || { echo 'Отсутствует .env.' >&2; exit 1; }
docker compose build web
docker compose run --rm web python manage.py migrate --plan
backup_dir="${1:?Укажите новый каталог для копии перед обновлением}"
sh scripts/backup.sh "$backup_dir"
docker compose run --rm web python manage.py migrate --noinput
docker compose run --rm web python manage.py collectstatic --noinput
docker compose up -d --no-deps web caddy
echo 'Проверьте /healthz/ и основные сценарии.'
