# Frontend Spec Sketch — ReinarPanel

Черновой каркас спецификации фронтенда ReinarPanel для детальной проработки в отдельной сессии.

> **Контекст веток**: текущая ветка `dev/alxi/frontend` отведена от `dev/master`, а актуальный рефакторинг API (`templates_api.py`, `nodes_protocols.py` вместо legacy `web/api/protocols/`) находится в `dev/backend`. Карта доменов ниже составлена по актуальному `dev/backend` — перед интеграцией реального фронта нужно подтянуть `dev/backend`.

## 1. Общие границы

- **Режим деплоя**: статический SPA (`frontend/dist` -> `/var/www/html` в `web/admin.caddy`), same-origin запросы `/api/v1/*`.
- **Авторизация**: HttpOnly cookies (`access_token`, `refresh_token`, JWT RS256); продление cookie выполняет бэкенд на `/api/v1/private/*`. На `127.0.0.1` бэкенд может пропускать без логина.
- **Целевая модель разработки**: Gemini Neon (`agy`), дизайн-ориентир и эталонные паттерны зафиксированы по итогам кастинга EdgeGate Control (`/home/alxi/projects/edgegate-casting/neon`).
- **Стек и дизайн-токены**: см. [frontend-stack-and-design.md](frontend-stack-and-design.md).
- **Язык интерфейса**: EN по умолчанию через `i18next` (`src/locales/en.json`).
- **Контракт API**: автогенерация типов из FastAPI OpenAPI (`./run.py frontend gen-api`).

## 2. Карта доменов и экранов (по `dev/backend:web/api/`)

### 2.1. Auth & Admin Profile (`auth_panel_api.py`)
- `POST /api/v1/public/admins/login` — экран входа.
- `PUT /api/v1/private/admins/logout` — выход.
- `GET /api/v1/private/admins/profile` — профиль текущего админа в хедере/сайдбаре.
- `POST /api/v1/private/admins/seances` — таблица активных сеансов/устройств.

### 2.2. Physical Nodes (`nodes/nodes_api.py`)
- `GET /api/v1/private/nodes/all`, `GET /{node_id}` — список физических серверов + карточка/детали ноды.
- `POST /create`, `PUT /update/{node_id}`, `DELETE /{node_id}` — CRUD серверов.
- `GET /{node_id}/vnodes` — список виртуальных нод (инстансов VPN-ядер) на сервере.
- `POST /{node_id}/reinit` — реинициализация виртуальных нод на нод-клиенте (с подтверждением и отображением результата).

### 2.3. Virtual Nodes (`nodes/nodes_protocols.py`)
- `GET /api/v1/private/nodes/protocols/{np_id}` — карточка виртуальной ноды с привязанным шаблоном (`tmp_id`), `user_visible`, `metrics_command`, `config_link`.
- `PUT /{np_id}`, `DELETE /{np_id}` — редактирование параметров и удаление виртуальной ноды.
- Связь с `cmd_center/config_file/write`: после смены `url_tmp` в шаблоне требуется пересохранить конфиг виртуальной ноды для перерендера `config_link`.

### 2.4. Proto Templates & Editors (`templates_api.py`)
- `GET /api/v1/private/templates/all`, `GET /{tmp_id}` — список шаблонов (системные read-only vs пользовательские editable).
- `POST /create`, `PUT /{tmp_id}`, `DELETE /{tmp_id}` — CRUD + сценарий **Duplicate** для системных шаблонов.
- `PUT /{tmp_id}/user_injectors` — редактор экстракторов/инжекторов пользователей шаблона.
- **Ключевой UI-узел (Split Editor)**:
  - поле `url_tmp` с живой подсветкой `{{placeholder}}` и служебных токенов;
  - CodeMirror 6 редакторы скриптов шаблона и JSON-объектов пользователей;
  - индикатор несохранённых правок и блокировка редактирования системных шаблонов.

### 2.5. Users Management (`users/users_api.py`)
- `GET /api/v1/private/users/all`, `GET /{user_id}` — таблица пользователей с пагинацией, фильтрами и массовым выбором.
- `POST /bulk/add`, `PUT /bulk/update`, `DELETE /bulk/delete` — массовые операции.
- `PUT /meta/{user_id}`, `PUT /subs/{user_id}` — редактирование метаданных и подписок пользователя.

### 2.6. Subscription Plans (`sub_plans_api.py`)
- `GET /api/v1/private/subscriptions/plans/all`, `GET /{plan_id}` — тарифные планы / группы подписок.
- `POST /create`, `PUT /{plan_id}`, `DELETE /{plan_id}` — CRUD планов.
- `PUT /{plan_id}/locations` — матрица/пикер привязки виртуальных нод (локаций) к тарифному плану.

### 2.7. Command Center & Core Config Editor (`node_commander/node_commander_api.py`)
- `POST /api/v1/private/cmd_center/remote_execute` — запуск разрешённых команд на выбранных физических нодах + вывод результата.
- `GET /config_file/read`, `PUT /config_file/write` — редактор конфиг-файла VPN-ядра на CodeMirror 6 (JSON/YAML/TOML/WireGuard) с валидацией и предупреждением о конфликте портов.
- `POST /core_protocol/user/action` — ручное управление пользователем на инстансе ядра.

### 2.8. Command Execution History (`node_commander/execute_history.py`)
- `GET /api/v1/private/cmd_center/history/all` — журнал удалённого выполнения команд с фильтрацией и раскрываемым просмотром stdout/stderr (моноширинный `IBM Plex Mono`).

### 2.9. Command Whitelist (`whitelist_api.py`)
- `GET /api/v1/private/whitelist/all` — таблица базового белого списка команд.
- `POST /bulk/add`, `PUT /bulk/update`, `DELETE /bulk/delete` — массовое добавление, переключение статусов и удаление.

## 3. Что детализировать в отдельной спеке

1. Навигационная структура (группировка 9 доменов в сайдбаре, хлебные крошки, быстрый переход между Node / VNode / Template / Config Editor).
2. Точные query-параметры пагинации, сортировки и фильтрации по каждому эндпоинту (сверка с Pydantic-схемами `web/schemas/`).
3. Матрица обработки HTTP-ошибок (`401` редирект на `/login`, `422` маппинг на поля формы, таймауты нод-клиента `502/504`).
4. Детальный UX редактора шаблонов (`url_tmp` плейсхолдеры, валидация `user_injectors`, diff перед сохранением конфига ядра).
5. Поэтапный roadmap реализации (MVP-срезы и критерии приёмки Playwright E2E на каждый домен).
