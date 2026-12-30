---
id: BL-007
title: MCP-сервер PostgreSQL оставляет транзакции открытыми (нет autocommit)
status: deferred
priority: P2
area: [infra, tests]
kind: infra
created: 2026-11-04
found_at: c6591bb
revisit_when: "при обновлении MCP-стека или повторных зависаниях тестов на TRUNCATE/DDL"
---

# BL-007: MCP-сервер PostgreSQL оставляет транзакции открытыми (нет `autocommit`)

## Симптом

После выполнения SELECT-запросов через MCP `*-postgresql` соединение остаётся в состоянии `idle in transaction`, удерживая разделяемые блокировки таблиц. В результате параллельные DDL-операции и `TRUNCATE TABLE ... RESTART IDENTITY CASCADE` в тестах `pytest` молча висят до таймаута.

## Якоря

- `devharness/test_stack.py :: start_mcp`
- `devharness/codex_mcp.py`
- `.agents/plugins/rp/rules/AGENTS.md` (текущий обход — ручной `ROLLBACK`)

## Проверка актуальности

Выполнить любой `SELECT 1` через MCP `test-postgresql` и проверить `pg_stat_activity` на наличие сессии в состоянии `idle in transaction`.

## Критерий готовности

- [ ] MCP PostgreSQL настроен в режиме `autocommit` (или переведён на read-only MCP-сервер, не держащий открытую транзакцию после запроса).
- [ ] После проверки убрано временное требование ручного `ROLLBACK` из агентных правил.

## Контекст и проверенные факты

- Перенесено из `backlog-after-node-client-init.md` (`D3`).
- Сейчас компенсировано организационным правилом в `AGENTS.md` и заметкой в памяти проекта.
