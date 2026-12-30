---
id: BL-019
title: Метка источника операции (source) в sub_nodes_outbox
status: deferred
priority: P2
area: [web, arq_worker, frontend]
kind: feature
created: 2026-12-30
found_at: a69a9a1
revisit_when: "при доработке ручного управления Sync Queue (BL-017) или аудита доставки операций"
---

# BL-019: Метка источника операции (`source`) в `sub_nodes_outbox`

## Симптом

Сейчас запись в `sub_nodes_outbox` хранит только тип операции (`1=add`, `2=delete`), `user_sub_id`, `node_proto_id`, `retry_count`, `next_retry_at` и `last_error`. При разборе зависших событий или длинной цепочки (`add` → `delete`) админ не видит, **откуда** возникло каждое событие (например: сброс лимита трафика, крона блокировки просроченных подписок, редактирование локаций тарифа, ручное действие в админке, покупка через бота).

## Якоря

- `web/db/models.py` :: `SubNodesOutbox`
- `web/data/sql_queries/sub_plans_sql.py` :: запись outbox при смене локаций плана
- `web/data/sql_queries/users_sql.py` :: запись outbox при операциях над подписками
- `web/arq_worker/funcs/sub_revocator.py` :: отзыв истёкших подписок
- `web/arq_worker/funcs/traffic_resetter.py` :: сброс трафика и разблокировка
- `web/api/dashboard_api.py` :: `GET /api/v1/private/outbox/all`
- `frontend/src/pages/OutboxPage.tsx` :: таблица Sync Queue

## Проверка актуальности

```bash
grep -rn "sub_nodes_outbox" web/db/models.py web/data/sql_queries/ web/arq_worker/
```

## Критерий готовности

- [ ] Миграция Alembic добавляет колонку `source` (enum или `varchar` со справочником констант через `@dataclass`) в `sub_nodes_outbox`.
- [ ] Все точки записи в `sub_nodes_outbox` (`web`, `sub`, `arq_worker`) передают осмысленный `source` (`plan_locations_edit`, `traffic_reset`, `sub_expire`, `traffic_limit_block`, `admin_manual`, `payment_activate` и т.д.).
- [ ] `GET /api/v1/private/outbox/all` и страница `/outbox` отображают источник события.

## Контекст и проверенные факты

- Предложено владельцем по итогам живого смока на `reinar-vds` (2026-12-30).
- Упрощает диагностику цепочек событий вместе с `BL-017`.
