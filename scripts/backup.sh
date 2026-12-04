#!/bin/sh
set -eu
destination="${1:?Укажите новый каталог для резервной копии}"
if [ -e "$destination" ]; then
  echo 'Каталог уже существует; выберите новый путь.' >&2
  exit 1
fi
mkdir -m 700 "$destination"
docker compose exec -T db sh -c 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc' > "$destination/database.dump"
docker compose exec -T web tar -C /app/media -cf - . > "$destination/media.tar"
echo "Копия сохранена: $destination"
