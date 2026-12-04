#!/bin/sh
set -eu
source_dir="${1:?Укажите каталог резервной копии}"
[ -s "$source_dir/database.dump" ] && [ -f "$source_dir/media.tar" ] || {
  echo 'Не найдены database.dump и media.tar.' >&2
  exit 1
}
echo 'ВНИМАНИЕ: текущая база будет заменена содержимым копии.' >&2
printf 'Для продолжения введите RESTORE: ' >&2
read -r answer
[ "$answer" = RESTORE ] || exit 1
docker compose exec -T db sh -c 'pg_restore -U "$POSTGRES_USER" -d "$POSTGRES_DB" --clean --if-exists --no-owner' < "$source_dir/database.dump"
docker compose exec -T web tar -C /app/media -xf - < "$source_dir/media.tar"
echo 'Восстановление завершено. Проверьте данные вручную.'
