# Исполнитель скриптов шаблонов (`template_runner`)

Изолированный локальный исполнитель скриптов шаблонов по Unix-сокету. Используется тремя сервисами:
- `web` и `sub` — отдельный Docker-контейнер `template-runner` (`network_mode: none`, `read_only: true`, общий volume `/run/reinar-template`); в образы `web`/`sub` копируется только тонкий клиент (`client.py`, `protocol.py`).
- `node_client` — отдельный непривилегированный systemd-юнит `reinar-node-templates.service` (`DynamicUser=true`, `PrivateNetwork=true`).

Пакет не импортирует конфигурацию приложений. Одно соединение обслуживает один вызов за раз.
Дедлайн отсчитывается до получения соединения и включает очередь, импорт, верхний уровень скрипта
и исполнение. Приложение закрывает соединения через `await client.aclose()`.

```python
from template_runner import TemplateClient, TemplateError

client = TemplateClient("/run/reinar-template/runner.sock")
result = await client.run(
    script,
    "prepare_sub",
    [rows],
    libraries=declared_libraries,
    deadline_seconds=2,
    batch=True,
)
```

## Контракт скриптов шаблонов

- `prepare_sub(rows)` — **всегда** получает список словарей `{"user_obj", "config_link", "n_address", "n_title"}` и возвращает список результатов той же длины и порядка (`None` для локации с ошибкой). Если элемент списка не сериализуется в JSON, воркер заменяет только этот элемент на `None`, не роняя соседние локации пачки.
- `transform(users)` — **всегда** получает список суперобъектов пользователей и возвращает список элементов конфига той же длины и порядка.
- `parse_metrics(raw_metrics, vpn_users, local_state)` — работает с `return_state=True`; `local_state` обязан быть строго JSON-совместимым (только строковые ключи словарей, списки вместо кортежей, 64-битные целые/конечные числа).
- `config2json`, `json2config`, `bulk_add_users`, `bulk_delete_users`, `get_metrics` — одиночные вызовы (`batch=False`).

`TemplateError.code` содержит причину отказа (`timeout`, `overloaded`, `unavailable`, `dependency_denied`, `entrypoint_missing`, `invalid_signature`, `invalid_batch`, `invalid_batch_result`, `invalid_value`, `missing_input_key`, `script_failed`). Для `invalid_value` поле `TemplateError.detail` содержит безопасный путь и тип проблемного узла без пользовательских значений.

## Проверка БД перед обновлением

Перед выкладкой на существующую БД с пользовательскими шаблонами выполните:

```bash
python -m web.db.verify_batch_contracts --pre-seed
```

В режиме `--pre-seed` проверяются скрипты, которые переживут сид. Сид заменяет скрипты подписки по названию шаблона, а исходники экстракторов — по паре из названия шаблона и курсора массива. Дополнительные экстракторы штатных шаблонов также проверяются.

Сид автоматически проверяет всё итоговое состояние БД внутри транзакции и прерывает обновление со списком несовместимых записей. После обновления запустите `python -m web.db.verify_batch_contracts --socket /run/reinar-template/runner.sock` для проверки текущего состояния с IPC.

## Локальный запуск

```bash
python -m template_runner.server --socket /tmp/reinar-template.sock --allow yaml --allow secrets
```

На Linux воркер применяет фильтр seccomp (`process_limits.py`): потоки разрешены, создание новых процессов запрещено.
