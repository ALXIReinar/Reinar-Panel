---
id: BL-012
title: Единый язык ответов API и архитектура i18n бэкенда
status: deferred
priority: P3
area: [web, frontend, bot]
kind: debt
created: 2026-12-25
found_at: 8baa2e1
revisit_when: "при добавлении многоязычности админки/бота или ревизии OpenAPI-контракта (связано с BL-008)"
---

# BL-012: Единый язык ответов API и архитектура i18n бэкенда

## Симптом

Часть ответов бэкенда (`POST /api/v1/private/nodes/protocols/{np_id}/verify` — `checks[].message`, предупреждения `url_tmp` в `PUT /api/v1/private/templates/{tmp_id}`, сообщения `HTTPException.detail`) возвращается на русском языке в англоязычном интерфейсе админки. При добавлении новых локалей фронтенда (`ru.json`, `zh.json` и т.д.) серверные строки на кириллице ломают локализацию.

## Якоря

- `web/api/nodes/nodes_protocols.py` :: `POST /api/v1/private/nodes/protocols/{np_id}/verify` (`checks[].message`)
- `web/api/templates_api.py` :: `PUT /api/v1/private/templates/{tmp_id}` (`warnings[].message`)
- `web/api/` :: русскоязычные `HTTPException.detail`
- `docs/backlog/items/BL-008-api-error-response-unification.md` :: связанная унификация формата ошибок

## Проверка актуальности

```bash
grep -rn "[А-Яа-яЁё]" web/api/ | grep -E "message|detail" | head -20
```

## Критерий готовности

- [ ] Дефолтные человекочитаемые сообщения API переведены на английский (или отдаются как `fallback_message`).
- [ ] Согласована и внедрена схема структурированных кодов + параметров (`{ code, params, fallback_message }`) без словарей на бэкенде; перевод выполняется исключительно в словарях фронтенда/бота.

## Контекст и проверенные факты

- Выявлено в дельта UX-аудите (`D-05` / `W4-04`, 2026-12-23).
- Осознанно отложено до появления требования многоязычности админки/бота; временно ключи `Instance Diagnostics` мапятся на EN-заголовки на стороне фронтенда.
- Рационально делать совместно с `BL-008` при унификации `ErrorDetail`.
