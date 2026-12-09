# node_client (агент на физической ноде): эндпоинты и зависимости

Карточка `node_client` для скилла `fastapi-endpoint` (только отличия от общих правил).

**БД нет** — `sql-queries` не применяется. Инстансы ядер и конфиги — в `ConfigWriteBuffer` (write-behind кеш, пишет на диск сам).

## Роутеры и доступ

- Главный роутер: `node_client/api/__init__.py`, `main_router = APIRouter(prefix='/api/v1/server')`. Новые роутеры подключай туда.
- Доступ: `OnlyAdminAccessMiddleware` (`node_client/api/middleware.py`) — только IP админки (`127.0.0.1`, `10.0.0.1`, `env.admin_panel_private_ip`). Отдельная auth-зависимость не нужна.
- Запросы нод-клиента в админку на `/api/v1/server/*` — см. `web/api/CLAUDE.md`.

## Зависимости

| Алиас | Импорт | Что даёт |
|---|---|---|
| `CoreBuffersDep` | `node_client.api.proto_core.write_behind_caching_file` | `ConfigWriteBuffer` — инстансы ядер, конфиги, состояние |
| `AioHttpAdminDep` | `node_client.config` | `aiohttp.ClientSession` к админке |

## Остальное

- `log_event`: `from node_client.utils.logger_config import log_event`. `request.state.admin_id` нет.
- Схемы: `node_client/schemas/`.
- `/node/config/read` и `/node/config/write` используют путь конфига из метаданных виртуальной ноды; поле `path` сверяется с ним.
- Специфика ядра — в скриптах шаблонов (`template_runner`), не через `if` по имени ядра в эндпоинте.

## Исполнение шаблонов

- `ConfigWriteBuffer.compile_node` берёт исходники из ответа админки `/startup`. `config2json(raw)` / `json2config(data)` читают/сериализуют конфиг (без скрипта — JSON). Экстрактор `transform(users)` принимает список суперобъектов, возвращает массив той же длины и порядка для `flatten_array_cursor`. Конвертеры берут `conf_converter_libs`, экстракторы — своё поле `libs`.
- Доп. зависимости объявляются в шаблоне; `reinar-node-templates` (`template_runner`) грузит установленные и разрешённые пакеты после AST-проверки. Вызов по локальному Unix-сокету. `GET /api/v1/server/node/template-library-policy` возвращает разрешённые пакеты (включая `--allow` из `TEMPLATE_RUNNER_EXTRA_ARGS`). Переход на пакетные экстракторы: обновить нод-клиенты до реинициализации поверх нового сида (`node_client/scripts/install.sh` перезапускает `reinar-node-templates` и `reinar-node`, проверяет контракт через `--check`).
- Опциональные `bulk_add_users`, `bulk_delete_users`, `get_metrics`, `parse_metrics` компилируются с `proto_python_lib`. При успехе API ядра и на файловом пути add/delete идут в буфер. HTTP-успех `/proto_core/user/bulk/action` подтверждает приём буфером; запись конфига и перезагрузка ядра — асинхронно.
- При наличии `revisions` (по `user_sub_id`) нод-клиент сверяет ревизии под блокировкой виртуальной ноды до hot-reload. Пользователи, ревизии и флаг ожидающего сброса пишутся в `.state.json` до ACK; при старте сброс повторяется. Ревизия удалённого пользователя сохраняется (защита от позднего add). Старый формат работает для пар без принятой ревизии.
- Метрики: сначала API-скрипт, при `raw is None` — CLI. `parse_metrics(raw, vpn_users, local_state)` принимает данные обоих; `vpn_users` — словарь суперобъектов по `user_uuid`. Парсеры считают дельты накопительных счётчиков; API и CLI обязаны сохранять счётчики между опросами. Проверяй и команду шаблона, и переопределение виртуальной ноды.
- При init/reinit каждая виртуальная нода получает свои области имён; глобальные переменные живут в кеше воркера (при замене воркера создаются заново). Состояние парсера между опросами — в `local_state` (сохраняется при reinit, очищается при рестарте нод-клиента).
- Тесты: `node_client/tests`; `./run.py node_client tests/<путь> -q` (по умолчанию `--mode mock`).
