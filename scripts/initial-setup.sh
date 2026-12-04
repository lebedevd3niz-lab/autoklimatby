#!/bin/sh
set -eu
[ -f .env ] || { echo 'Сначала создайте и заполните .env.' >&2; exit 1; }
docker compose build web
docker compose up -d db
docker compose run --rm web python manage.py migrate --noinput
docker compose run --rm web python manage.py bootstrap_roles
docker compose run --rm web python manage.py collectstatic --noinput
docker compose up -d
echo 'Проверьте HTTPS и затем создайте владельца: docker compose exec web python manage.py create_owner'
