# Init Физической ноды

## Ограничения и принцип

**Simplicity**: По ходу работы нод клиент больше НЕ должен требовать служебные данные для исполнения операции

**Completness**: Все эти данные нод клиент получает при инициализации. 

**Integrity**: нод клиент не запустится, если хоть одно поле не пройдёт валидацию. Эта проверка гарантирует, что во время работы какое-то поле не соответсвует и вызовет ошибку


### Startup

#### Новый метод `_phys_node_sys_init`

На стадии включения нод клиент стучится на админку и запрашивает все необходимые данные для управления **впн инстансами** (процессами xray/singbox/e.t.c). Каждый элемент списка нужно провести через `ConfigWriteBuffer.register_node()`. Каждый элемент - словарь, - содержит:
  1. `node_proto_id`
  2. `filepath`
  3. `user_injectors`
      1. `flatten_array_cursor`
      2. `extractor_script`
      3. `libs`
  4. `reload_command`
  5. `config2json_script`
  6. `json2config_script`
  7. `conf_converter_libs`
  8. `api_bulk_add_user_script`
  9. `api_bulk_delete_user_script` 
  10. `metrics_command`
  11. `api_metrics_script`
  12. `proto_python_lib` (общая строка библиотек для всех скриптов, кроме составления подписки(`sub_prepare_script` + `sub_required_libs`))
  13. `metrics_parser_code`
      1. `metrics_parser_libs`, УДАЛИТЬ ИЗ `proto_templates`
      2. Привести в порядок запрос `get_all_nodes_for_metrics_cron()` (10-20  line) в `web/arq_worker/data/sql_queries/metrics_collect_sql.py`. Удалить дубликаты полей при селекте

## Новые зависимости 

### 1. Эндпоинт на админке /api/v1/server/nodes/{node_name}}/startup

Разместить в [web/api/nodes/nodes_api.py]()

Этот эндпоинт будет дёргать нод клиент для получения всех данных для инициализации

- `node_name` - env.node_title нод клиента. Это уникальное имя физической ноды, по которому админка идентифицирует физическую ноду. (`nodes.title`)

## Что необходимо обновить 

### 1. Нод клиент

#### 1.1. Переработать `ConfigWriteBuffer`
1. add_user и delete_user - больше НЕ будут **регистрировать ноду** и принимать эти аргументы:   
    - user_injectors: list[dict]
    - reload_command: str | None
    - config2json_script: str | None
    - json2config_script: str | None
    - conf_converter_libs: str | None
2. bulk_action - использует add_user, delete_user. Нужно убрать из сигнатуры метода 5 аргументов упомянутых выше

#### 1.2. Обновить эндпоинты в `node_client/api/node_config/node_config_api.py`

1. `/read` и `/write`
    - нужно упростить чтение конфиг файла, использовать конвертеры напрямую. Возможно написать вспомогательный метод в `ConfigWriteBuffer` для обработки через config2json скрипты

#### 1.3. Обновить эндпоинты в `node_client/api/execute_api.py`

1. `/metrics`. Нуждается в переработке. Как должно быть
        
    0. Эндпоинт теперь принимает только `node_proto_id` и `metrics_port`
    1. Прямой выбор скриптов из `buffer.node_metadata`
    2. Ситуативный выбор подхода. Практический пример
        1. Есть апи скрипт, есть cli команда
        2. Апи скрипт получил метрики
            - Если апи скрипт ничего не дал и есть cli, то пробуем cli.
        3. Передаём в `metrics_parser_code` ненулевые метрики(`api_metrics or cli_metrics`) 
    3. Вызов скрипта обработки метрик (`metrics_parser_code`)
    4. Отдаём список словарей "{user_sub_id, total_used_mb}"

