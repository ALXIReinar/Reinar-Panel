# Git worktree для параллельной работы

Локальный скрипт [`devharness/worktree.py`](../devharness/worktree.py) готовит связанный worktree для Codex CLI и тестов `web` в WSL. Скрипт входит в локальный harness. Git игнорирует `devharness/`, поэтому запускать подготовку нужно из checkout, где harness уже установлен.

## Создать worktree

Выполни из корня исходного checkout. Для каждого worktree выбери уникальное имя стека и два свободных порта. В примере используются `15438` и `16388`.

```bash
worktree_dir=../ReinarPanel-backlog-1
git worktree add -b backlog/task-1 "$worktree_dir" HEAD
/usr/bin/python3 -m devharness.worktree prepare "$worktree_dir" backlog_1 \
  --pg-port 15438 --redis-port 16388
cd "$worktree_dir"
```

`git worktree add` берёт указанный коммит. `prepare` копирует локальный harness, правила и навыки Codex/Antigravity (`.agents/skills`, `.claude/skills`), генерирует проектные хуки и ссылается на Python-окружение исходного checkout. Скрипт берёт тестовый Compose-файл из рабочего дерева исходного checkout. Для параллельного запуска в нём должны быть удалены фиксированные `container_name`.

## Обновить харнесс в существующем worktree

После доработки `devharness/`, `run.py`, скиллов или правил в основном checkout синхронизируй существующий worktree без сброса БД, секретов и кода ветки:

```bash
/usr/bin/python3 -m devharness.worktree sync ../ReinarPanel-fe-web
# С копированием обновлённого frontend/CLAUDE.md:
/usr/bin/python3 -m devharness.worktree sync ../ReinarPanel-fe-web --with-frontend-claude
```

## Запустить стек и тесты

Запусти стек и тесты из корня нового worktree.

```bash
./run.py env up
./run.py env init
./run.py env status           # PG, Redis, Alembic, шаблоны + статус Web/Sub API, Mock node и Vite dev
./run.py web tests -q
./run.py sub tests -q
./run.py arq_worker tests -q
./run.py node_client tests -q --protocol '*'
```

Для фронтенд-worktree также доступны:

```bash
./run.py env dev-api up --service web
./run.py frontend api-inspect <фильтр>     # компактный просмотр схем из frontend/openapi.json
./run.py frontend test                     # компактный вывод Vitest (--reporter=dot, без баннера Locize)
./run.py frontend verify-ui --routes /,/nodes  # пакетная Playwright-проверка (скриншоты в /tmp/playwright-mcp/)
```

`prepare` создаёт единый `.claude/test-stack.env` для всех сервисов worktree с отдельными портами и томами (`reinar_test_wt_<name>`). `./run.py env up` поднимает PostgreSQL и Redis, `./run.py env init` накатывает миграции и `seed_data.json`, а `./run.py <сервис> tests` и MCP `test-postgresql` автоматически подключаются к этой БД. Окружение Python общее, поэтому изменения зависимостей требуют отдельной `.venv`.

## Открыть Codex и проверить БД

```bash
codex mcp list
codex
```

Если Codex покажет запрос доверия к каталогу, подтверди его. Из PostgreSQL MCP проект добавляет только `test-postgresql`. Запрос `SELECT current_database();` через этот инструмент должен вернуть `test_reinar_wt_backlog_1`. Одинаковое имя `test-postgresql` в другом checkout может указывать на другую БД. После проверки выполни `ROLLBACK` через тот же MCP, чтобы закрыть транзакцию.

## Открыть Antigravity CLI (`agy`)

`prepare` также генерирует локальный плагин `.agents/plugins/rp/` с хуками `devharness.agy_hook`, правилом `rules/AGENTS.md` и единственным MCP-сервером `test-postgresql`, привязанным к тестовой БД этого worktree.

```bash
cd "$worktree_dir"
agy plugin validate .agents/plugins/rp --strict
agy
```

Как и в Codex, после проверочного `SELECT current_database();` через `test-postgresql` выполни `ROLLBACK`.

Для уже подготовленного пилота используй `codex -C /tmp/reinarpanel-worktree-pilot`. Его ветка — `worktree/pilot`, стек — `reinar_wt_pilot`, PostgreSQL и Redis слушают порты `15437` и `16387`.
