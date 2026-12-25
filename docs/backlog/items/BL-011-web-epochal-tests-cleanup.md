---
id: BL-011
title: Разбор и перенос 9 эпохальных тест-файлов web/tests/ в профильные модули
status: deferred
priority: P3
area: [web, tests]
kind: debt
created: 2026-12-25
found_at: c6591bb
revisit_when: "при наведении порядка в тестах web/ (желательно после BL-009)"
---

# BL-011: Разбор и перенос 9 эпохальных тест-файлов `web/tests/` в профильные модули

## Симптом

В `web/tests/` накопилось 9 «эпохальных» файлов, названных по волнам/стримам ревью вместо тестируемого домена (`test_stream4_security.py`, `test_stream4_review_fixes.py`, `test_review_stream1_sql.py`, `test_review_migration.py`, `test_*_wave4.py`). Это затрудняет поиск тестов по домену и создаёт точечное дублирование с профильными тест-файлами.

## Якоря

- `web/tests/unit/test_stream4_security.py` → `test_jwt_factory.py`, `test_redis_storage.py` (новый), `test_node_schema.py` (новый), `test_link_substitution.py`, `test_node_commander_schema.py`, `test_admins_schema.py`
- `web/tests/unit/test_review_migration.py` → перенос в `web/tests/integrate/` (см. `BL-009`)
- `web/tests/integrate/test_stream4_review_fixes.py` → `test_auth_middleware.py`, `test_nodes_reinit.py`, `test_nodes_protocols.py`, `test_remote_execute.py`, `test_config_file_write.py`
- `web/tests/integrate/test_review_stream1_sql.py` → `test_sub_plans.py`, `test_bulk_add_users.py`, `test_bulk_delete_users.py`, `test_users_update.py`
- `web/tests/integrate/test_nodes_wave4.py` → `test_nodes.py`, `test_nodes_protocols.py`
- `web/tests/integrate/test_sub_plans_wave4.py` → `test_sub_plans.py`
- `web/tests/integrate/test_wave4_cmd_and_whitelist.py` → `test_whitelist.py`, `test_remote_execute.py`, `test_config_file_read.py` / `test_config_file_write.py`
- `web/tests/integrate/test_cores_and_templates_wave4.py` → `test_templates.py`
- `web/tests/integrate/test_users_wave4.py` → `test_users_get.py`, `test_users_update.py`, `test_bulk_add_users.py`

## Проверка актуальности

```bash
ls -1 web/tests/unit/test_*stream* web/tests/unit/test_review* web/tests/integrate/test_*wave4* web/tests/integrate/test_*stream* 2>/dev/null
```

## Критерий готовности

- [ ] Уникальные тесты из эпохальных файлов перенесены в профильные модули без потери покрытия, подтверждённые дубли удалены, пустые файлы-обёртки удалены.
- [ ] Весь набор `./run.py web tests -q` зелёный после переноса.

## Контекст и проверенные факты (результаты мутационного диффа пилота)

Ни один из проверенных эпохальных файлов нельзя удалять целиком без переноса — в каждом есть уникальные проверки:
- **`test_stream4_security.py`:**
  - `TestRefreshTokenHashing` — **30 уникальных убийств** в `jwt_factory.py` (`reissue_aT_by_rt` вообще не покрыт в `test_jwt_factory.py`: 43 мутанта `no tests`) → перенести в `test_jwt_factory.py`.
  - `TestWhitelistFailClosed` — **21 уникальное убийство** в `redis_storage.py` (fail-closed ветки `is_whitelisted`) → перенести в `web/tests/unit/test_redis_storage.py`.
  - `TestNodePrivateIpSSRF` — **1 уникальное убийство** (`is_loopback` для `127.0.0.1`) → перенести в `web/tests/unit/test_node_schema.py`.
  - `TestConfigRendererNoneValue` — **1 уникальное убийство** (`'' if v is None else v`) → перенести в `test_link_substitution.py`.
  - `TestExecCmdRedirects` — кейс `>` дублирует `test_node_commander_schema.py` (удалить), кейсы `<`, `>>`, `2>` уникальны (перенести).
  - `TestUserAgentTruncation` — `test_long_user_agent_is_truncated_to_200` является **полным дублем** `test_admins_schema.py::TestTokenPayloadSchema::test_user_agent_too_long_is_truncated` (удалить); `test_long_user_agent_with_html_stays_within_200` уникален (перенести).
  - `TestNodeClientSecretConfig` — тривиальная проверка атрибута `env.node_client_secret` (кандидат на удаление после переноса `test_node_client_secret_header_configured_in_lifespan`).
- **`test_nodes_wave4.py`:** **8 уникальных убийств** в `_normalize_country_code` (`test_nodes.py` вообще не тестирует `country_code`).
- **`test_review_stream1_sql.py`:** **4 уникальных убийства** в `SubPlansQueries.edit_vnodes_set` (в `test_sub_plans.py` при attach нет активных подписок, ветка `add_outbox_ids` пуста).
- **`test_sub_plans_wave4.py`:** **0 уникальных убийств по `mutmut` — это артефакт слепой зоны `mutmut` на SQL-строки!** Файл уникально проверяет `hide_config_settings` и витринные CTE (`offers`, `locations.country_code`, `active_subs_count`), удалять без переноса нельзя.
- **`test_wave4_cmd_and_whitelist.py`:** единственный в связке с `test_whitelist.py` вызывает `is_whitelisted`, плюс проверяет категории whitelist, бэкапы/rollback и таймаут `remote_execute`.
