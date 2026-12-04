# АвтоклиматБай

Фундамент будущего каталога автокондиционеров, отопителей и услуг для Беларуси. Сейчас готовится **этап 1**, а публичный сайт, Excel и настоящие SMS ещё не реализованы. Фактическое состояние: [docs/PROJECT_STATUS.md](docs/PROJECT_STATUS.md).

## Локальная проверка для разработчика

Нужны Python 3.12 и Docker. Пароль ниже предназначен только для временной тестовой базы.

```bash
python3.12 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements-dev.txt
docker run --name autoklimatby-local-db -e POSTGRES_DB=autoklimatby -e POSTGRES_USER=autoklimatby -e POSTGRES_PASSWORD=dev-only-password -p 127.0.0.1:55432:5432 -d postgres:16.11-alpine
export POSTGRES_HOST=127.0.0.1 POSTGRES_PORT=55432 POSTGRES_PASSWORD=dev-only-password
export DJANGO_SETTINGS_MODULE=config.settings.test
ruff check .
python manage.py check
python manage.py makemigrations --check --dry-run
python manage.py test
```

`config.settings.test` допустим **только для автоматических тестов**. Для локального изучения Django Admin переключите настройки и задайте свои случайные секреты:

```bash
export DJANGO_SETTINGS_MODULE=config.settings.development
export DJANGO_SECRET_KEY="$(python -c 'import secrets; print(secrets.token_urlsafe(48))')"
export OTP_SECRET="$(python -c 'import secrets; print(secrets.token_urlsafe(48))')"
python manage.py migrate
python manage.py bootstrap_roles
python manage.py create_owner
python manage.py runserver
```

Откройте `http://127.0.0.1:8000/admin/`. Публичный сайт пока отсутствует. Остановить тестовую БД: `docker stop autoklimatby-local-db`; повторно запустить: `docker start autoklimatby-local-db`.

`compose.yaml`, `Caddyfile` и скрипты подготовлены, но развёртывание относится к этапу 5. Не запускайте на публичном VPS до завершения функций и проверки восстановления. Порядок и ограничения — в [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md).

[Спецификация](docs/PROJECT_SPEC.md) · [Архитектура](docs/ARCHITECTURE.md) · [База данных](docs/DATABASE.md) · [План](docs/IMPLEMENTATION_PLAN.md) · [Безопасность](docs/SECURITY.md) · [Статус](docs/PROJECT_STATUS.md)
