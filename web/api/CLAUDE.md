# web (админка): эндпоинты и зависимости

Карточка `web` для `fastapi-endpoint` и `sql-queries` (только отличия от общих правил).

## Роутеры и доступ

- Главный роутер: `web/api/__init__.py`, `main_router = APIRouter(prefix="/api/v1")`. Новые роутеры — `main_router.include_router(...)`; у `nodes` — свой агрегатор `web/api/nodes/__init__.py`.
- Сегменты `/private`, `/public`, `/server` проверяет глобальная `AuthUXASGIMiddleware` (`web/api/middleware.py`), не зависимость:
  - `/api/v1/private/*` (и всё остальное) — JWT в cookie; `request.state.admin_id`;
  - `/api/v1/public/*` — без авторизации;
  - `/api/v1/server/*` — без JWT, только с `127.0.0.1` (`web/scripts/create_admin.py` → `/api/v1/server/admins/sign_up`) и из `NODES_PRIVATE_NETWORK` (нод-клиенты). Роутеры: `server_router = APIRouter(prefix='/server/...')`.
- `web/admin.caddy` отдаёт наружу только `/api/v1/public/*` (свой rate-limit) и `/api/v1/private/*`; `/server` закрыт.
- Админские эндпоинты (`prefix='/private/...'`) берут `_: JWTCookieDep` — продлевает `access_token` в cookie (41 из 47; без него только служебные и публичные).

## Зависимости

| Алиас | Импорт | Что даёт |
|---|---|---|
| `PgSqlDep` | `web.data.postgres` | фасад `PgSql` (соединение из пула на запрос) |
| `RedisDep` | `web.data.redis_storage` | клиент Redis |
| `ArqDep` | `web.config_dir.config` | `ArqRedis` — задачи в `arq_worker` |
| `NodeExecAiohttpDep` | `web.config_dir.config` | `aiohttp.ClientSession` к нод-клиентам |
| `JWTCookieDep` | `web.schemas.cookie_settings_schema` | продление cookie `access_token` |

## Как шаблон доходит до виртуальной ноды

- `nodes_protocols.tmp_id` → `proto_templates`. `NodesQueries.get_startup_data` берёт скрипты шаблона и экстракторы из `templates_users_extractors` по ID. В выдаче — зарегистрированные ноды (`reg_status = 2`) с путём конфига. `user_visible` управляет показом локации в подписке.
- `metrics_command` в `nodes_protocols` перекрывает поле шаблона (при SQL `NULL` — из шаблона; установщик может задать свою команду). `reload_core_command` — из ноды.
- При подтверждении регистрации админка строит `nodes_protocols.config_link` из конфига через `config2json` и `url_tmp` текущего шаблона. Конвертер вызывается по Unix-сокету; исполнитель грузит разрешённые пакеты из `conf_converter_libs` после AST-проверки. `sub` читает сохранённый результат. Обновление через `/private/templates` меняет БД: нод-клиент подтянет скрипты при старте/reinit, сохранённую ссылку нужно перерендерить отдельно.

## Остальное

- Для уже зарегистрированной ноды после изменения `url_tmp` повтори запись конфига через `PUT /private/cmd_center/config_file/write`. Админка передаёт текущий шаблон нод-клиенту и сохраняет возвращённую ссылку. Один `reinit` не обновляет `config_link`.

- `log_event`: `from web.utils.logger_config import log_event`.
- Схемы: `web/schemas/*_schema.py`.
- Общая логика эндпоинтов модуля — `handlers.py` рядом с роутером (`web/api/users/handlers.py`); `db`, `arq` передавай аргументами.
- SQL: `web/data/sql_queries/<сущность>_sql.py`, регистрация в `PgSql` — `web/data/postgres.py`.
- Тесты: `web/tests/unit`, `web/tests/integrate`; `./run.py web tests/<путь> -q`.
- `RecordDict`: `from web.utils.anything import RecordDict` — преобразует `asyncpg.Record` в `dict` для Pydantic v2 схем ответа (см. скилл `fastapi-endpoint`).
