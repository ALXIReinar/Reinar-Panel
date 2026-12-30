---
id: BL-024
title: Изоляция root-каталога sub-frontend от админки в общем Caddy (shared mode)
status: deferred
priority: P1
area: [sub, sub-frontend, infra]
kind: bug
created: 2026-12-30
found_at: a69a9a1
revisit_when: "при интеграции и выкладке sub-frontend (~/projects/ReinarPanel-fe-sub/) на общий Caddy"
---

# BL-024: Изоляция root-каталога `sub-frontend` от админки в общем Caddy (`shared mode`)

## Симптом

В shared-режиме Caddy (`caddy-admin`) контейнер монтирует статику админки `../frontend/dist:/var/www/html:ro`, а подключённый [web/sub/sub.caddy](../../../web/sub/sub.caddy) также использует `root * /var/www/html` и правило `@sub_spa` (`Accept *text/html*` → `rewrite * /index.html`). При открытии ссылки подписки `https://<sub-domain>/sub/<b64_id>` в браузере (а не в VPN-клиенте) Caddy отдаёт SPA **админки** (`ReinarPanel — Admin Console`), который падает с `Unexpected token '<', "<!doctype "... is not valid JSON` при обращении к `/api/v1/private/admins/profile`.

## Якоря

- `web/docker-compose.admin.yml` :: `services.caddy.volumes` (`/var/www/html`)
- `web/sub/sub.caddy` :: `root * /var/www/html`, `@sub_spa`
- `web/sub/docker-compose.caddy.yml` :: `../../sub-frontend/dist:/var/www/html:ro`

## Проверка актуальности

```bash
grep -rn "/var/www" web/docker-compose.admin.yml web/sub/sub.caddy web/sub/docker-compose.caddy.yml
```

## Критерий готовности

- [ ] В `web/docker-compose.admin.yml` статика `sub-frontend/dist` монтируется в отдельный путь (например, `/var/www/sub:ro`), не пересекаясь с `/var/www/html` админки.
- [ ] В `web/sub/sub.caddy` указан `root * {$SUB_STATIC_ROOT:/var/www/sub}` (либо отдельный root в обоих compose), чтобы `sub` никогда не раздавал бандл админки.
- [ ] В `web/sub/scripts/install.sh` предусмотрено поведение при отсутствии собранного `sub-frontend/dist` (например, сборка или явный фолбек без раздачи SPA админки) + права на `.env.sub.prod` и volume `sub_logs` под `appuser` (`uid=999`).

## Контекст и проверенные факты

- Воспроизведено на `reinar-vds` (2026-12-30) при поднятии `sub-service` в shared Caddy режиме без `sub-frontend`.
- VPN-клиенты (`Happ`, `Hiddify`, `Karing`, `AmneziaWG`) и запросы с `?format=...` обходят `@sub_spa` и получают ответ напрямую от `sub-service`.
