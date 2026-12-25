---
id: BL-010
title: Инфраструктура mutmut 3.7+ и Топ-5 пробелов покрытия в исходном коде web
status: deferred
priority: P2
area: [web, tests, infra]
kind: debt
created: 2026-12-25
found_at: c6591bb
revisit_when: "при выделении времени на усиление регрессионного покрытия web или раскатке мутационного аудита на сервисы"
---

# BL-010: Инфраструктура `mutmut 3.7+` и Топ-5 пробелов покрытия в исходном коде `web`

## Симптом

Пилотный мутационный аудит `web` (`mutmut 3.7.0`) выявил:
1. **Нерабочую обвязку запуска аудита:** `./run.py web audit` не прокидывает `ENV_FILE` из `devharness.test_stack`, а при аварийном падении `mutmut` с кодом выхода `1` скрывает ошибку и печатает ложное `✅ Выживших мутантов нет`; секция `[tool.mutmut]` в `pyproject.toml` использует устаревшие ключи `paths_to_mutate`/`tests_dir`.
2. **Пять реальных логических пробелов в тестах `web/`**, подтверждённых выжившими мутантами (подробности ниже):
   - **`jwt_factory.py :: add_ttl_limit`** — не проверяется фактическая величина `exp - iat` для `access_token`/`refresh_token`/`ws_token` (мутация `==` → `!=` позволяет `access_token` получить 30-дневный TTL refresh-токена; `ttl_wT` → `None` тоже выживает).
   - **`jwt_factory.py :: get_jwt_decode_payload`** — не тестируются `verify_exp=True` vs `verify_exp=False` на просроченном токене и проверка `audience` (удаление `options={'verify_exp': verify_exp}` и `audience=None` выживают).
   - **`redis_storage.py :: CommandWhitelistCache`** — не тестируется пустая/пробельная команда `""`/`"   "` при активном whitelist (мутация `if not parts or not whitelist:` → `and` падает с `IndexError` на `parts[0]`), не тестируется выключенный whitelist при пустой таблице (`is_whitelisted` → `True`), и не проверяется `cls.whitelist_mode is None` после `flush_whitelist()`.
   - **`node_schema.py :: _normalize_country_code`, `_validate_private_ip`** — нет негативных тестов на `country_code` (проходят `"РФ"`, `"DEU"`, `"1A"` при мутации булевых операторов); проверка `is_unspecified`/`is_link_local` в `_validate_private_ip` замаскирована тестовой сетью `NODES_PRIVATE_NETWORK=127.0.0.0/8,10.0.0.0/8` (при широкой сети `0.0.0.0/0` мутация `or` → `and` пропустит `0.0.0.0` / `169.254.169.254`).
   - **`sub_plans_sql.py :: SubPlansQueries.all`** — не проверяется пагинация `limit`/`offset` (замена аргументов `limit` или `offset` на `None` выживает, т.к. в тестах ≤2 плана и `limit=20, offset=0`).

## Якоря

- `run.py :: run_audit`
- `pyproject.toml :: [tool.mutmut]`
- `web/utils/jwt_factory.py :: add_ttl_limit`, `get_jwt_decode_payload`, `reissue_aT`, `reissue_aT_by_rt`
- `web/data/redis_storage.py :: CommandWhitelistCache.is_whitelisted`, `flush_whitelist`, `set_base_whitelist`
- `web/schemas/node_schema.py :: _normalize_country_code`, `_validate_private_ip`
- `web/data/sql_queries/sub_plans_sql.py :: SubPlansQueries.all`

## Проверка актуальности

1. Инфраструктура: проверить, прокидывает ли `run.py :: run_audit` окружение `test_stack.test_environment(ROOT)` и проверяет ли реальный код/вывод `mutmut run`.
2. Код/тесты: проверить наличие тестов на `exp - iat` в `test_jwt_factory.py`, `verify_exp`/`audience`, пустую команду в `CommandWhitelistCache.is_whitelisted`, невалидные `country_code`, и `limit=1&offset=1` в `test_sub_plans.py` (или прогнать `git diff c6591bb..HEAD` по указанным якорям).

## Критерий готовности

- [ ] Починен `run.py :: run_audit`: передаётся `test_stack.test_environment(ROOT)`, аварийный выход `mutmut` не маскируется под «0 выживших», поддержан `--max-children`.
- [ ] Обновлён `[tool.mutmut]` в `pyproject.toml` под синтаксис `mutmut 3.7+` (`source_paths`, `only_mutate`, `also_copy`, `pytest_add_cli_args_test_selection`, флаг `disable_test_id_escaping_and_forfeit_all_rights_to_community_support=true`).
- [ ] Дописаны точечные тесты, убивающие перечисленные 5 групп выживших мутантов в `jwt_factory.py`, `redis_storage.py`, `node_schema.py` и `sub_plans_sql.py`.

## Контекст и проверенные факты (обязательно учесть при следующих прогонах `mutmut 3.7.0`)

1. **Изолированный каталог `mutants/`:** `mutmut 3.7.0` копирует только `source_paths` и `also_copy`, делает `chdir("mutants")` и удаляет корень репо из `sys.path`. Нельзя ставить одиночный файл в `source_paths` — нужно `source_paths = ["web"]`, `only_mutate = ["web/путь/к/модулю.py"]`, `also_copy = ["template_runner"]`.
2. **Ложные `killed` из-за кириллических `ids=` в pytest:** `mutmut` сохраняет `nodeid` с экранированной кириллицей (`\u0441...`), после чего дочерний `pytest.main([nodeid])` падает с `USAGE_ERROR` → `BadTestExecutionCommandsException` → код `1`, который `mutmut` засчитывает как **ложный `killed`** (в `test_nodes.py` это дало 12 фальшивых убийств на `node_schema.py`). Лечится добавлением `-o disable_test_id_escaping_and_forfeit_all_rights_to_community_support=true` в `pytest_add_cli_args` и контролем отсутствия `BadTestExecutionCommandsException` в логе.
3. **Гонка на общей тестовой БД:** при интеграционных прогонах обязательно передавать `--max-children 1`, иначе параллельные форки одновременно делают `TRUNCATE ... RESTART IDENTITY CASCADE` в одной БД `test_reinar_main`.
4. **Слепая зона на декорированные функции (`mutmut/mutation/file_mutation.py`):** `mutmut 3.7.0` пропускает все функции с декораторами, кроме одиночных `@staticmethod` / `@classmethod`. Поэтому `@field_validator` + `@classmethod` (`node_commander_schema.py`, `admins_schema.py`) и роуты `@router.*` дают **0 мутантов**; вынесение логики в хелпер уровня модуля (как в `node_schema.py`) снимает ограничение.
5. **Слепая зона на SQL внутри строк:** `mutmut` не парсит SQL — меняет всю строку целиком (`XX...XX` → синтаксическая ошибка) или регистр (`SELECT` → `select`, эквивалентный мутант). `mutmut` проверяет Python-обвязку вокруг SQL (`limit`/`offset`, параметры, ключи `rec['id']`), но **не** проверяет условия внутри `WHERE`/`JOIN`/`json_build_object`.
6. **Ориентиры скорости и применимости:** чистые unit-модули с `--noconftest` — **2–5 с на 40–270 мутантов** (окупается отлично, в т.ч. для `node_client/`, `sub/`, `arq_worker/`, `bot/`); интеграционные модули с БД при `--max-children 1` — **~2–4 с на мутант** (2–8 мин на модуль); гонять на `web/api/*.py` смысла нет.
7. Полный отчёт пилота: `.claude/artifacts/report-pilot-mutation-audit-web-2026-12-24.md`.
