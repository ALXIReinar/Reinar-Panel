# Жизненный цикл конфиг-ссылки

Формат ссылки и клиентские варианты задаёт шаблон. `sub` передаёт данные, нормализует query-параметры и собирает HTTP-ответ. Роутинг и зависимости — в [карточке API](api/CLAUDE.md).

## 1. Шаблон ссылки

`proto_templates.url_tmp` — заготовка с двумя порядками плейсхолдеров:

- **Первый порядок — `{имя}`**: подставляет `prepare_sub` при выдаче подписки. Типовые поля (определяет шаблон): `{n_title}` (`nodes_protocols.title`, URL-кодируется), `{n_address}` (`nodes_protocols.sub_node_address`, при `NULL` — `nodes.ip`), `{user_uuid}` (из суперобъекта).
- **Второй порядок — `{{ключ}}`**: Jinja2 подставляет из серверного конфига (JSON или через `proto_templates.config2json_script`). `flatten_json` склеивает путь через `___`, числа — 0-индексы (`{{inbounds___0___port}}` — порт первого inbound).

~~~text
vless://{user_uuid}@{n_address}:{{inbounds___0___port}}?encryption=none&flow={flow}&type={{inbounds___0___streamSettings___network}}#{n_title}
~~~

Схема редактирования шаблонов в админке требует `{{node___title}}` и `{{node___address}}` в `url_tmp`, а seed-шаблоны используют аргументы `n_title` и `n_address` скрипта выдачи. Учитывай расхождение при смене `url_tmp` через API.

## 2. Sub-ready ссылка виртуальной ноды

`nodes_protocols.config_link` — результат подстановки второго порядка (первый порядок подставляется позже).

- Установщик бронирует виртуальную ноду и шлёт конфиг при подтверждении → админка рендерит и сохраняет `config_link` (без конфига или при ошибке поле может остаться пустым).
- При записи конфига через админку нод-клиент рендерит ссылку из нового конфига, админка сохраняет → подписки отдаются без чтения файлов нод.

Сменил `url_tmp` существующей ноды — перерендери `config_link`. Если данные в ссылке уже есть, выходной формат меняй через `proto_templates.sub_prepare_script`.

## 3. Готовая ссылка пользователя

Эндпоинт подписки для каждой доступной локации запускает `prepare_sub(user_obj, config_link, n_address, n_title)` в песочнице; скрипт возвращает словарь готовых вариантов. Доп. библиотеки — в `proto_templates.sub_required_libs`.

[Контракт результата и правила выдачи](api/CLAUDE.md#контракт-sub_prepare_script).

## Суперобъект пользователя

Словарь из трёх слоёв (при совпадении ключей побеждает более поздний):

| Источник | Содержимое |
|---|---|
| `proto_templates.required_user_data_obj` | Поля пользователя (маркеры `{USER_UUID}`, `{USER_SUB_ID}`; набор задаёт шаблон). |
| `proto_templates.constant_user_data_obj` | Константы шаблона (flow, теги ядра). |
| `nodes_protocols.constant_node_data_obj` | Данные виртуальной ноды (напр. публичный ключ Reality). Префиксы: `sub_link_` (ссылка), `node_` (ядро). |

- `sub` передаёт суперобъект как `user_obj` в `sub_prepare_script`.
- ARQ собирает суперобъекты (или список для bulk) из подписок и шаблонов и шлёт нод-клиенту.
- Write-behind caching хранит суперобъекты в буфере («фарш»); при записи файла `templates_users_extractors` преобразуют их в записи пользователей для ядра.
- Операции через API ядра передают данные в `api_bulk_add_user_script` / `api_bulk_delete_user_script` с `bulk_add_script_custom_params` / `bulk_delete_script_custom_params`.
- `proto_templates.metrics_parser_code` получает `raw_metrics`, `vpn_users` (копия словаря суперобъектов из буфера ноды) и `local_state`.
