# frontend/CLAUDE.md

Правила фронтенда. Общайся и пиши комментарии в коде на **русском**. Интерфейс по умолчанию — **English (`en`)**.

## Стек

- **Core**: React 19, TypeScript (`strict`, `noUncheckedIndexedAccess`), Vite (статический SPA, выход `dist/index.html` + `/assets/*` за Caddy `try_files {path} {path}/ /index.html`).
- **UI и стили**: Tailwind CSS v4 (`@theme`), `shadcn/ui` (Radix / Base UI), `lucide-react` (иконки), `sonner` (тосты `richColors`).
- **Роутинг**: React Router v7 (SPA mode). Делай ленивый code-splitting страниц (`React.lazy` + `Suspense`), особенно с CodeMirror 6. Держи бандл `<500 kB`.
- **Данные и таблицы**: TanStack Query v5, TanStack Table v8, React Hook Form + Zod.
- **API-контракт**: `openapi-typescript` + `openapi-fetch`. Генерируй типы в `src/api/schema.d.ts` из OpenAPI-схемы бэкенда (`./run.py frontend gen-api` или `pnpm run gen:api`).
- **Редакторы кода**: CodeMirror 6 (конфиги, скрипты, JSON, подсветка `{{placeholder}}`).
- **Локализация**: `i18next` + `react-i18next`, словарь `src/locales/en.json`, типизация ключей (`CustomTypeOptions`).

## Архитектура и границы слоёв

```text
src/
  api/          # типизированный клиент openapi-fetch, schema.d.ts (не править руками), query/mutation хуки
  components/
    ui/         # примитивы shadcn/ui — без импортов из api/ и features/
    common/     # общие ops-компоненты (DataTable, ConfirmDialog, CopyButton, StatusBadge, EmptyState, ErrorState, PageHeader)
  features/     # доменные модули (nodes/, templates/, users/, ...) — не импортируют внутренности друг друга
  i18n/         # инициализация i18next и типизация ключей
  locales/      # JSON-словари (en.json)
  pages/        # маршруты-композиции (подключать через React.lazy)
  styles/       # tokens.css (дизайн-токены dark/light), globals.css
```

- Не вызывай `fetch` в компонентах. Используй типизированный клиент в `src/api/` через TanStack Query.
- Не дублируй серверный бизнес-стейт в `useState` / `useEffect`. Источник правды — TanStack Query. Минимизируй `useEffect`, предпочитай производный стейт, коллбеки мутаций и `form.reset`.
- Ограничь `.tsx` до `~250` строк. Разбивай крупные редакторы, таблицы и drawer'ы на подкомпоненты.
- Используй примитивы `shadcn/ui` (`Select`, `Tooltip`, `Sheet`, `Dialog`, `AlertDialog`, `Switch`, `Badge`). Не пиши нативные `<select>`, HTML `title` и монолитный CSS поверх Tailwind.

## Дизайн-система и UX-правила

- **Правило 60-30-10**: отведи 90% интерфейса нейтральным поверхностям, до 10% — малиновому акценту (`#e3203a`, hover `#d4445c`, muted `#774951`, tint `#ffeded` / `rgba(227,32,58,0.14)`).
- **Тема по умолчанию — тёмная** (`#0d0d10` canvas, `#141418` surface/sidebar, `#1c1c22` elevated, `#27272f` borders, `#f3f3f5` текст). Добавь переключатель на светлую (`#f8f8f9` canvas, `#ffffff` cards, `#e4e4e8` borders).
- Не задавай произвольные hex-цвета в JSX/Tailwind. Используй только семантические токены (`bg-canvas`, `bg-surface`, `text-primary`, `border-subtle`, `brand-primary` и т.д.).
- **Семантика статусов отдельно от бренда**: показывай зелёный (`online`), янтарный (`warning`/`pending`) и системный красный (`error`/`destructive`) с иконкой и подписью. Критические ошибки (`500`, `409`, сбой сохранения) показывай только красным.
- **Шрифты и масштаб**: используй `Inter` для UI (`tabular-nums` для таблиц, IP, портов, ID, метрик; основной текст `14px`, таблицы `13–14px`, мета `12px`, исключи `10–11px`) и `IBM Plex Mono` для кода, конфигов, логов и `{{placeholders}}`. **Не используй `JetBrains Mono`.**
- **Сайдбар**: делай компактным (`~220px` / `56–64px`) и нейтральным (`--bg-surface`). Активный пункт выделяй полоской слева `--brand-primary` и подложкой `--brand-tint`. Кнопку сворачивания ставь **снизу**. Показывай мгновенный Radix `Tooltip` только в свёрнутом состоянии.
- **Правый drawer деталей**: задай ширину (`560–640px`, `max-w-xl`), оставляй **липкую (`sticky`) шапку** родительской сущности при прокрутке. Показывай параметры читаемыми карточками или мини-таблицами с иконками. Избегай мелких чипов.
- **Редакторы и формы**: держи **липкую (`sticky`) панель действий** видимой при прокрутке (`Save`, `Reset`, `Duplicate` + заметный бейдж `Unsaved changes`). Затемняй read-only системные блоки серым. Запрашивай подтверждение при уходе с правками. Ошибки сохранения и `409` показывай красным алертом и inline-подсветкой поля или блока под кнопками.
- **Без `backdrop-blur` на оверлеях и sticky-барах**: в `DialogOverlay`, `AlertDialogOverlay`, `SheetOverlay` и липких шапках используй чистое полупрозрачное затемнение (`bg-black/65`) или непрозрачный `bg-surface` — полноэкранный `backdrop-blur` вызывает тяжёлую перерисовку композитора Chromium (фризы выделения текста, ховера и скролла на 1440p/WSLg).
- **Кнопка Copy и тосты**: при копировании показывай зелёную галочку и меняй текст. Показывай компактные цветные тосты `sonner` (`richColors`, правый нижний угол).
- Поддерживай `1440×900` и `1280×800` без горизонтального скролла страницы.
- Дай каждому асинхронному блоку 4 состояния: `loading` (скелетон), `empty`, `error` (причина + `Retry`), `data`. Подтверждай разрушительные действия диалогом с именем или числом объектов.

