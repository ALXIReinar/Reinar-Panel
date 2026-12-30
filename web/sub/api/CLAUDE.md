# sub (сервис подписок): эндпоинты и зависимости

Карточка `sub` для `fastapi-endpoint` и `sql-queries` (только отличия). Подготовка данных — в [жизненном цикле конфиг-ссылки](../CLAUDE.md).

Отдельный сервис внутри `web/`: импортируй только из `web.sub.*`, не из `web.data`, `web.utils`, `web.config_dir` админки.

## Роутеры и доступ

Глобальной auth-middleware нет — доступ задаёт роутер. Кроме `/public`, два сегмента:

| Сегмент | Роутер | Кто вызывает | Доступ |
|---|---|---|---|
| `/api/v1/public` | `web/sub/api/sub_api.py` | клиенты VPN (подписка) | без авторизации; снаружи через `/sub/*` в `sub.caddy` |
| `/api/v1/tg-bot` | `web/sub/api/tg_routing/` | **только Telegram-бот проекта** | IP бота: `APIRouter(dependencies=[Depends(tg_routing_is_tg_bot_access)])`; наружу закрыт |
| `/api/v1/<платёжка>` | `web/sub/api/robo_payment/` | провайдер (только вебхук) | см. `web/sub/api/robo_payment/CLAUDE.md` |

- Новые эндпоинты бота — в `/tg-bot` (проверка IP на роутере tg_routing, для выдачи ссылки в payment_api.py используется TgRoutingAccessDep).
- Публичный и платёжные роутеры — в `web/sub/api/__init__.py` (`main_router`), бота — `tg_router` в `web/sub/api/tg_routing/__init__.py`; оба подключены в `web/sub/main.py`.

## Контракт `sub_prepare_script`

`sub` группирует локации с одинаковыми исходником и зависимостями и шлёт в `template_runner` по Unix-сокету. `prepare_sub(rows)` получает список словарей (`user_obj`, `config_link`, `n_address`, `n_title` — URL-кодировано) и возвращает список той же длины и порядка (`None` = ошибка локации). Пакеты из `proto_templates.sub_required_libs` должны быть установлены и разрешены в исполнителе; грузятся после AST-проверки.

`TEMPLATE_RUNNER_SOCKET` (default `/run/reinar-template/runner.sock`), `TEMPLATE_RUNNER_DEADLINE_SECONDS` (default 2 с на группу: соединение, импорт, init, вызов). Результаты собираются в исходном порядке; сбой одной группы не роняет остальные.

### Порядок обновления на пакетный контракт

Legacy-фолбэка нет: сид (`web-db-migrations`) сразу переводит `sub_prepare_script` и `extractor_script` в БД на пакетный контракт. Обновляй согласованно:
1. Собрать образы админки (`web-db-migrations`, `template-runner`) и `sub` (`sub-service`, `template-runner`).
2. Остановить старые `sub-service` и `template-runner` до сида (не запускать reinit старых нод).
3. Поднять новые IPC-исполнители отдельно (`up -d --no-deps template-runner` в админке и `sub`).
4. Проверить пользовательские шаблоны: `python -m web.db.verify_batch_contracts --pre-seed --sub-socket <sub.sock> --node-socket <node.sock>` (проверяет сокеты через `check_ready()`).
5. Накатить сид и запустить новую админку (`web/scripts/install.sh` блокирует сид при работающем старом `sub`).
6. Запустить новый `sub` (healthcheck проверяет контракт через `template_runner.client --check`) и обновить нод-клиенты.

Подписка берёт скрипт и шаблон суперобъекта из текущей строки `proto_templates`, заготовку — из `nodes_protocols.config_link`. Слои суперобъекта: подставленные поля ← константы шаблона ← константы ноды; системные `user_uuid`, `user_sub_id` всегда из подписки. Меняя шаблон, проверяй совместимость с сохранёнными заготовками.

Возвращаемый словарь:

```python
return {
    "config_link": {"default": default_uri, "karing": karing_uri, "hiddify": None},
    "conf": profile_text,
}
```

- `config_link` — словарь URI по клиентам (`default` — общий, ключ клиента перекрывает, явный `None` исключает локацию).
- `conf` — полный текст нативного профиля (для `.conf`-only шаблона достаточно `{"conf": profile_text}`). Оба поля опциональны; отсутствие варианта = штатный пропуск; возврат строки нарушает контракт.
- Параметры пира и текст конфига формирует скрипт шаблона.

`GET /api/v1/public/sub/{b64_id}`: выбор формата — явный `format` → `User-Agent` → Happ. `SubMetaFormats` берёт готовые конфиги; URI-форматтеры нормализуют и кодируют в Base64. `format=conf` / `format=amneziawg` отдают JSON-массив `{sub_node_id, title, config}` (для копирования, QR, скачивания, ZIP на фронте). Активная подписка без совместимых локаций → пустой список. Для профилей недоступная подписка → `404`; ошибки подготовки без годных профилей → `500`.

## Зависимости

| Алиас | Импорт | Что даёт |
|---|---|---|
| `PgSqlDep` | `web.sub.data.postgres` | фасад `PgSql` сервиса `sub` |
| `RedisDep` | `web.sub.data.redis_storage` | клиент Redis |
| `ArqDep` | `web.sub.config_dir.config` | `ArqRedis` — задачи в `arq_worker` |
| `TemplateClientDep` | `web.sub.config_dir.config` | `TemplateClient` к исполнителю скриптов |
| `RoboAiohttpDep` | `web.sub.config_dir.config` | `aiohttp.ClientSession` для RoboKassa |
| `TgRoutingAccessDep` | `web.sub.anything` | доступ только с IP бота (иначе 403) |

## Остальное

- `log_event`: `from web.sub.config_dir.logger_config import log_event`. `request.state.admin_id` нет — логируй `user_id`, `tg_id`, `b64_id`.
- Схемы: `web/sub/schemas/`.
- SQL: `web/sub/data/sql_queries/<сущность>_sql.py`, регистрация в `web/sub/data/postgres.py`.
- Время в платёжном API без таймзоны (бэклог D6): не усугубляй, попутно не чини.
- Тесты: `web/sub/tests`; `./run.py sub tests/<путь> -q`.
- `RecordDict`: `from web.sub.anything import RecordDict` — преобразует `asyncpg.Record` в `dict` для Pydantic v2 схем ответа (см. скилл `fastapi-endpoint`).

Удалённые планы исключены из магазина. В профиле остаются приобретённые подписки без предложений для продления. Выдача конфигов и синхронизация нод используют сохранённые связи независимо от видимости плана.
