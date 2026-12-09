# arq_worker (фоновые задачи): зависимости

Карточка для `sql-queries`. Эндпоинтов нет (`fastapi-endpoint` не применяется).

Отдельный сервис внутри `web/`: импортируй только из `web.arq_worker.*`, не из `web.data`/`web.utils` админки.

## Задачи

- Задача: `async def имя(ctx: dict, ...)` в `web/arq_worker/funcs/`.
- Регистрация в `functions`/`cron_jobs` (`web/arq_worker/arq_config.py`). Без неё `enqueue_job('имя', ...)` поставит задачу, но воркер отбросит с «function not found» (в админке не видно).

## Зависимости — декораторы

Объявлены в `web/arq_worker/depends_fabric.py`; передаются именованным аргументом (в сигнатуре default `None`):

| Декоратор | Аргумент | Что даёт |
|---|---|---|
| `@pg_sql_dep` | `db: PgSql` | `web.arq_worker.data.postgres.PgSql` из `ctx['pg_pool']` |
| `@arq_dep` | `arq: ArqRedis` | постановка следующих задач (цепочки) |
| `@aiohttp_dep` | `aio_http: ClientSession` | запросы к нод-клиентам |

```python
@pg_sql_dep
@arq_dep
async def reset_day_user_traffic(ctx: dict, outbox_event_ids: list[dict] | None = None, db: PgSql = None, arq: ArqRedis = None):
    ...
```

Вспомогательным функциям передавай `db` аргументом — не открывай второе соединение.

## Доставка операций в ядро

- `bulk_action_users_by_node`: `user_uuid`/`user_sub_id` → `required_user_data_obj`, поверх `constant_user_data_obj` шаблона, поверх `constant_node_data_obj` ноды (побеждает последний; системные `user_uuid`, `user_sub_id` всегда из операции). `custom_params` — отдельно, по типу add/delete.
- Триггер PG обновляет `sub_node_operation_revisions` при записи outbox: ключ `(node_proto_id, user_sub_id)` хранит последний `event_id` и монотонную ревизию. Строка переживает ACK и физическое удаление подписки; `event_id` — поиск, ревизия — порядок; delete переживает удаление подписки до ACK.
- До HTTP воркер сверяет `event_id` с последними ревизиями: устаревшие удаляет, подтверждённые пропускает. Каждому пользователю соответствует запись в `revisions`; элемент задачи ARQ — один числовой `event_id`.
- HTTP-успех версионированной пачки подтверждает сохранение/учёт ревизий нодой. Запись конфига и применение в ядре проверяй отдельно.

### Порядок обновления P1.3

1. Обновить нод-клиент до версии с `revisions` (принимает старые запросы для пар без ревизии).
2. Остановить отправляющие ARQ, дождаться завершения HTTP. На dev-стенде сверить конфликтующие пары с привязкой и доступом в ядре, убрать отложенные задачи со списками `event_id` (устаревшие удалить из outbox, актуальным поставить задачи с числовым `event_id`).
3. Накатить миграцию `0d7a8f423c15`, запустить обновлённый ARQ (на повторе перечитает ревизии из PG).

## Остальное

- `log_event`: `from web.arq_worker.utils.arq_logger_config import log_event` (без `request`). В начале — метка задачи, например `\033[35m[ARQ Traffic Reset]\033[0m`.
- SQL: `web/arq_worker/data/sql_queries/<сущность>_sql.py`, регистрация в `web/arq_worker/data/postgres.py`.
- `nodes_protocols.user_visible` — видимость локации подписчику. Фоновые операции с виртуальной нодой зависят от активности её физического нод-клиента.
- Тесты: `web/arq_worker/tests`; `./run.py arq_worker tests/<путь> -q`.
