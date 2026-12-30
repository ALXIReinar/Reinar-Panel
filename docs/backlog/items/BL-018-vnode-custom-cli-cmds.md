---
id: BL-018
title: Кастомизация cli_cmds на уровне отдельной виртуальной ноды (nodes_protocols.cli_cmds)
status: deferred
priority: P2
area: [web, frontend]
kind: feature
created: 2026-12-29
found_at: 8baa2e1
revisit_when: "когда потребуется настраивать индивидуальный набор быстрых CLI-команд для конкретных инстансов (сверх шаблона)"
---

# BL-018: Кастомизация `cli_cmds` на уровне отдельной виртуальной ноды (`nodes_protocols.cli_cmds`)

## Симптом

Сейчас `cli_cmds` хранится только в `proto_templates.cli_cmds` (шаблонные команды с плейсхолдерами `{service_name}`, `{config_path}`). Если конкретной виртуальной ноде нужен отличающийся набор быстрых команд (кастомные флаги, дополнительные диагностические команды или отключение части шаблонных), переопределить их на уровне `nodes_protocols` невозможно — все инстансы на одном шаблоне делят один список.

## Якоря

- `web/db/models.py` :: `ProtoTemplates.cli_cmds`, `NodesProtocols`
- `web/api/nodes/nodes_protocols.py` :: создание и обновление виртуальной ноды
- `frontend/src/features/nodes/InstanceCliDrawer.tsx` :: панель быстрых CLI-команд инстанса

## Проверка актуальности

```bash
grep -rn "cli_cmds" web/db/models.py web/api/nodes/ web/schemas/nodes_protocols_schema.py
```

## Критерий готовности

- [ ] Добавлена колонка `nodes_protocols.cli_cmds` (JSON/JSONB, миграция Alembic); при создании инстанса список копируется из `proto_templates.cli_cmds` (или наследуется при `NULL`).
- [ ] Обновлены `VNodeDetail` / `PUT /api/v1/private/nodes/protocols/{np_id}` и OpenAPI-типы фронтенда.
- [ ] В админке на `/vnodes/:npId` добавлен редактор/переопределение быстрых команд инстанса с подстановкой `{service_name}`, `{config_path}` и кнопкой сброса к шаблону.

## Контекст и проверенные факты

- Выявлено по итогам проверки Сессии 3 (2026-12-29).
- Базовый баг запуска команд с `{service_name}` / `{config_path}` (блокировавшихся валидатором `r'[\{\}]'` в `ExecCMDNodeSchema`) закрывается подстановкой полей `vnode` на фронте в `InstanceCliDrawer` без миграции БД; полноценная кастомизация под каждый инстанс вынесена сюда.