**Что сохранить?**
- вставка `metrics_port` в `metrics_command` через форматирование (`.format()`)
- использование песочницы + выбор `get_metrics` (`HotReloadExecutor.execute_action_script(..., action='get_metrics',)`
- Передавать в `HotReloadExecutor.execute_action_script()`:
    1. сырые метрики `"raw_metrics": raw_metrics`
    2. Копию списка пользователей виртуальной ноды `"vpn_users": copy.deepcopy(buffer.buffer_storage[body.node_proto_id])`
    3. Переносное окружение для нужд скриптов `"local_state": buffer.local_state[body.node_proto_id]`
   
#### 1.4. Обновить эндпоинты в  `node_client/api/proto_core/proto_core_users_api.py`

`/user/bulk/action`

Логически не изменился. Просто обновить передачу параметров и входные параметры

- Новое тело запроса
```py
class BaseUserCoreSchema(BaseModel):
    node_proto_id: int = Field(..., gt=0, description='ID инстанса ядра (виртуальной ноды')
    core_port: int | None = Field(gt=0, le=65535, description='Порт к апи ядра для взаимодействия через скрипты')
    custom_params: dict | None = Field(
        description='Зависимости для скрипта, которые идут отдельно от объекта пользователя'
    )
    users: list[dict]
    action_script: str | None
    action: Literal["add", "delete"] = Field(
        description="Операция, выполняемая скриптом. Вставка или удаление. 1 - add, 2 - delete. Допускаются строки и цифры"
    )

    @field_validator("action", mode="before")
    @classmethod
    def convert_int_to_str(cls, value):
        mapping = {1: "add", 2: "delete"}
        # Если пришло число 1 или 2, меняем его на строку
        return mapping.get(value, value)
```
- Измениь вызов `buffer.bulk_action()` в соответствии с новой сигнатурой


### 2. Микросервис фона

**Ситуация**: Существующие функции завязаны на использовании служебных скриптов 

**Цель**: Убрать их сбор и передачу при запросах на нод клиент

**Расположение**:
1. Сами функции - [web/arq_worker/funcs]()
2. Методы с SQL запросами - [web/arq_worker/data/sql_queries]()

#### Как распознать избыточность?

**Сокращения таблиц**
1. proto_templates pt
2. templates_users_extractors tue

**Рекомендации к анализу и исправлению**
1. Идти от SQL запросов (Расположение в `web/arq_worker/data/sql_queries`). Столбцы, которые больше не нужно передавать в запросы на нод клиент:
    - любые столбцы из таблицы `templates_users_extractors`. В коде это `user_injectors`
    - `pt.reload_core_command`
    - `pt.proto_python_lib`
    - `pt.api_bulk_add_user_script`
    - `pt.api_bulk_delete_user_script`
    - `pt.json2config_script`
    - `pt.config2json_script`
    - `pt.conf_converter_libs`
    - `np.metrics_command`
    - `pt.api_metrics_script`
    - `pt.proto_python_lib`
    - `pt.metrics_parser_code`
    - `pt.metrics_parser_libs`

### 3. Админка

**Ситуация**: Аналогична **микросервису фона**

**Цель**: Аналогична **микросервису фона**

**Рекомендации к поиску избыточности**: Аналогична **микросервису фона**

**Расположение**
- Функционал для управления нод клиентом [web/api/node_commander]()
- бизнес-процесс добавления локаций в тарифный план: [web/api/sub_plans_api.py]()
- Функционал управления подписками пользователей в файле [web/api/users]()

#### web/api/node_commander

**1, 2 GET /config_file/read** & **PUT /config_file/write**

Написать новый SQL метод на основе **db.nodes_protocols.get_node_for_file_edit()**. Убрать избыточность в НОВОМ SQL запросе. Не вносить изменений в существующий SQL-метод

**3. POST /core_protocol/user/action**

Убрать избыточность из SQL метода **get_core_proto_deps_by_user_sub()**

#### web/api/sub_plans_api.py

**1. PUT /{plan_id}/locations** 

1. Обновить эндпоинт в соответствии с новой `bulk_action_users_by_node` в [web/arq_worker/funcs/bulk_action_on_core_proto]()
2. Требуется изменить SQL запрос в **db.sub_plans.edit_vnodes_set()**. Исключить из SQL избыточные столбцы

#### web/api/users/users_api.py

**PUT /subs/{user_id}**

1. Убрать избыточность из SQL метода **db.users.edit_user_subs()**
2. Обновить второстепенную функцию **put_to_arq_bg_single()** в [web/api/users/handlers.py]() в соответствии с упрощением данных
