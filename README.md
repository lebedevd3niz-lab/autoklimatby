# АвтоклиматБай

Сайт-каталог автокондиционеров, отопителей и услуг для Беларуси. Этапы 1–3 включены в `main`: публичный каталог, Admin и Excel можно показать на условных товарах без SMS. В черновом PR этапа 4 добавлены кабинет и обращения; вход покупателей ждёт настоящего SMS-провайдера. Фактическое состояние: [docs/PROJECT_STATUS.md](docs/PROJECT_STATUS.md).

## Локальная проверка для разработчика

Нужны Python 3.12 и Docker. Пароль ниже предназначен только для временной тестовой базы.

```bash
python3.12 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements-dev.txt
docker run --name autoklimatby-local-db -e POSTGRES_DB=autoklimatby -e POSTGRES_USER=autoklimatby -e POSTGRES_PASSWORD=dev-only-password -p 127.0.0.1:55432:5432 -d postgres:16.16-alpine
export POSTGRES_HOST=127.0.0.1 POSTGRES_PORT=55432 POSTGRES_PASSWORD=dev-only-password
export DJANGO_SETTINGS_MODULE=config.settings.test
ruff check .
python manage.py check
python manage.py makemigrations --check --dry-run
python manage.py test
```

`config.settings.test` допустим **только для автоматических тестов**. Для локального изучения Django Admin переключите настройки и задайте свои случайные секреты:

Проверка этапа 4 в изолированных тестах: `python manage.py test tests.test_stage4`. Тесты используют fake SMS только внутри `config.settings.test`. При запуске обычного сайта вход покупателей честно покажет недоступность SMS до подключения проверенного провайдера. Указания по этому шагу — [docs/SMS_INTEGRATION.md](docs/SMS_INTEGRATION.md).

```bash
export DJANGO_SETTINGS_MODULE=config.settings.development
export DJANGO_SECRET_KEY="$(python -c 'import secrets; print(secrets.token_urlsafe(48))')"
export OTP_SECRET="$(python -c 'import secrets; print(secrets.token_urlsafe(48))')"
python manage.py migrate
python manage.py seed_demo
python manage.py runserver
```

Откройте `http://127.0.0.1:8000/` для сайта. Если нужен вход в Admin, выполните `python manage.py bootstrap_roles` и `python manage.py create_owner` с интерактивным вводом телефона и пароля, затем откройте `http://127.0.0.1:8000/admin/`. Порядок работы с товарами и Excel описан в [памятке владельцу](docs/ADMIN_GUIDE.md). Команда `seed_demo` добавляет **условные** товары и цены только в локальный режим; её не запускают на сервере. Повторный запуск не создаёт дубликатов. Без неё страницы работают с пустыми состояниями до добавления настоящих товаров в Admin. Остановить тестовую БД: `docker stop autoklimatby-local-db`; повторно запустить: `docker start autoklimatby-local-db`.

В Cloud-среде адрес `127.0.0.1` открывается только внутри самой среды. Ссылка для просмотра работает лишь при настроенном HTTP Preview; его наличие нужно проверить для конкретной среды. Порядок показа каталога и Admin — в [сценарии демонстрации](docs/DEMO_GUIDE.md).

`compose.yaml`, `Caddyfile` и скрипты подготовлены, но развёртывание относится к этапу 5. Не запускайте на публичном VPS до завершения функций и проверки восстановления. Порядок и ограничения — в [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md).

[Спецификация](docs/PROJECT_SPEC.md) · [Архитектура](docs/ARCHITECTURE.md) · [База данных](docs/DATABASE.md) · [План](docs/IMPLEMENTATION_PLAN.md) · [Безопасность](docs/SECURITY.md) · [Статус](docs/PROJECT_STATUS.md)
