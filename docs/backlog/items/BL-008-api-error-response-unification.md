---
id: BL-008
title: Унификация формата ошибок detail и ключей ответа 200/202 в API web
status: deferred
priority: P3
area: [web, frontend]
kind: debt
created: 2026-12-14
found_at: c6591bb
revisit_when: "при следующей ревизии OpenAPI-контракта админки или крупном рефакторинге API"
---

# BL-008: Унификация формата ошибок `detail` и ключей ответа `200`/`202` в API `web`

## Симптом

В админском API `web` формат ошибок `HTTPException.detail` несогласован: часть маршрутов возвращает сырую строку (`'Требуется повторная аутентификация'`, `'Группа подписок не найдена'`), а остальные — объект `{'success': False, 'message': ...}`. Кроме того, `POST /api/v1/private/whitelist/bulk/add` при `200` отдаёт ключ `white_cmd_ids`, а при частичной вставке `202` — другой ключ `success_insert_cmds`. Фронтенд вынужден поддерживать нормализатор `src/api/errors.ts` и ветвление под два ключа.

## Якоря

- `web/api/auth_panel_api.py` :: `401` с строковым `detail`
- `web/api/templates_api.py`, `web/api/sub_plans_api.py`, `web/api/node_commander/node_commander_api.py` :: строковые `HTTPException(detail=...)`
- `web/api/whitelist_api.py` :: `POST /api/v1/private/whitelist/bulk/add` (`white_cmd_ids` vs `success_insert_cmds`)
- `frontend/src/api/errors.ts` :: временный нормализатор на стороне фронтенда

## Проверка актуальности

```bash
grep -rn "HTTPException(" web/api/ | grep -E "detail=['\"]"
grep -rn "white_cmd_ids\|success_insert_cmds" web/api/whitelist_api.py
```

## Критерий готовности

- [ ] Введён единый контракт ошибок `detail` (например, `{"code", "message", ...}` или единая схема `ErrorDetail`) во всех роутах `web/api/`.
- [ ] `POST /api/v1/private/whitelist/bulk/add` возвращает стабильную структуру ключей для `200` и `202`.
- [ ] Перегенерирована OpenAPI-схема фронтенда (`./run.py frontend gen-api`) и упрощён `frontend/src/api/errors.ts`.

## Контекст и проверенные факты

- Перенесено из `front-to-backend-backlog.md` (`B-22`, единственный незакрытый пункт из 23).
- Текущий workaround на фронтенде (`src/api/errors.ts`) стабильно закрывает UX-проблему, поэтому задача не блокирует релиз.
