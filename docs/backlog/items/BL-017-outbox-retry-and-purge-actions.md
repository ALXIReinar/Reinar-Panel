---
id: BL-017
title: Действия управления очередью sub_nodes_outbox (retry / purge)
status: deferred
priority: P2
area: [web, arq_worker, frontend]
kind: feature
created: 2026-12-25
found_at: 8baa2e1
revisit_when: "после обкатки read-only страницы /outbox, когда понадобятся ручные операции восстановления очереди"
---

# BL-017: Действия управления очередью `sub_nodes_outbox` (`retry` / `purge`)

## Симптом

Очередь фоновых операций синхронизации с нодами `sub_nodes_outbox` доступна только на чтение через `GET /api/v1/private/outbox/all` (на Этапе 3 в админке добавляется read-only страница `/outbox`). При зависших или безнадёжных задачах у SRE нет безопасных ручек в админке для ручного перезапуска (`retry`) или удаления (`purge`) конкретной записи с логированием.

## Якоря

- `web/api/dashboard_api.py` :: `GET /api/v1/private/outbox/all`
- `web/arq_worker/funcs/outbox_cleaner.py` :: обработка и backoff очереди `sub_nodes_outbox`
- `frontend/src/api/dashboard.ts` :: клиентский запрос `/outbox/all`

## Проверка актуальности

```bash
grep -rn "outbox" web/api/
```

## Критерий готовности

- [ ] Реализованы защищённые эндпоинты `POST /api/v1/private/outbox/{id}/retry` и `DELETE /api/v1/private/outbox/{id}` с аудит-логированием (`log_event`).
- [ ] На странице `/outbox` админки добавлены подтверждаемые действия `Retry` и `Purge` для записей очереди.

## Контекст и проверенные факты

- Выявлено в дельта UX-аудите (2026-12-23) при выделении `Sync Queue` в отдельную страницу `/outbox`.
- Автоматический backoff в `outbox_cleaner` уже доработан в `dev/master` (`8df292b`), ручное управление — следующий шаг для Ops.
