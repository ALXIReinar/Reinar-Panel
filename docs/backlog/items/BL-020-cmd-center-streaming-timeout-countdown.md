---
id: BL-020
title: Таймер обратного отсчёта таймаута при выполнении команды в Command Center
status: deferred
priority: P2
area: [node_client, web, frontend]
kind: feature
created: 2026-12-30
found_at: a69a9a1
revisit_when: "при улучшении UX Command Center и диагностических команд"
---

# BL-020: Таймер обратного отсчёта при выполнении команды в `/cmd-center`

## Симптом

При запуске долгой или стриминговой команды (например, `journalctl -f`) в `/cmd-center` интерфейс показывает только спиннер до истечения `COMMAND_TIMEOUT` на `node_client` — возникает ощущение зависания и желание перезагрузить страницу. Сейчас значение `env.command_timeout` известно только `node_client`, а бэкенд `web` не отдаёт `timeout_seconds` фронту.

## Якоря

- `node_client/api/execute/execute_api.py` :: `env.command_timeout`
- `web/api/node_commander/node_commander_api.py` :: `execute_cmd_on_node`
- `web/api/whitelist_api.py` :: `GET /api/v1/private/whitelist/all`
- `frontend/src/features/cmd-center/RemoteExecuteTab.tsx` :: запуск удалённой команды

## Проверка актуальности

```bash
grep -rn "timeout_seconds\|command_timeout" web/api/ node_client/api/ frontend/src/features/cmd-center/
```

## Критерий готовности

- [ ] Бэкенд отдаёт `timeout_seconds` (из конфигурации `node_client` через `/ping`/`/vitals` или единого параметра `web`) в одном из запросов при открытии `/cmd-center`.
- [ ] В `RemoteExecuteTab` во время выполнения команды отображается живой обратный отсчёт (`Remaining: Ns`) до принудительного завершения по таймауту.

## Контекст и проверенные факты

- Предложено владельцем на VDS-смоке (2026-12-30); сам механизм `timed_out: true` + `HTTP 200` и частичный вывод уже работают и проверены.
