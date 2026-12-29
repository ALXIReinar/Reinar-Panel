---
id: BL-016
title: Хранение кастомного цвета карточек тарифных планов в БД (sub_plans.accent_color)
status: deferred
priority: P3
area: [web, frontend]
kind: feature
created: 2026-12-25
found_at: 8baa2e1
revisit_when: "после обкатки локального цвета карточек на фронте, если понадобится синхронизация между несколькими админами"
---

# BL-016: Хранение кастомного цвета карточек тарифных планов в БД (`sub_plans.accent_color`)

## Симптом

Цветная левая граница карточек тарифных планов на `/plans` и их локальный порядок хранятся только в `localStorage` браузера конкретного администратора. При работе нескольких админов или смене браузера визуальная цветовая разметка тарифов не синхронизируется.

## Якоря

- `web/db/models.py` :: `SubPlans`
- `web/api/sub_plans_api.py` :: `GET /api/v1/private/subscriptions/plans/all`, `PUT /api/v1/private/subscriptions/plans/{plan_id}`
- `frontend/src/pages/PlansPage.tsx` :: цветовая разметка карточек в `localStorage`

## Проверка актуальности

```bash
grep -rn "accent_color" web/ frontend/src/
```

## Критерий готовности

- [ ] Добавлена nullable-колонка `accent_color VARCHAR(7)` (HEX `#RRGGBB`) в `sub_plans` через миграцию Alembic и проброшена в DTO/API планов.
- [ ] Фронтенд читает и сохраняет `accent_color` через API (с сохранением локального drag-and-drop порядка отдельно от `sub_plans.position`).

## Контекст и проверенные факты

- Выявлено по итогам дельта UX-аудита (`H-05`, 2026-12-23).
- На Этапе 3 фича обкатывается чисто на фронтенде через `localStorage` без изменений схемы БД.
