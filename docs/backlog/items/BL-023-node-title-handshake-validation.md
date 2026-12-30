---
id: BL-023
title: Сверка или автоподтягивание NODE_TITLE с node_client при добавлении/редактировании физической ноды
status: deferred
priority: P1
area: [node_client, web, frontend]
kind: feature
created: 2026-12-30
found_at: a69a9a1
revisit_when: "при ближайшей доработке API физических нод и node_client"
---

# BL-023: Сверка или автоподтягивание `NODE_TITLE` с `node_client`

## Симптом

При добавлении физической ноды в админке (`POST /api/v1/private/nodes/add`) сервер синхронно пингует `node_client` и возвращает `200 OK` даже если `title`, введённый админом, **не совпадает** с `NODE_TITLE` в `.env.node.prod` на нод-клиенте. В результате нода выглядит успешно добавленной, но при старте и `POST /reinit` нод-клиент запрашивает `/api/v1/server/nodes/{NODE_TITLE}/startup` со старым именем, получает `404` → `502` на `reinit` и `428 Precondition Required` на конфигах, бэкапах, метриках и outbox.

## Якоря

- `node_client/api/system/system_api.py` :: `GET /api/v1/server/node/ping` (или `env.node_title`)
- `web/api/nodes/nodes_api.py` :: `add_node_api`, `update_node_api`
- `frontend/src/features/nodes/NodeFormFields.tsx` :: поле `title` (временная подсказка добавлена 2026-12-30)

## Проверка актуальности

```bash
grep -rn "NODE_TITLE\|node_title" node_client/ web/api/nodes/
```

## Критерий готовности

- [ ] `node_client` отдаёт `node_title` в ответе `GET /api/v1/server/node/ping` (или отдельном эндпоинте handshake).
- [ ] Выбран и реализован один из вариантов (рекомендуемый — второй):
  1. `web` при `POST /private/nodes/add` и `PUT /private/nodes/{id}` сверяет `body.title` с `node_title` агента и возвращает `409`/`422` при расхождении; **или**
  2. (Рекомендуется) `title` на админке при добавлении физической ноды подтягивается автоматически из ответа `node_client` (`env.node_title`), исключая ручной ввод и рассинхрон (а при переименовании — либо запрет, либо переход `/startup` на идентификацию по `node_id` / `private_ip`).

## Контекст и проверенные факты

- Воспроизведено на живом смоке `reinar-vds` (2026-12-30): в БД нода называлась `no-for-delete`, а в `.env.node.prod` оставалось `smoke-node-1`, что сломало одновременно `reinit` (502), `config/read`, `config/backups`, `verify`, сбор метрик и 9 событий outbox (428).
- Как временная мера на фронте добавлена явная подсказка под полем `Node Title` в `NodeFormFields.tsx`.