## Локализация (i18n)

- Выводи все видимые тексты (заголовки, кнопки, колонки, плейсхолдеры, тултипы, тосты, валидацию) только через `t("domain.section.key")` из `src/locales/en.json`.
- Не пиши сырые текстовые литералы в JSX, кроме технических значений вроде IP, портов, кодов протоколов.
- При добавлении ключа в `src/locales/en.json` TypeScript проверяет его наличие в вызовах `t(...)`.
- **Не читай `src/locales/en.json` целиком заранее** (900+ строк висят в контексте): ищи нужный неймспейс через `grep` непосредственно перед добавлением ключей.

## Команды

```bash
pnpm run dev           # dev-сервер Vite
pnpm run build         # production-сборка (tsc + vite build)
pnpm run typecheck     # tsc --noEmit
pnpm run lint          # biome check .
pnpm run knip          # поиск мёртвых файлов/экспортов/зависимостей
pnpm run madge         # поиск циклических импортов
pnpm run test          # Vitest (unit и компонентные тесты)
```

В монорепо ReinarPanel запускай команды и через `./run.py frontend <dev|build|test|typecheck|check|gen-api|api-inspect|verify-ui>`:
- `./run.py frontend api-inspect <фильтр>` — компактный просмотр маршрутов и схем из `frontend/openapi.json` (вместо чтения 5500-строчного `schema.d.ts` кусками).
- `./run.py frontend test` — автоматически передаёт `--reporter=dot` и убирает рекламный баннер `i18next Locize` при не-TTY запуске (полный лог в `.claude/logs/vitest-frontend.log`).
- `./run.py frontend verify-ui --routes /,/nodes` — пакетный Playwright-обход экранов (`1280×800`, `1440×900`, `dark`/`light`, console/network/API-запросы/DOM-переполнения, скриншоты в `/tmp/playwright-mcp/`).

## Автоматические проверки (хуки)

Не запускай линтеры вручную после каждой правки. Работают хуки `devharness`:

- **запись `.ts/.tsx/.js/.jsx/.css` (Edit/Write)**: Biome форматирует и чинит безопасные ошибки. Остальные сообщает сразу, unused-импорты и переменные — на Stop.
- **правка через Bash**: Biome сообщает те же ошибки без автофикса. Правь через Edit/Write.
- **конец хода (Stop)**: `tsc --noEmit`, полный Biome по диффу, `knip`, `madge` (циклы), `semgrep` (`typescript` + `react`).

Правила экономии ходов с хуками и статикой:
- **Двухступенчатый чек**: перед полным прогоном сначала запускай быстрый preflight `pnpm run typecheck && pnpm run knip`, и только после зелёного preflight — `lint`, `madge`, `test`, `build`.
- **Biome `PostToolUse`**: добавляй импорт и его использование строго в **одном** `edit_file` (иначе Biome сразу удалит «неиспользуемый» импорт). После удаления кода не вызывай второй `edit_file` для чистки освободившихся импортов — Biome уже удалил их.
- Не ставь `export` на внутренние типы/хелперы, не используемые вне модуля (их ловит `knip`).
- Чини только относящееся к задаче; используй `any`, `@ts-ignore`, `@ts-expect-error`, `biome-ignore`, `nosemgrep` только с конкретной причиной в том же комментарии.

## MCP-инструменты и проверка в браузере

- **Пакетная проверка (`verify-ui`) + Playwright MCP (`playwright`)**: для массового обхода маршрутов, тем, viewport'ов и проверки layout-регрессий используй `./run.py frontend verify-ui` (скриншоты сохраняются в `/tmp/playwright-mcp/`). Playwright MCP применяй точечно для сложных интерактивных сценариев (формы, модалки, сохранение).
- **Визуальный осмотр скриншотов**: открывай PNG с `MediaResolution: "medium"` (`high` — только для разбора конкретного дефекта) либо делегируй осмотр субагенту с чистым контекстом, чтобы не раздувать основной контекст.
- На большом контексте не выноси одиночные служебные вызовы (`browser_close`, `update_steps`) в отдельный ход — объединяй их с последним рабочим действием.
- **Context7 MCP (`context7`)**: сверяй актуальный API Tailwind v4, React 19, TanStack Query/Table v8, React Router v7, CodeMirror 6.
- **shadcn MCP (`shadcn`)**: подбирай и добавляй компоненты реестра. Не изобретай примитивы вручную.
- В конце фронтенд-задачи запускай чеклист `frontend-verify`.

## Как писать тесты

- **Vitest + Testing Library** — тестируй чистую логику (парсер плейсхолдеров, пагинацию, валидацию форм, маппинг ошибок API) и критичное поведение компонентов.
- Перед тестом назови ловимую поломку. Задавай ожидаемое значение независимым литералом.
- Тестируй пользовательское поведение (`getByRole`, `getByLabelText`). Не проверяй детали реализации и CSS-классы.
- Мокай только границу сети (MSW / mock API). Не мокай внутренние хуки.

## Mandatory (SYSTEM CONSTRAINTS)

- Если MCP для проверки фронтенда недоступны, попроси владельца исправить это: проанализируй причину. Самостоятельно исправлять допускается только после оповещения пользователя и его одобрения на фикс