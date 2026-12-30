# Бэклог ReinarPanel

Статусы: `active` (боль сейчас / ближайшая работа) · `deferred` (известно, сознательно отложено до триггера) · `blocked` (ждёт внешнего решения/стенда) · `done` (переносится в `archive/`).  
Приоритеты: `P0` блокер · `P1` риск/скрытый баг · `P2` долг/качество · `P3` унификация.  
Шаблон новой карточки: [TEMPLATE.md](TEMPLATE.md). Перед работой по карточке проверь её блок «Проверка актуальности» и при необходимости `git diff <found_at>..HEAD -- <файл>`.

## Active (актуально сейчас)

| ID | Приоритет | Область | Задача | Карточка |
|---|---|---|---|---|
| BL-001 | P1 | `infra` | Правила `iptables` стенда на порт 8000 не переживают перезагрузку | [BL-001](items/BL-001-stand-firewall-iptables-persistence.md) |
| BL-009 | P1 | `web`, `tests` | Утечка `app.state.arq_pool` в `conftest.py` (`test_archive_plan`) и привязка unit-тестов к БД/Redis | [BL-009](items/BL-009-web-tests-conftest-isolation-and-arq-leak.md) |

## Deferred (известно, сознательно отложено)

| ID | Приоритет | Область | Задача | Когда вернуться | Карточка |
|---|---|---|---|---|---|
| BL-002 | P1 | `node_client` | Потеря дельты трафика при рестарте (`local_state` только в памяти) | доработка учёта трафика / биллинга | [BL-002](items/BL-002-node-metrics-local-state-persistence.md) |
| BL-005 | P1 | `infra`, `node_client`, `web`, `bot` | Поставка, версионирование, команда `update` и совместимость частей | перед первыми внешними провайдерами | [BL-005](items/BL-005-distribution-update-versioning.md) |
| BL-003 | P2 | `node_client`, `web`, `infra` | Повторный живой S2-прогон четырёх `hysteria-hy2-*` на свежей установке | прогон живого стенда / `vnode-checker` | [BL-003](items/BL-003-hysteria-live-s2-recheck.md) |
| BL-004 | P2 | `infra`, `arq_worker`, `node_client` | Согласование окна S2 `vnode-checker` (п. 8.7) с 5-минутной кроной метрик | перед реализацией S2 `vnode-checker` | [BL-004](items/BL-004-vnode-checker-s2-cron-timing.md) |
| BL-007 | P2 | `infra`, `tests` | MCP PostgreSQL без `autocommit` (`idle in transaction` вешает `TRUNCATE`) | обновление MCP-стека / зависания | [BL-007](items/BL-007-mcp-postgres-autocommit.md) |
| BL-010 | P2 | `web`, `tests`, `infra` | Инфраструктура `mutmut 3.7+` (`run.py`, `pyproject.toml`) и Топ-5 пробелов тестов `web` | усиление покрытия / возврат к мутаудиту | [BL-010](items/BL-010-mutation-audit-infra-and-top5-test-gaps.md) |
| BL-013 | P2 | `web`, `frontend` | Судьба `required_user_data_obj` в `proto_templates` и критерий готовности Шага 2 | ревизия `proto_templates` / редактора шаблонов | [BL-013](items/BL-013-proto-templates-required-user-data-obj.md) |
| BL-014 | P2 | `sub`, `web`, `bot` | Разделение режимов продления (`renew`) и смены условий оффера (`replace_offer`) | проработка биллинга и смены оффера | [BL-014](items/BL-014-payment-sql-renew-vs-replace-offer.md) |
| BL-015 | P2 | `web`, `node_client`, `frontend` | Batch-эндпоинт виталов серверов для общей таблицы `/nodes` | рост флота (20–100+) / виталы в `/nodes` | [BL-015](items/BL-015-nodes-batch-vitals-endpoint.md) |
| BL-017 | P2 | `web`, `arq_worker`, `frontend` | Действия управления очередью `sub_nodes_outbox` (`retry` / `purge`, цепочка событий, защита от drift) | после обкатки read-only `/outbox` | [BL-017](items/BL-017-outbox-retry-and-purge-actions.md) |
| BL-018 | P2 | `web`, `frontend` | Кастомизация `cli_cmds` на уровне отдельной виртуальной ноды (`nodes_protocols.cli_cmds`) | кастомные CLI-команды под инстанс | [BL-018](items/BL-018-vnode-custom-cli-cmds.md) |
| BL-019 | P2 | `web`, `arq_worker`, `frontend` | Метка источника операции (`source`) в `sub_nodes_outbox` | при доработке Sync Queue (`BL-017`) | [BL-019](items/BL-019-outbox-event-source-label.md) |
| BL-020 | P2 | `node_client`, `web`, `frontend` | Таймер обратного отсчёта таймаута в `/cmd-center` | при доработке UX Command Center | [BL-020](items/BL-020-cmd-center-streaming-timeout-countdown.md) |
| BL-021 | P2 | `web`, `node_client` | Релевантные 4-шаговые инструкции установки виртуальных нод в шаблонах (`vnode_checker`) | перед внешними провайдерами / ревизией шаблонов | [BL-021](items/BL-021-template-install-instructions.md) |
| BL-022 | P1 | `node_client`, `web`, `frontend`, `infra` | Полное удаление виртуальной ноды с сервера (systemd + конфиг, без удаления TLS-серта) и `uninstall.sh` | после мержа `dev/alxi/frontend` | [BL-022](items/BL-022-vnode-server-removal-and-node-uninstall.md) |
| BL-023 | P1 | `node_client`, `web`, `frontend` | Сверка или автоподтягивание `NODE_TITLE` с `node_client` при добавлении физической ноды | ближайшая доработка API нод и агента | [BL-023](items/BL-023-node-title-handshake-validation.md) |
| BL-024 | P1 | `sub`, `sub-frontend`, `infra` | Изоляция root-каталога `sub-frontend` от админки в общем Caddy (`shared mode`) | при интеграции `sub-frontend` в общий Caddy | [BL-024](items/BL-024-shared-caddy-sub-frontend-root-isolation.md) |
| BL-006 | P3 | `arq_worker`, `infra` | Чек-лист выкладки при смене сигнатур ARQ-задач | смена сигнатур ARQ / прод-чек-лист | [BL-006](items/BL-006-deploy-checklist-arq-signature-changes.md) |
| BL-008 | P3 | `web`, `frontend` | Унификация формата `detail` ошибок и ключей `200`/`202` в `whitelist_api` | ревизия OpenAPI-контракта админки | [BL-008](items/BL-008-api-error-response-unification.md) |
| BL-011 | P3 | `web`, `tests` | Разбор и перенос 9 эпохальных тест-файлов `web/tests/` в профильные модули | чистка тестов `web/` (после BL-009) | [BL-011](items/BL-011-web-epochal-tests-cleanup.md) |
| BL-012 | P3 | `web`, `frontend`, `bot` | Единый язык ответов API и архитектура i18n бэкенда | многоязычность админки/бота (с BL-008) | [BL-012](items/BL-012-api-i18n-error-codes-and-english-messages.md) |
| BL-016 | P3 | `web`, `frontend` | Хранение кастомного цвета карточек тарифных планов в БД (`sub_plans.accent_color`) | после обкатки локального цвета в `/plans` | [BL-016](items/BL-016-sub-plans-accent-color-column.md) |

## Archive

- [legacy-2026-11-12.md](archive/legacy-2026-11-12.md) — сводка ~70 закрытых задач из прежних бэклогов (ноябрь–декабрь 2026) и таблица переноса открытых пунктов в `BL-001`…`BL-008`.
