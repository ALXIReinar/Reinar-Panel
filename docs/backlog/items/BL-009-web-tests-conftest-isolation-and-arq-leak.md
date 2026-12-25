---
id: BL-009
title: Утечка app.state.arq_pool в web/tests/conftest.py и привязка unit-тестов к БД/Redis
status: active
priority: P1
area: [web, tests]
kind: bug
created: 2026-12-25
found_at: c6591bb
revisit_when: "при ближайшей работе с тестами web или перед повторным запуском mutmut"
---

# BL-009: Утечка `app.state.arq_pool` в `web/tests/conftest.py` и привязка unit-тестов к БД/Redis

## Симптом

В ходе пилотного мутационного аудита `web` выявлены две связанные проблемы тестового каркаса:
1. **Баг изоляции тестов:** `test_archive_plan` в `test_sub_plans.py` падает при одиночном запуске с `AttributeError: 'State' object has no attribute 'arq_pool'`. В полном прогоне файла баг маскировался утечкой `test_app.state.arq_pool` от предыдущих тестов с фикстурой `mock_arq`, потому что в teardown фикстуры `client` забыта очистка `'arq_pool'`.
2. **Лишняя нагрузка на unit-тесты:** `autouse=True` фикстуры `db_seed` (`TRUNCATE` 12 таблиц + bcrypt-хэш админа + вставки) и `flush_redis` лежат в общем `web/tests/conftest.py` и срабатывают даже на чистых `web/tests/unit/`. В итоге 176 unit-тестов идут **76 с** (~0.35 с на тест) вместо ~2 с, а интеграционный тест миграций `test_review_migration.py` (создаёт временную БД в PostgreSQL через `CREATE DATABASE` и гоняет `alembic`) ошибочно лежит в `web/tests/unit/`.

## Якоря

- `web/tests/conftest.py :: client`, `db_seed`, `flush_redis`, `mock_arq`
- `web/tests/integrate/test_sub_plans.py :: test_archive_plan`
- `web/tests/unit/test_review_migration.py :: test_review_migration`

## Проверка актуальности

```bash
./run.py web tests/integrate/test_sub_plans.py -k test_archive_plan -q
./run.py web tests/unit/test_jwt_factory.py -q
```
Если `test_archive_plan` падает с `AttributeError: 'State' object has no attribute 'arq_pool'`, а unit-тесты требуют запущенный PostgreSQL/Redis — дефект актуален.

## Критерий готовности

- [ ] В teardown фикстуры `client` (`web/tests/conftest.py`) добавлена очистка `'arq_pool'`; `test_archive_plan` запрашивает `mock_arq` и проходит в изоляции (`-k test_archive_plan`).
- [ ] `autouse=True` фикстуры `db_seed` и `flush_redis` перенесены в `web/tests/integrate/conftest.py` (или включаются только для `integrate/`), а `test_review_migration.py` перенесён в `web/tests/integrate/`.
- [ ] `./run.py web tests/unit -q` проходит без подключений к PostgreSQL/Redis за единицы секунд.

## Контекст и проверенные факты

- Найдено в пилотном мутационном аудите `web` на `c6591bb` (подробности в `.claude/artifacts/report-pilot-mutation-audit-web-2026-12-24.md`).
- Замеры: `test_node_commander_schema.py` / `test_stream4_security.py` / `test_jwt_factory.py` с `--noconftest` проходят за 0.27–0.60 с против ~76 с за весь `web/tests/unit` с текущим `conftest.py`.
- Для `mutmut` на `jwt_factory.py` отвязка от `conftest.py` ускоряет прогон 267 мутантов с ~6–8 минут до **4–5 секунд** (~80–100×).
