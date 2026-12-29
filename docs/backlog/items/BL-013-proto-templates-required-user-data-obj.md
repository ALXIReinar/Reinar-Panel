---
id: BL-013
title: Судьба required_user_data_obj в proto_templates и критерий готовности Шага 2
status: deferred
priority: P2
area: [web, frontend]
kind: debt
created: 2026-12-25
found_at: 8baa2e1
revisit_when: "при ревизии схемы proto_templates или доработке редактора шаблонов"
---

# BL-013: Судьба `required_user_data_obj` в `proto_templates` и критерий готовности Шага 2

## Симптом

При создании нового шаблона протокола в визарде редактора `Step 2 (User JSON)` сразу горит зелёным, хотя `required_user_data_obj` пуст. При этом поле остаётся открытым для ручного редактирования в схеме `proto_templates`, хотя системный набор обязательных переменных (`user_uuid`, `user_sub_id`) исходный код уже подсыпает в суперобъект автоматически.

## Якоря

- `web/db/models.py` :: `ProtoTemplates.required_user_data_obj`, `ProtoTemplates.constant_user_data_obj`
- `web/api/templates_api.py` :: создание и обновление шаблона (`proto_templates`)
- `template_runner/core/user_template.py` :: сборка суперобъекта пользователя
- `frontend/src/features/templates/TemplateEditorShell.tsx` :: расчёт статуса готовности `Step 2 (User JSON)`

## Проверка актуальности

```bash
grep -rn "required_user_data_obj" web/ template_runner/ frontend/src/
```

## Критерий готовности

- [ ] Принято архитектурное решение: убрать `required_user_data_obj` из пользовательской схемы `proto_templates` (фиксированный системный набор подсыпается автоматически) либо задать явный контракт валидации.
- [ ] Обновлены миграция/схемы API и критерий готовности `Step 2 (User JSON)` в редакторе шаблонов.

## Контекст и проверенные факты

- Выявлено в дельта UX-аудите (`W4-05`, 2026-12-23).
- Причина двойственная: `constant_user_data_obj` действительно опционален, а `required_user_data_obj` исторически требовал минимум `{"user_uuid": "{USER_UUID}", "user_sub_id": "{USER_SUB_ID}"}`, которые уже подсыпаются кодом де-факто.
