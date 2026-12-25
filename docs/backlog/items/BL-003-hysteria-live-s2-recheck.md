---
id: BL-003
title: Повторный живой S2-прогон шаблонов hysteria-hy2-* на свежей установке
status: deferred
priority: P2
area: [node_client, web, infra]
kind: debt
created: 2026-12-04
found_at: 671fb2d
revisit_when: "при ближайшей прогонке живого стенда или запуске vnode-checker"
---

# BL-003: Повторный живой S2-прогон шаблонов `hysteria-hy2-*` на свежей установке

## Симптом

На коммите `671fb2d` четыре шаблона `hysteria-hy2-*` выдавали UUID без имени пользователя при серверном `userpass`. Сами записи в `seed_data.json` исправлены и подтверждены локальными unit-регрессиями, но живой сквозной прогон S2 (реальное подключение клиента + учёт трафика) на свежей установке из актуального `seed_data.json` ещё не повторялся.

## Якоря

- `web/db/seed_data.json` :: шаблоны `hysteria-hy2-tls`, `hysteria-hy2-tls-hopping`, `hysteria-hy2-tls-salamander`, `hysteria-hy2-tls-salamander-hopping`
- `web/sub/tests/unit/test_script_executor.py` :: регрессии `hysteria`

## Проверка актуальности

Проверить наличие свежего отчёта S2 по 4 шаблонам `hysteria-hy2-*` после коммита с правкой `seed_data.json` и пройти локальный smoke:
```bash
./run.py sub tests/unit/test_script_executor.py -q -k hysteria
```

## Критерий готовности

- [ ] На свежей установке из `seed_data.json` все четыре `hysteria-hy2-*` проходят S1/S1.5/S2 (подключение клиента, прохождение трафика, прирост счётчика в БД).

## Контекст и проверенные факты

- Перенесено из `backlog-after-node-client-init.md` (`P1.2`).
- В `seed_data.json` перенесены `sub_prepare_script`, YAML-конвертеры и `conf_converter_libs` из рабочей БД `reinar-vds` (прогон `2026-12-02T22-37-47_a4840f`). Круговая конвертация YAML и чистый `seed_data` уже проверены локально.
