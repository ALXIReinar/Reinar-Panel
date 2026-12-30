---
id: BL-015
title: Batch-эндпоинт виталов серверов для общей таблицы /nodes
status: deferred
priority: P2
area: [web, node_client, frontend]
kind: feature
created: 2026-12-25
found_at: 8baa2e1
revisit_when: "при росте флота серверов (20–100+) и добавлении колонок CPU/RAM/Peers в таблицу /nodes"
---

# BL-015: Batch-эндпоинт виталов серверов для общей таблицы `/nodes`

## Симптом

Сейчас `GET /api/v1/private/nodes/{node_id}/vitals` опрашивает ровно одну физическую ноду за запрос (используется внутри `NodeDetailsDrawer`). Показ живых метрик CPU%, RAM%, Peers прямо в общей таблице `/nodes` при текущем контракте породит N+1 шторм запросов на большом флоте (20–100+ серверов).

## Якоря

- `web/api/nodes/nodes_api.py` :: `GET /api/v1/private/nodes/{node_id}/vitals`
- `frontend/src/features/nodes/NodeVitalsCard.tsx` :: текущий одиночный polling в drawer
- `frontend/src/pages/NodesPage.tsx` :: таблица физических нод

## Проверка актуальности

```bash
grep -rn "/vitals" web/api/nodes/
```

## Критерий готовности

- [ ] Реализован batch-эндпоинт `GET /api/v1/private/nodes/vitals` (или фоновое кэширование последних виталов в Redis/БД кроном с выдачей за 1 запрос).
- [ ] На `/nodes` добавлены компактные колонки/индикаторы CPU%, RAM%, Peers без N+1 запросов.

## Контекст и проверенные факты

- Принято в бэклог по итогам дельта UX-аудита (`Q-01`, 2026-12-23).
- Осознанно не реализуется через клиентский N+1, чтобы не нарушать API Contract Hygiene.
