# Оператор: что нажимать и что это значит

Руководство для владельца, который не читает код: где смотреть статус, какие
«краны» есть и что делает каждый, что нужно завести руками, чем закончился
живой A/B и что делать утром. Техническая версия тех же фактов —
[`operations.md`](../operations/operations.md).

Названия вида `core / dispatch` — это workflow в GitHub Actions. Ручной запуск:
**Actions → нужный workflow → Run workflow**.

## 1. Что где смотреть

### Дневник `fah-core#15`

Первое место, где смотреть «что вообще происходит». Его заполняет `core / daily`
(cron 06:00 UTC; задержка GitHub на 1–2 часа здесь — норма, не инцидент):

- **Дневной дайджест** — очередь, активные задачи, провалы;
- **«Итоги дня»** — закрытые issue: что сделано / что упало (у упавших —
  первая строка из «## Harness: ошибка»);
- **«Живые проекты»** — live URL и последний прогон каждого target;
- **вердикты тестирующего юзера** (`done / continue / new_tasks`, маркер
  `<!-- test-user:verdict -->`) и **отчёт прав App** от `manage / app-permissions`.

### Проектный отчёт «Итог:»

`core/scripts/project_report.py` собирает по каждому target-репо последний
вердикт тест-юзера, слитые PR (PR → задача → merge sha), свежие коммиты main и
открытые/закрытые задачи. Суть — одной строкой **«Итог:»**: сколько PR слито,
подтвердил ли тест-юзер, сколько задач в работе. С `--comment-issue N` отчёт
публикуется комментарием в дневник.

### Issue задач (`fah-core`)

Одна issue = одна задача; статус виден по меткам, в логи Actions лезть не нужно.
Описания лейблов — `core/scripts/bootstrap_labels.py`, таблица статусов и
переходов — в [`operations.md`](../operations/operations.md), раздел «Конечный
автомат labels и ручной retry»:

| Лейбл | Что значит |
|---|---|
| `harness:task` | в очереди, ждёт свободный dispatch |
| `harness:active` | взята в работу; второй агент не запустится |
| `harness:continue` | многошаговая задача, идёт следующая итерация (ветка `harness/issue-N-continue`) |
| `harness:failed` | пайплайн остановлен, **ничего не смерджено**; вернуть: `/harness retry` или добавить `harness:task` — явный retry снимает `failed` |
| `harness:blocked` | либо 2 ошибки подряд в задаче, либо стоп-гард stagnation (`STAGNATION_LIMIT=2`, `bb4bde8`, см. §6); лейблом task не обходится — нужен разбор и снятие лейбла / `core / resume` |
| `harness:backlog` | идея/находка, не в работе; автоматически продвигается в task по 1/день/проект |
| `harness:done` | закрыта после merge; финальный «## Harness: готово»: Сделано / Проверено / Осталось |
| `harness:dry-run` | эта issue всегда получает PR без merge; оператор или A/B-процесс маркирует issue |
| `harness:needs-approval` | fallback kernel PR: авто-контур недоступен, нужен ручной approve |
| `harness:needs-labels` | не failure: guard ждёт `allow-deps` / `allow-tests` |
| `harness:publish` | повтор publish для уже созданного PR; для continue-задачи используйте ручной `core / publish` с run_id |
| `target:<alias>` | какой проект (например `fain`, `core`); без лейбла/префикса target выбирает авто-triage по тексту задачи (CV144) — лейбл или `[alias]` в title это ручной override |
| `harness:project` | umbrella-родитель проекта (учредительное issue target'а); вне очереди — dispatch его не берёт как задачу. **Применено** 2026-12-12 (ниже) |

Прогресс внутри issue — один комментарий «Harness: что происходит»
(`<!-- harness-progress v1 -->`): этапы от «Issue в очереди» до «Итог», у каждого
состояние `pending / running / done / failed / skipped` и ссылки на runs и PR.
Heartbeat в этом комментарии (`heartbeat_at`) — сигнал жизни для
idle-watchdog (см. §2, `HARNESS_ACTIVE_IDLE_MINUTES`).

### Один родитель на target (sub-issues) — применено 2026-12-12

Статус: **миграция + авто-линковка применены** (2026-12-12; реализация в
`fah-core`, CV175):

- umbrella-родитель = учредительное issue target'а, поле `founding_issue` в
  `core/targets/<alias>.yml` (fain=#25, console=#48); родитель получает лейбл
  `harness:project` и **не dispatch'ится** как задача — он вне очереди;
- 9 существующих issue уже прилинкованы к umbrella: console
  #66/#68/#75/#77/#81/#91 → #48, fain #79/#85/#86 → #25. Линковка двойная:
  маркер `Родитель: <core_repo>#N` в body issue + native sub_issues API;
  родители получили лейбл `harness:project`;
- миграция проведена скриптом `scripts/migrate_project_parents.py` —
  **dry-run по умолчанию** (только печатает план «issue #N → родитель #M»),
  реальная линковка — по флагу `--apply`, опционально `--include-closed`;
- новые issue с `target:<alias>` линкуются к родителю автоматически —
  `attach_to_project_parent()` в `core / dispatch` после резолва target
  (`dadcce2`, CV175, 2026-12-12): native sub_issue (по id, не по номеру) +
  маркер `Родитель: <core_repo>#N` в body + лейбл `harness:project` на
  родителе. Идемпотентно: маркер в body → no-op без запросов; fail-soft —
  линковка не роняет dispatch. A/B-пары (`<!-- ab-pair:`) и сам родитель
  исключены. Guard в обоих queue-циклах: `harness:project` в лейблах →
  `continue`, umbrella никогда не dispatch'ится;
- `ensure_parent_alive` (`dadcce2`, CV80): закрытый родитель с открытыми
  детьми переоткрывается, `harness:done` с него снимается;
- хелперы `add_sub_issue` / `reopen_issue` — в `scripts/common.py`, лейбл
  `harness:project` — в `bootstrap_labels.py`;
- `scripts/migrate_project_parents.py` исправлен (`dadcce2`): порядок
  add_sub_issue → маркер (частичный сбой не теряет связь навсегда), relink
  при маркере без связи, `_full_issue` дочитывает GraphQL-issue, fail-soft
  по каждому issue и alias'у. Тесты: 20 (миграция) + 13 (dispatch),
  полный suite **1157 OK** (2026-12-12).

### PR и check runs (`fain` / `fah-core`)

PR живёт в target-репо, а не в `fah-core`. На вкладке PR смотрите diff и
checks:

- `harness/verify` — внутренняя проверка publish (guard/verify на патче);
- `external/verify` — внешняя проверка из `fah-verify` (`external / verify`).
  Для Node/Vite-профиля это `npm ci`, typecheck, unit tests, production build и
  trusted Playwright против `vite preview`; после deploy — `verify-live` по
  `live_url`. Проверки конкретного target задаются его `core/targets/<alias>.yml`.

Зелёный run сам по себе не всегда означает merge: при dry-run merge намеренно
пропущен, а при `harness:needs-labels` Actions job может быть зелёным. Итог
сверяйте с progress-комментарием и лейблами issue
([`operations.md`](../operations/operations.md)).

### Новый пользовательский проект: «создай репо» одной issue (#88, `6039d97`)

Новый пользовательский репо заводится одной issue в `fah-core` (или
`[slug]` / `target:<alias>` в title). Дальше цепочка автоматическая:
triage `create_repo` (гейты: `HARNESS_AUTOCREATE_REPOS=1` + дневной кап
`HARNESS_AUTOCREATE_DAILY`) → доверенный `manage / repo-new` создаёт репо →
**авто-регистрация target**: workflow `core / target-register` открывает PR с
манифестом `core/targets/<alias>.yml` (минимальный: `mode: app`,
`auto_labels: [allow-tests]`, `require_external_verify: true`) и ставит repo
variable-мост `HARNESS_TARGET_<ALIAS>` (JSON того же манифеста; дефисы → `_`,
верхний регистр). Оператору **не нужно** руками заводить
`core/targets/<alias>.yml`: `load_target` читает файл первым, переменную —
только если файла ещё нет (файл приоритетнее моста). PR с манифестом
**registration-only** и не закрывает issue создания репо: независимый
`verify / meta-review` проверяет именно скоуп манифеста, затем `manage /
kernel-merge` сливает после native `test` и строгого guard
(ветка `harness/target-register/<alias>` + ровно один
`targets/<alias>.yml`). Обычные kernel PR по-прежнему требуют оба статуса
`harness/verify` + `external/verify` — target-register-исключение их не
ослабляет. После merge мост можно удалить (Settings → Variables →
`HARNESS_TARGET_<ALIAS>` → Delete). Если target-репо ещё создаётся (404),
issue откладывается (`deferred`), а не падает — следующий dispatch подхватит.
Повторный repo-new идемпотентен: `_reconcile_first_issue` оставляет старший
bootstrap, младшие дубли закрывает; `core / issues-cleanup` также закрывает
точные дубли (title+body, НЕ A/B-пары) и завершает issue «Создать репо…»
после появления живого bootstrap. Живой факт 2026-12-12: #179 закрыт как
дубль #178; #166/#169/#170 завершены; target-register PR #171/#173/#174
смержены trusted-контуром.

Имя репо — **произвольное** (`a44d376`, CV174, 2026-12-12; решение владельца:
префикс `harness-` не навязывать): `build_repo_name("oauth-worker")` →
`oauth-worker`, `fah-xyz`/`harness-xyz` — как есть; `extract_create_repo_name`
достаёт и голый slug после фразы «создай репо …». Гейты прежние
(`HARNESS_AUTOCREATE_REPOS=1` + дневной кап `HARNESS_AUTOCREATE_DAILY`),
валидация `AUTO_SLUG_RE` сохранена. Живой факт: #166 (`oauth-worker`) —
triage create_repo отработал штатно.

## 2. Краны управления

Где менять: GitHub → репо `fah-core` → **Settings → Secrets and variables →
Actions → Variables** (если ниже не сказано иное).

| Переменная | Что делает | Как выключить / вернуть обычный режим |
|---|---|---|
| `HARNESS_PAUSED=true` | dispatch не берёт задачи: `core/scripts/dispatch.py` выходит с `HARNESS_PAUSED=true, skip`, задачи остаются в очереди. Харнес сам ставит паузу на 3-й ошибке в той же issue | `core / resume` или вручную `false`; предупреждение о resume — ниже |
| `HARNESS_DRY_RUN=true` | dry-run только для A/B issue (маркер `<!-- ab-pair:` в body); обычная задача при переменной=true идёт LIVE (merge) — батч не ломает обычный PR (#66: dry-run per-issue `1adfd71` снял конфликт — publish resume, runs success 11:36, PR#7 на merge) | вручную `false`; `core / resume` тоже сбрасывает эту переменную |
| `HARNESS_DRY_RUN_ALL=true` | глобальный dry-run для всех issue; это режим phase 0. `core / resume` **не** сбрасывает эту переменную | вручную `false` сразу после проверки phase 0 |
| лейбл `harness:dry-run` | всегда dry-run для конкретной issue, независимо от repo variables | снять лейбл и повторить publish при осознанном решении о merge |
| `HARNESS_META_EDIT_PAUSE=true` | **Задаётся не в fah-core**, а в `fah-manage-settings`; merger дополнительно читает её в `fah-work`. Значение `true` в любом месте запрещает `manage / harness-edit-merge` слить PR мета-редактора | снять `true` во всех заданных местах. Не задана = не на паузе; ошибка чтения или значение кроме `true`/`false` = merge запрещён (fail-closed) |
| `WATCHDOG_MINUTES` (число) | резервный watchdog (hard limit): если `harness:active` завис и notify потерян, после N минут снимаются active/task/continue и ставится `harness:failed` (`core/scripts/dispatch.py`). С `7283d41` — только резерв: основной сброс зависшего active делает idle-watchdog по heartbeat, см. `HARNESS_ACTIVE_IDLE_MINUTES` ниже | default **450**; обычно менять не нужно. Удаление переменной возвращает default в `core/.github/workflows/dispatch.yml` |
| `HARNESS_ACTIVE_IDLE_MINUTES` (число) | idle-watchdog (`7283d41`): у `harness:active` нет свежего heartbeat в progress-комментарии (`heartbeat_at`) дольше N минут → снимаются active/task/continue, ставится `harness:failed`, слот освобождается. Вернуть issue после сброса — `/harness retry` (или лейбл `harness:task`) | default **90** (запас на длинные модельные вызовы, выбросы до 90 мин по CV108); некорректное или неположительное значение → default. Оговорка: health heartbeat может освежать метку и маскировать зомби-агента — настоящий `last_activity` из run_chain в работе |
| `HARNESS_PROBE_BUDGET` (число) | максимум probe-прогонов (`playbook`/`retrieved`) на пакет A/B; сейчас заведено **50** (2026-12-06). `core/scripts/probe_budget.py`: превышение = exit 1, новые пробы не запускать | это гейт отчёта, **сам dispatch он не останавливает**. Нет переменной и `--budget`, нет доступа или значение не число = exit 2 (fail-closed) |

**`core / resume` — не точечная кнопка одной issue.** Он ставит
`HARNESS_PAUSED=false`, `HARNESS_DRY_RUN=false`, `HARNESS_FAILURES=0`, сбрасывает
per-issue failures и возвращает в очередь все открытые `failed` / `blocked` /
`dry-run` (`core/scripts/resume.py`). Для повтора одного failed обычно достаточно
`/harness retry` в этой issue. После A/B-батча проверьте вручную: Settings →
Variables — `HARNESS_DRY_RUN=false` (core), `HERMES_DISABLED_ROUTES=none`
(work; восстановление в `finally`, но проверять). `core / resume` не меняет
`HARNESS_DRY_RUN_ALL`: глобальный dry-run снимайте явно. Для принудительного
merge — `FORCE_MERGE`.

Для справки: `HARNESS_FAILURES` — агрегат ошибок с последнего `core / resume`,
нужен только для health; решение о блокировке принимает per-issue счётчик в
state-комментарии.

## 3. Секреты и права, которые заводит оператор

### Harness²: ревьюер и merger мета-правок

До живого прогона мета-редактора нужны три настройки. Всё fail-closed: без них
merge не пройдёт, а не пройдёт «тихо». **Обновление 2026-12-08:** секреты
`REVIEW_API_KEY` и `REVIEWER_APP_ID` заводить не нужно — workflow имеют
fallback на org secrets: `REVIEW_API_KEY` ← `NVIDIA_API_KEY` (org secret,
selected: fah-work + fah-verify), `REVIEWER_APP_ID` ← `APP_ID`
(основной бот, org secret). Отдельные секреты при необходимости
перекрывают fallback.

1. **`NVIDIA_API_KEY` как org secret (selected: fah-work + fah-verify +
   fah-core)** —
   ключ модели независимого ревьюера (`verify / meta-review`; модель по
   умолчанию `moonshotai/kimi-k3.1-pro`, override — переменная `REVIEW_MODEL`).
   Тот же org secret нужен и **fah-core** — для LLM-triage target/лейблов в
   `core / dispatch` (env добавлен в workflow, коммит `4a1765a`): если secret
   выбран как «selected repositories», `fah-core` обязан быть в списке.
   Без ключа triage fail-soft → clarify-вопрос оператору, очередь не падает.
   Нет ключа → check run `meta-review` = failure с «reviewer unavailable»,
   merger не сливает (`verify/README.md`). **2026-12-08: kimi отвечает пусто
   (живой факт — verdict «unavailable: NVIDIA API returned an empty answer»);
   у ревьюера нет fallback-цепочки, поэтому `REVIEW_MODEL` выставлен
   `minimaxai/minimax-m3.1-flash`** (fah-verify + fah-manage-settings).
    **2026-12-11: `REVIEW_MODEL=z-ai/glm-5.3-flash`** (fah-verify +
    fah-manage-settings) — minimax на kernel PR `fah-core#59` дважды дал unavailable
    (finish_reason=length при max_tokens 8192, затем read timeout при 16384);
    max_tokens в `meta_review` поднят до 16384 (verify@`1148016`).
2. **`REVIEWER_APP_ID`** — необязательный секрет в `fah-manage-settings`: числовой
   ID GitHub App ревьюера; по умолчанию берётся из org `APP_ID` (основной
   бот). Merger аутентифицирует вердикт по App id и отклоняет чужие check
   runs; ID должен отличаться от `MANAGE_APP_ID`
   (`fah-manage-settings/.github/workflows/harness-edit-merge.yml`).
3. **`HARNESS_OPERATOR`** — переменная репозитория `fah-manage-settings` или org;
   значение — GitHub-логин владельца (в публичных доках конкретный логин не
   публикуется). **Права основного бота
   `free-autonomy-harness-bot`** (выданы 2026-12-08, установлен на все репо):
   metadata read; **actions, actions variables, checks, code, commit
   statuses, issues, pull requests, workflows — read & write**. Без
   `Checks: write` шаг создания токена ревьюера падает с «The level of
   access for permissions requested are not granted to this installation»
   (живой факт 2026-12-08, run `48052221458` — checks был read, поднят до
   write). Выдача прав — только UI GitHub.
   **Значение `HARNESS_OPERATOR` — учётная запись GitHub, доступная этому
   репозиторию**: ваш логин GitHub. Actor-гейт
   `manage / harness-edit-merge` разрешает ручной запуск только этому логину;
   не задана или не совпала — красный шаг без merge.

- **Параллельные слоты ключей** — функционал уже есть (CV136): variable `HARNESS_KEY_SLOTS=N` в core/work + секреты `NVIDIA_API_KEY_1..N`, слот = `issue % N` (0 → N); по умолчанию 1 — без дополнительных нумерованных ключей параллелизма нет.

Плюс **права Admin App**: `Pull requests: write` + `Checks: write`. Они записаны
в `fah-manage-settings/bootstrap/app-manifest.yml`, выдаются только в UI GitHub
руками. `Checks: read` недостаточно: живой run `47694129282` показал, что токен
с таким правом не выдавался.

Проверка прав: `manage / app-permissions` (cron 05:17 UTC + ручной запуск) снимает
факт через JWT установки и практические пробы, сравнивает с `app-manifest.yml` и
пишет отчёт в дневник `fah-core#15`. Если в отчёте «не хватает прав» — выдать
право в UI один раз. Эта проверка смотрит права Admin App; наличие
`REVIEW_API_KEY`, `REVIEWER_APP_ID` и `HARNESS_OPERATOR` отдельно проверяют
fail-closed шаги ревьюера и merger'а.

### Fain

Для `fain` **обязательных секретов нет**: RSS → JSON работает без них,
`GITHUB_TOKEN` выдаёт GitHub автоматически. Опционально в репо `fain`:
**`TELEGRAM_BOT_TOKEN`** + **`TELEGRAM_CHAT_ID`** — публикация ленты в канал (CV146),
и **`NVIDIA_API_KEY`** — ИИ-анализ новостей в Telegram-посте (CV148:
`news-update.yml` читает `secrets.NVIDIA_API_KEY`; без ключа fail-soft — пост уходит
без секции 🤖, живой анализ ждёт заводки секрета).

### Influencer

Leaf-проект `influencer` (репо `free-autonomy-harness/influencer`) — Telegram
FAH-инфлюенсер: 3 поста/день плюс ответы на replies в канале. Это отдельный
пользовательский проект, **не** `fah-connection` и **не** fain. Репо создано
через `manage / repo-new` 2026-12-11 (issue харнеса #84);
target-манифест в core добавляет Inkling — **in-flight, merge не утверждать**.

Ручные шаги владельца:
- завести в репо `influencer` секреты **`TELEGRAM_BOT_TOKEN`** и
  **`TELEGRAM_CHAT_ID`** (названия как в fain);
- добавить бота админом канала Telegram.

Правило: не трогать fain и существующий fain TG-канал; секреты только через
env/secrets репозитория; модуль `influencer` отключается независимо от
остального.

Статус: **не сделано / в работе** — в `influencer` ещё нет кода, секреты
владельца не заведены.

## 4. Живой A/B P1.3

Как устроен (живой факт 2026-12-06/07, CV108):

- 3 пары held-out issue **18–23** в `fah-core` (18/19 `truncate`, 20/21
  `formatDuration`, 22/23 `useDebouncedValue`); тела внутри пары идентичны,
  маркер `<!-- ab-pair:pairN -->`;
- каждая пара прогонялась в режимах `baseline` и `retrieved` с одного base SHA
  `fa49ca0` через `work / agent` (input `memory_mode=...`);
- dry-run: `HARNESS_DRY_RUN=true` + `HARNESS_PAUSED=true`; пары — A/B-issues с маркером `<!-- ab-pair:pairN -->`, merge запрещён; все 6
  прогонов success, созданы PR `sandbox#17–#22` без merge.

Числа `core/scripts/ab_report.py` (отчёт `.harness-state/ab_live/ab_report.md`,
артефакты там же, вне git):

- avg wall-time: **baseline 964.6 с vs retrieved 910.4 с** (по 3 прогонам);
- attempts: **1.33 / 1.33**; cost 0.0 (бесплатный ключ); retrieved получал 2
  урока в промпт; baseline-промпты внутри пар побайтово идентичны.

**Вердикт владельца от 2026-12-07 (P1.4): память и уроки оставляем и улучшаем;
retrieved по умолчанию НЕ включаем до ≥10 пар.** Retrieved здесь быстрее примерно
на 6%, но выборка маленькая, attempts одинаковые, а качество merge/verify в
dry-run не измерялось. Уроки, shadow-отчёты и retrieval продолжают работать;
следующий шаг — расширенный A/B. Этот вердикт зафиксирован в публичном
реестре возможностей (CV108) и журнале A/B.

Как включить для **одного ручного прогона**: `work / agent` →
`memory_mode=retrieved`; шаг Build prompt сам экспортирует
`HARNESS_MEMORY_ENABLED=true`. Обычный режим и откат для ручного прогона —
`memory_mode=shadow` (default): `HARNESS_MEMORY_ENABLED=false`, prompt не
меняется (`work/.github/workflows/agent.yml`).

Для **обычной очереди** сейчас ничего не включать. Включение retrieved по
умолчанию — отдельный шаг на пути запуска `work / agent`, rollback — вернуть
`HARNESS_MEMORY_ENABLED=false`; так записан P1.4. Это env на пути запуска, **не
repo variable `fah-core`**: добавление одноимённой переменной в Settings core
этот режим не переключает.

Dry-run PR сами по себе не доказывают качество merge: смотрите diff и check runs.
Порядок dry-run за issue: лейбл `harness:dry-run` → всегда dry-run;
`HARNESS_DRY_RUN_ALL=true` → все dry-run; `HARNESS_DRY_RUN=true` → только
A/B-issues (`<!-- ab-pair:` в body), обычные задачи live (merge).
Осознанный merge конкретного PR — `core / publish` с `force_merge=true`.
`core / resume` сам PR не мержит: он снимает `harness:dry-run` с возвращённых
issue, сбрасывает `HARNESS_DRY_RUN=false` и возвращает задачи в очередь;
`HARNESS_DRY_RUN_ALL` он не меняет (см. предупреждение в разделе 2).

## 5. A/B памяти (P1.4)

Расширенный A/B памяти: сравнение режимов `baseline` (без уроков) и `retrieved`
с уроками в промпте на одних и тех же задачах реальных проектов (`fain`). Один
батч — последовательные пары baseline → publish dry-run → retrieved → publish
dry-run, каждая пара — одна задача, два issue с маркером `<!-- ab-pair:pairN -->`
и общим `base_sha` (текущий main целевого репо на старте пары).

### `core / ab-batch` — запуск батча

Ручной безопасный запуск workflow `core / ab-batch` (только `workflow_dispatch`,
обязательный `confirm=run-ab` — защита от случайного старта до checkout/токенов).
Входы:

| Input | Что делает |
|---|---|
| `pairs_file` | YAML/JSON манифест со списком пар (см. `scripts/ab_batch.yml`); по умолчанию `scripts/ab_batch.yml` |
| `pairs` override | строка `pair11=46:47,pair12=70:71` — перебивает `pairs` из манифеста; несовместим с `create_issues=true` (fail-fast в валидации) |
| `model_route` | маршрут модели для pin, напр. `glm-5.3-flash-nvidia` |
| `target` | alias целевого проекта (по умолчанию `fain`) |
| `max_pairs` | максимум пар за один запуск (`--max-pairs`) |
| `dry_run` | `HARNESS_DRY_RUN=true` на время батча; merge запрещён для A/B issue пары, обычные задачи остаются live; `--no-dry-run` выключает; по умолчанию включён |
| `create_issues=true` | для `new_pairs`: ищет `<!-- ab-pair:pairN -->`, переиспользует/переоткрывает issue, не ставит `harness:task`, не дублирует; несовместимо с `pairs` override |
| `max_new_pairs` (`--max-new-pairs N`) | потолок числа пар, **создаваемых** через `create_issues=true` за один запуск (`580e2fe`, 2026-12-12); без него создаются все `new_pairs` манифеста. Инцидент 12-12: create-issues создал сразу все pair17–53, лишние закрыты (62 + 12 issue) |
| `slot_wait_seconds` | сколько ждать свободный слот при `harness:active` (0 = сразу `slot_busy`). Ожидание идёт **отдельным шагом workflow до выдачи App-токена** (`ab_batch.py --wait-only` на `GITHUB_TOKEN`, `issues: read`; exit 0 = свободен, 3 = занят) — TTL App-токена (1 ч) на ожидание не тратится; `> 2700` (45 мин) → warning в логе и `report.warnings` |
| `confirm=run-ab` | обязательный флаг подтверждения запуска |

### 1 ключ = 1 слот

A/B запускает агентов напрямую, минуя dispatch-слоты. Перед батчем проверяется
очередь: если есть активные `harness:active` (обычная задача), слот занят —
батч не стартует со статусом `slot_busy` и **переменные не изменяются**. Это
подтверждено живым негативным прогоном run `48828345405`: слот занят, батч
остановился до `save_and_set_variables`, `HARNESS_DRY_RUN` и
`HERMES_DISABLED_ROUTES` остались без изменений.

С `slot_wait_seconds>0` батч не падает сразу, а ждёт освобождения основной
очереди до истечения тайм-аута; по истечении — `slot_busy` и остановка.

С `5f5ad91` (TTL-фикс, 2026-12-12) порядок шагов в `core / ab-batch` такой:

1. **Wait for free slot** — отдельный шаг **до** App-токена и без него, на
   `GITHUB_TOKEN` (`permissions: issues: read`): `ab_batch.py --wait-only`
   (exit 0 = слот свободен, 3 = занят после ожидания). App-токен на время
   ожидания не выпускается.
2. **App token** — выпускается после ожидания и покрывает только активную
   фазу (preflight → set variables → dispatch/poll → restore); его TTL 1 ч
   не съедается ожиданием слота (до фикса — инцидент 12-11, run `48832128829`:
   preflight/poll/restore падали с 401, час ожидания съедал токен).
3. **401 во время poll/restore** — теперь явная ошибка «GitHub token expired
   (TTL 1h) — перемотка слот-ожидания в отдельный шаг»; restore переменных
   при 401 повторяет попытку свежим клиентом из env, при неудаче пишет
   warning в `ab_batch_report.json` вместо тихого падения.

С `1872a24` (2026-12-12) A/B-агент тоже занимает слот: retrieved-агент
ставит `harness:active` на issue на время agent-фазы и снимает после
завершения run — обычная очередь dispatch видит занятый слот и не запускает
параллельную задачу (1 ключ = 1 слот; инцидент #47/#68 — параллельный
запуск консольных/fain-задач с A/B-агентом). Регресс тестов после фикса
закрыт `eadc884` (фикстура `FakeGitHub` терпит неизвестный issue; живой
регресс `ImportError: AB_PAIR_MARK` при разъезде коммитов — тоже закрыт,
dispatch run `48978835398` success).

### После батча: проверьте восстановление переменных

Батч сохраняет `HARNESS_DRY_RUN` (в core) и `HERMES_DISABLED_ROUTES` (в work)
перед стартом и восстанавливает в `finally` — включая `delete_variable`, если
переменной не было. После любого завершения батча (успех или падение) проверьте
руками: Settings → Secrets and variables → Actions → Variables — в
`fah-core` `HARNESS_DRY_RUN=false`, в `fah-work` `HERMES_DISABLED_ROUTES`
вернулась к прежнему значению (`none` или переменная удалена). Если в отчёте
warning про restore или батч упал с 401 — восстановите значения вручную
(инцидент 12-11, run `48832128829`: restore упал с 401, переменные
восстанавливали руками; с `5f5ad91` сценарий прикрыт — ожидание вне
App-токена + retry свежим клиентом).

### baseline/retrieved — одна задача, одна модель, последовательно

- каждая пара — одна задача, два issue (baseline + retrieved) с идентичными
  телами и одним `base_sha` (общий для обоих режимов);
- pin одной модели на пару — `HERMES_DISABLED_ROUTES` в `fah-work`
  выставляется в «все маршруты, кроме `model_route`»;
- `HARNESS_DRY_RUN=true` в `fah-core` на время батча: publish создаёт PR
  без merge только для A/B-issues (`<!-- ab-pair:`); обычные задачи live
  (merge).
- обе переменные (`HARNESS_DRY_RUN` в issue-репо, `HERMES_DISABLED_ROUTES` в
  work-репо) сохраняются перед стартом и восстанавливаются в `finally` —
  включая `delete_variable`, если переменной не было до батча;
- прогоны строго последовательны: baseline agent → publish dry-run →
  retrieved agent → publish dry-run; failed run останавливает батч, пара не
  засчитывается.

### `create_issues=true` для `new_pairs`

Для каждой пары из `new_pairs` манифеста скрипт ищет open+closed issue с
маркером `<!-- ab-pair:pairN -->`:
- найденное — переиспользуется (closed переоткрывается, метки приводятся к
  `harness:backlog`/`harness:dry-run`/`target:<alias>`, чужой `target:` снимается);
- недостающее — создаётся через GitHub API с теми же метками;
- `harness:task` не ставится — обычная очередь A/B-issue не подхватит;
- повторный запуск дублей не создаёт; номера пишутся в `ab_batch_report.json`.

Несовместимо с `pairs` override — fail-fast в шаге валидации.

### Итоговый отчёт: `python3 scripts/ab_compare.py <files-or-dirs> --format md`

Читает `ab_batch_report.json` (файл или директория рекурсивно) и печатает
Markdown-отчёт. Качество считается только по_done парам — обе руки (baseline и
retrieved) со статусом `success`; `provider_error` и `slot_busy` видны в
счётчиках, но из качества исключаются; неполные пары не засчитываются.
Вердикт выдаётся только при ≥50 сравнимых парах (`--min-pairs`), иначе
`insufficient_data`. Победитель: больше successful PR, затем меньше медианный
`wall_s`, затем меньше `cost_usd`, иначе `tie`.

### Текущее состояние (2026-12-12)

- шаблоны pair17–53 подготовлены в `new_pairs` манифеста `scripts/ab_batch.yml`;
- 2026-12-12: инцидент create-issues — созданы сразу все pair17–53, закрыто
  62 + 12 лишних issue; гейт `--max-new-pairs N` (`580e2fe`) ограничивает
  создаваемые пары, ставьте его всегда вместе с `create_issues=true`;
- 2026-12-11: pair11 (pair11=46:47) упал дважды — run `48828345405`
  (`slot_busy`) и `48832128829` (App-токен протух в ожидании слота, 401);
  фикс `5f5ad91` (ожидание слота отдельным шагом без App-токена, 401 → явная
  ошибка; CI green 2026-12-12 08:16), pair11 перезапущен после фикса;
- 2026-12-12: A/B-пул восстановлен (run `48977027004`, MiniMax) — 40 пар
  (80 issues) переоткрыты штатно через `prepare_existing_issue`, 0 дублей.
  Гигиена пула после: закрыто обратно 74 + 2 issue, open 29 (6 активных
  pair11–13 + 23 прочие). **Правило: пул НЕ должен быть открытым весь —
  открыта только активная пара**; `create_issues=true` переоткрывает пару
  по маркеру `<!-- ab-pair:pairN -->` сам (см. ниже);
- 2026-12-12: фикс слота `1872a24` (A/B-агент маркирует `harness:active` на
  agent-фазу) + фикс регресса тестов `eadc884` — подробно в «1 ключ = 1
  слот» выше;
- собрано 9/18 пар (pair6 не собран); 50 пар не считать выполненными до
  `done` → PR → отчёта.

### Ошибки 429 / provider_error

Не засчитываются как выполненные пары, батч останавливается — повторить позже,
когда спадёт нагрузка провайдера. Не включать `HARNESS_MEMORY_ENABLED` по
вкусу: retrieved по умолчанию выключен до расширенного A/B (≥50 пар и вердикт
владельца).

## 6. Разбор упавшего прогона

Упал = лейблы `harness:failed` / `harness:blocked` на issue. Порядок разбора:

1. Открыть issue в `fah-core` (фильтр по лейблу).
2. Открыть progress-комментарий «Harness: что происходит»
   (`harness-progress v1`): какая стадия `failed` и какие есть ссылки на runs/PR.
3. Перейти в run `fah-work` (`work / agent`) → артефакт `harness-output`
   (хранится 7 дней): `route-*.log`, `route-*.jsonl`, `meta.json`, `patch.diff`.
4. Прочитать причину в комментарии issue **«## Harness: ошибка»** — оттуда же её
   берёт дневной дайджест (`core/scripts/daily.py`).

Типовые случаи:

| Симптом | Что это | Что делать |
|---|---|---|
| NIM **429 / queue-limit / таймаут** | провайдер моделей, не нарушение задачи; wrapper идёт по цепочке маршрутов дальше | если прогон в итоге упал — подождать, проверить `work / check-models`, вернуть задачу лейблом `harness:task` (или `/harness retry`) |
| Guard отклонил патч | нарушение правил: например `node_modules` / `dist`, клиентский секрет, запрещённый путь | не ослаблять guard; переписать задачу/промпт и повторить прогон |
| Только `requires label …` / `harness:needs-labels` | guard ждёт явного разрешения на tests/deps; это не failure | если изменение действительно нужно, добавить указанные `allow-tests` / `allow-deps` и повторить `core / publish` с тем же `run_id` |
| Verify красный | тест/проверка target упала; смотреть `external / verify` в `fah-verify` и логи артефакта | чинить новой задачей с причиной из лога; если статус не выставлен, PR остаётся pending |
| `harness:active` завис, нет heartbeat | idle-watchdog (`7283d41`): heartbeat в progress-комментарии старше `HARNESS_ACTIVE_IDLE_MINUTES` (default 90, repo variable) → active снят, `harness:failed`, слот освобождён. Hard limit `WATCHDOG_MINUTES` (default 450) — резерв на потерянный notify | дождаться `harness:failed`, разобрать run, вернуть задачу — `/harness retry` |
| Stagnation: `harness:blocked` после 2 пустых итераций | стоп-гард `bb4bde8`: `STAGNATION_LIMIT=2` — 2 итерации подряд без изменений кода при зелёном verify и `finished=false` → `harness:blocked` + комментарий с оставшимися внешними пунктами; issue **не закрывается**, следующая итерация **не диспатчится**. Счётчик итераций считается core-side из последнего опубликованного state-комментария — модель не может его обнулить | внешние пункты (OAuth/прод/деплой после merge) решает оператор/test-user; разблокировать: снять `harness:blocked` вручную и вернуть в очередь (`/harness retry` / лейбл `harness:task`) либо `core / resume` — помнить, что resume глобален (§2) |

`harness:blocked` снимается через `core / resume`: сбрасываются счётчики и
возвращаются в очередь все открытые failed/blocked/dry-run, поэтому перед запуском
проверьте глобальное действие из раздела 2. Лейбл `harness:task` / `/harness retry`
`harness:blocked` **не** снимает — только ручное снятие лейбла или `core / resume`.

**Anti-loop в промпте агента** (`cd7fa68`, work, 2026-12-12 — сторона work дедлока
#65, фикс подтверждён: PR#6 смержен, issue #65 done 2026-12-12; сторона core —
стоп-гард stagnation выше): внешние требования из Done-when
(OAuth, прод, деплой после merge, права оператора) — **не блокер** `finished=true`,
агент выносит их в `next` как внешние пункты для оператора/test-user; пустой diff +
зелёный verify — не повод для нового прогона (запрет повторных верификаций без
изменений кода); «число продолжений не ограничено» заменено на реальный лимит
`HARNESS_MAX_CONTINUES_PER_ISSUE` (repo variable `fah-work`, default **30**) —
при приближении к лимиту агент обязан эскалировать с внятным `next`.

**Если очередь молчит, не ждите cron.** В `core/.github/workflows/dispatch.yml`
расписание `*/15`, но GitHub реально запускает его с задержкой в часы (org-wide
cron starvation, #78 — закрыт 2026-12-12: fain news + self-kick live). Очередь будят события issue `labeled` и `closed` (закрытие
активной задачи освобождает слот сразу — живой фикс `core@bcacf66`,
регрессионный тест `core@dc006bd`) **и self-kick от health** (`7453d32`):
успешный `core / health` будит `core / dispatch` явным API-kick'ом, а не
`workflow_run`-триггером (health уже слушает завершение dispatch — взаимная
пара `workflow_run` зациклила бы события). Предохранители в
`scripts/dispatch_self_kick.py`: анти-цикл (health, запущенный `workflow_run`
от `core / dispatch`, → exit 0 без кика), guard дублей (dispatch уже
`queued`/`in_progress` — кик не шлёт), кап `DISPATCH_KICK_MINUTES` (repo
variable, default **15** мин); любая ошибка API — fail-soft, health не падает.
Live-подтверждено 2026-12-12: health run `48955065124` → dispatch run
`48955093151` (кап и анти-цикл работают).

Если очередь снова молчит: проверьте последний успешный прогон `core / health`
и в его логах шаг «Dispatch kick (bounded)»; в логах `core / dispatch` —
строку `dispatch trigger reason: health-self-kick`; проверьте переменную
`DISPATCH_KICK_MINUTES`; fallback — ручной запуск `core / dispatch`.

## 7. С чего начать день

1. **Дайджест** — открыть `fah-core#15`: очередь, активные, провалы; cron
   06:00 UTC может опоздать на 1–2 часа.
2. **Проектный отчёт** — «Живые проекты» и строка «Итог:»: слитые PR, вердикт
   тест-юзера, задачи в работе.
3. **Провалы** — issue с `harness:failed` / `harness:blocked`: прочитать «##
   Harness: ошибка», разобрать по разделу 5, затем `/harness retry` или осознанный
   `core / resume`.
4. **Что требует оператора** — dry-run PR (diff и checks → `core / publish` с
   `force_merge=true`); `HARNESS_DRY_RUN=true` не ломает обычные PR (только
   A/B-issues с `<!-- ab-pair:`), а `HARNESS_DRY_RUN_ALL=true` включает глобальный
   dry-run. `harness:needs-approval` — только fallback kernel contour
   (восстановить contour либо merge вручную и закрыть issue);
   `harness:needs-labels` — allow-лейблы → повтор publish с тем же run_id.
5. **Пауза и секреты** — проверить `HARNESS_PAUSED`, отчёт `manage /
   app-permissions` и чек-лист Harness² из раздела 3; для fain обязательных
   секретов нет.

## 8. Вход в консоль (OAuth, P6)

Консоль живёт на `https://free-autonomy-harness.github.io/fah-console/`
(Pages `build_type=workflow` включён 2026-12-10, CV145; сайт отдаёт 200).
Код входа (модули `auth`/`session` в `fah-console`) смержен 2026-12-11
(CV147, PR `fah-console#3`), живой дашборд — CV155 (PR #4); ручной вход
владельцем ни разу не проверялся (оговорка CV147/CV155). Строка этого шага
в инвентаре «Что остаётся руками» ниже.

### 8.1 Как оператор входит сегодня (degraded/PAT)

- Страница входа — **только GitHub OAuth**, без паролей и без поля PAT в UI.
  Кнопка «Войти через GitHub» неактивна, пока в браузере не заданы
  `clientId` + `exchangeUrl` (localStorage `oauth:app-config`,
  `src/auth/appConfig.ts`).
- Живой диагноз владельца 2026-12-11 (комментарий `fah-core#81`):
  `oauth:app-config` пуст → кнопка disabled, callback возвращает
  `config_missing`; без exchange endpoint authorization-code flow не
  завершается.
- Поэтому сейчас консоль в **degraded-режиме**: живой OAuth-вход
  невозможен, оператор смотрит те же данные напрямую — GitHub UI/API со
  своим PAT (спринт-план §5: «только PAT-режим»). Сам сайт при этом
  работает: deploy + live browser verify зелёные (run `48757379796`).

### 8.2 Ручные шаги владельца — GitHub OAuth App (API-невозможно, срок до 12-13)

App создаётся только в UI GitHub; client secret GitHub отдаёт только в UI и
по контракту не может лежать во фронтенде/Pages (проверка
`no-client-secrets` в `core/targets/console.yml`):

1. GitHub → Settings → Developer settings → OAuth Apps → **New OAuth App**
   (имя не критично: `fah-console` / `FAH Console` — факт из #81).
2. Homepage URL = `https://free-autonomy-harness.github.io/fah-console/`
   (Pages URL из `core/targets/console.yml`, `deployment.url`).
3. Authorization callback URL = тот же URL: `callbackUrl()` = origin +
   `BASE_PATH` `/fah-console/` (`src/auth/oauth.ts`), то есть
   `https://free-autonomy-harness.github.io/fah-console/`.
4. Публичный **Client ID** скопировать и ввести в консоль: поле на странице
   входа (сохраняется в localStorage браузера `oauth:app-config`); публичное
   значение допустимо и как переменная репо `fah-console`.
5. **Client Secret — только в exchange-сервис** (серверный обмен
   code→token); в Pages/репо/конфиг фронтенда — запрещено.
6. Scope по коду: `read:user public_repo` (`OAUTH_SCOPE` в
   `src/auth/oauth.ts`; private-репо не запрашиваются).

Статус: App `fah-console` создан, Client ID есть (факт в `fah-core#81`,
2026-12-11; в инвентаре ниже строка от 2026-12-11 говорит «ещё не создан» —
расхождение зафиксировано, не исправлено здесь), но в консоль clientId ещё
не введён. Срок по спринту — **до 12-13**; если к checkpoint 12-14 решения
нет — #74 уходит в буфер, консоль остаётся в degraded-режиме.

### 8.3 `exchangeUrl` и serverless OAuth — решение принято: `oauth-worker` (#166)

- Текущая реализация требует `exchangeUrl` (адрес exchange-прокси): без
  него callback падает с `config_missing`, вход не завершается.
- **Решение принято 2026-12-12 (`fah-core#166`)**: отдельный репо
  **`oauth-worker`** (имя как есть, без принудительного префикса —
  `a44d376`/CV174) — Cloudflare Worker для server-side обмена
  code→token. **Client Secret лежит только в воркере** (секрет воркера),
  во фронтенде/Pages/репо — по-прежнему запрещено (`no-client-secrets` в
  `core/targets/console.yml`).
- Агент задачи пишет в репо `worker.js` + `wrangler.toml`; **deploy воркера —
  руками владельца** (`wrangler deploy`). После deploy публичный URL воркера
  вводится как `exchangeUrl` в консоль (localStorage `oauth:app-config` на
  странице входа или repo variable `fah-console`).
- Задача `fah-core#81` (open, `harness:task`, в очереди на 2026-12-12):
  реализация воркера и привязка `exchangeUrl`. Задача `fah-core#74`
  (open): OAuth-вход + личные хроника/права текущего пользователя.
  Статус: **в работе** — до живого входа консоль остаётся в degraded-режиме
  (§8.1), не считать сделанным.
- Статусы задач консоли на 2026-12-12 (вечер): #65 — **done** (PR
  `fah-console#6` merged, закрыта `harness:done`), #80 — **закрыт**;
  #66 — dry-run per-issue (`1adfd71`) снял конфликт: publish resume,
  runs success 11:36, PR#7 на merge.

### 8.4 Критерий готовности OAuth-входа

Живой вход владельцем: live URL → «Войти через GitHub» → redirect на
github.com → callback → консоль открылась с сессией владельца; ошибки API
401/403 показываются, а не маскируются (критерий спринта §4 для #74).
До этого момента OAuth-вход считается **не сделанным**.

## 9. Переименование `core`/`work` → `fah-core`/`fah-work` (CV156)

Статус на 2026-12-12: **готово к применению в ближайшем окне — не сделано**.
Уже переименованы `fah-connection`, `fah-chronicle`, `fah-verify`,
`fah-manage-settings`; пользовательский `fain` не переименовывается.
`harness-core` и `harness-work` ниже — временные имена remote на момент
миграции, а не актуальные названия инфраструктуры. Применять переименование
**только вне активных agent/publish прогонов**.

Публичная процедура (не зависит от локального файла или machine-specific
пути):

1. **pre-check**: в task-репозитории core нет открытой issue с меткой
   `harness:active`; при наличии — остановиться и выбрать другое окно;
2. **API rename**: временное имя `harness-core` переименовать в `fah-core`,
   временное имя `harness-work` — в `fah-work` (`PATCH /repos/{owner}/{repo}`);
3. **точечное обновление ссылок**: заменить старые имена на канонические
   `fah-*` в `fah-core`, `fah-work`, `fah-verify`, `fah-manage-settings`;
   не делать слепую замену в immunity-тестах и других намеренных исключениях;
   одновременно обновить token scopes (`repositories:` в App-манифестах и
   workflow) и Pages `url`/`base_path`;
4. **тесты** всех четырёх репозиториев (`python -m unittest discover -s tests`)
   — переходить к коммитам только при зелёных результатах;
5. **коммиты и push**: точечные коммиты в каждом репозитории, затем обновить
   `git remote set-url` в локальных клонах и README, где указан временный
   remote.

Шаги 2–5 выполняются владельцем только в согласованное окно; документация не
зависит от наличия локального вспомогательного скрипта.
