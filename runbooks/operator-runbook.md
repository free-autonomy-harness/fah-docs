# Оператор: что нажимать и что это значит

Руководство для владельца, который не читает код: где смотреть статус, какие
«краны» есть и что делает каждый, что нужно завести руками, чем закончился
живой A/B и что делать утром. Техническая версия тех же фактов —
[`operations.md`](../operations/operations.md).

> **Имена репозиториев после rename (проверено 2026-12-15 через GitHub API:
> прежние имена `harness-*` отдают 301 на новые):** `harness-core` → `fah-core`,
> `harness-work` → `fah-work`, `harness-console` → `fah-console`,
> `harness-verify` → `fah-verify`, `manage-settings` → `fah-manage-settings`,
> `harness-chronicle` → `fah-chronicle`. Живые ссылки и инструкции ниже даны в
> новых именах; в исторических записях (даты, run id, номера PR/issue прошлых
> задач) прежние имена оставлены как были — на github.com такие ссылки
> редиректят. На Pages старые адреса **не** редиректят: живой адрес консоли —
> `https://free-autonomy-harness.github.io/fah-console/` (прежний
> `/harness-console/` после rename репо возвращает 404).

Названия вида `core / dispatch` — это workflow в GitHub Actions. Ручной запуск:
**Actions → нужный workflow → Run workflow**.

## 1. Что где смотреть

### Дневник `fah-core#15`

> ⚠ Issue закрыт 2026-12-18, но остаётся дневником: `core / daily` продолжает в него
> писать (`diary_issue` default 15), открытой замены нет.

Первое место, где смотреть «что вообще происходит». Его заполняет `core / daily`
(cron 06:00 UTC; задержка GitHub на 1–2 часа здесь — норма, не инцидент):

- **Дневной дайджест** — очередь, активные задачи, провалы;
- **«Стоимость»** — оценка стоимости LLM-прогонов за окно из usage-артефактов
  work-репо (нет артефактов/доступа — честное «н/д», не ноль);
- **«Канареечный вопрос недели»** — новые задачи за 7 дней против закрытий за
  те же 7 дней: растёт ли backlog быстрее, чем закрывается;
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
| `harness:give-up` | агент явно «сдался» по нетранзиентной причине (причина обязательна в issue, см. §6 «Safe exit»); слот освобождён, PR не мержится, retry без снятия лейбла запрещён |
| `harness:backlog` | идея/находка, не в работе; автоматически продвигается в task — одна старейшая issue за прогон (кап 1/день на очередь; 1/день/проект — критерий аудита новых task-ишью) |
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
`HARNESS_AUTOCREATE_DAILY`) → доверенный `manage / repo-new` создаёт репо
(public по умолчанию — см. ниже [«Target-репо: public по умолчанию»](#target-репо-public-по-умолчанию)) →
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
ослабляет. После merge мост удаляется автоматически: workflow
`core / target-register` на закрытии PR с `merged` снимает
`HARNESS_TARGET_<ALIAS>`, а reconcile-шаг при push в main чистит мосты всех
уже мигрированных target'ов (переменные alias'ов без `targets/*.yml` не
трогаются; ошибка API только логируется). Если target-репо ещё создаётся (404),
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
валидация `AUTO_SLUG_RE` сохранена. Живой факт: #166 (`oauth-worker-tool`) —
triage create_repo отработал штатно. Public по умолчанию и запрет ручного
visibility-патча — см. [«Target-репо: public по умолчанию»](#target-репо-public-по-умолчанию).

### Target-репо: public по умолчанию

`manage / repo-new` создаёт репо только public — `"private": False` захардкожен
в обоих планах (`vite` target и `leaf`, `core/scripts/repo_new.py`): внешний
`external/verify` из `fah-verify` читает PR/head target-репо своим токеном
и без public-доступа merge-гейт не поставится, а Pages (`*.github.io` и project
pages) приватные репо не публикует. Единственный штатный путь — цепочка выше:
issue → triage `create_repo` (CV174) → доверенный `manage / repo-new`
(`mode=create`) → `core / target-register`. Если target вдруг оказался private —
**не** чиним это ручным visibility-патчем (`PATCH /repos {"private": false}`):
удаляем репо доверенным `manage / repo-new mode=delete` и пересоздаём штатной
цепочкой (живой факт #166: мусорный `oauth-worker` удалён именно так;
канонический репо — `dev-oauth`, переименован из `oauth-worker-tool` (301 подтверждён 2026-12-22); target-манифест остался `targets/oauth-worker-tool.yml`).
Инварианты: никаких ручных правок в target-репо, `core/targets/*.yml`,
target-лейблов и variables — только issue + штатный цикл; ручной `repo-new`
только когда автоматический путь объективно невозможен и это объяснено
владельцу.

## 2. Краны управления

Где менять: GitHub → репо `fah-core` → **Settings → Secrets and variables →
Actions → Variables** (если ниже не сказано иное).

| Переменная | Что делает | Как выключить / вернуть обычный режим |
|---|---|---|
| `HARNESS_PAUSED=true` | dispatch не берёт задачи: `core/scripts/dispatch.py` выходит с `HARNESS_PAUSED=true, skip`, задачи остаются в очереди. Харнес сам ставит паузу на 3-й ошибке в той же issue | `core / resume` или вручную `false`; предупреждение о resume — ниже |
| `HARNESS_DRY_RUN=true` | dry-run только для A/B issue (маркер `<!-- ab-pair:` в body); обычная задача при переменной=true идёт LIVE (merge) — батч не ломает обычный PR (#66: dry-run per-issue `1adfd71` снял конфликт — publish resume, runs success 11:36, PR#7 на merge) | вручную `false`; `core / resume` тоже сбрасывает эту переменную |
| `HARNESS_DRY_RUN_ALL=true` | глобальный dry-run для всех issue; это режим phase 0. `core / resume` **не** сбрасывает эту переменную | вручную `false` сразу после проверки phase 0 |
| лейбл `harness:dry-run` | всегда dry-run для конкретной issue, независимо от repo variables | снять лейбл и повторить publish при осознанном решении о merge |
| `HARNESS_META_EDIT_PAUSE=true` | **Задаётся не в fah-core**, а в `fah-manage-settings`; merger читает её только там (`harness-edit-merge`, `kernel-merge`), `fah-work` её не читает. Значение `true` запрещает `manage / harness-edit-merge` слить PR мета-редактора | снять `true` во всех заданных местах. Не задана = не на паузе; ошибка чтения или значение кроме `true`/`false` = merge запрещён (fail-closed) |
| `WATCHDOG_MINUTES` (число) | резервный watchdog (hard limit): если `harness:active` завис и notify потерян, после N минут снимаются active/task/continue и ставится `harness:failed` (`core/scripts/dispatch.py`). С `7283d41` — только резерв: основной сброс зависшего active делает idle-watchdog по heartbeat, см. `HARNESS_ACTIVE_IDLE_MINUTES` ниже | default **450**; обычно менять не нужно. Удаление переменной возвращает default в `core/.github/workflows/dispatch.yml` |
| `HARNESS_ACTIVE_IDLE_MINUTES` (число) | idle-watchdog (`7283d41`): у `harness:active` нет свежего heartbeat в progress-комментарии (`heartbeat_at`) дольше N минут → снимаются active/task/continue, ставится `harness:failed`, слот освобождается. Вернуть issue после сброса — `/harness retry` (или лейбл `harness:task`) | default **90** (запас на длинные модельные вызовы, выбросы до 90 мин по CV108); некорректное или неположительное значение → default. Оговорка: health heartbeat может освежать метку и маскировать зомби-агента — настоящий `last_activity` из run_chain в работе |
| `HARNESS_PROBE_BUDGET` (число) | максимум probe-прогонов (`playbook`/`retrieved`/`full`) на пакет A/B; сейчас заведено **50** (2026-12-06). `fah-shell/scripts/probe_budget.py`: превышение = exit 1, новые пробы не запускать | это гейт отчёта, **сам dispatch он не останавливает**. Нет переменной и `--budget`, нет доступа или значение не число = exit 2 (fail-closed) |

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
merge не пройдёт, а не пройдёт «тихо». **Обновление 2026-12-23:**
`REVIEWER_APP_ID` обязателен (fallback на `APP_ID` запрещён, merger и
ревьюер падают fail-closed без него; нужна также `vars.EXPECTED_REVIEWER_APP_ID`).
Ключ ревьюера выбирает `nvidia_key.py` по `review.key_chain`
(`VERIFY_NVIDIA_API_KEY`, затем чётные `NVIDIA_API_KEY_2..16`);
`REVIEW_API_KEY` — только явный override.

1. **`NVIDIA_API_KEY` как org secret (selected: fah-work + fah-verify +
   fah-core)** —
   ключ NVIDIA для маршрута агента `fah-work` (Q1) и LLM-triage
   target/лейблов в `core / dispatch` (env добавлен в workflow, коммит
   `4a1765a`): если secret выбран как «selected repositories», `fah-core`
   обязан быть в списке. Ключ независимого ревьюера (`verify / meta-review`)
   берётся Q2-цепочкой `review.key_chain` (см. выше), модель по умолчанию
   `nvidia/nemotron-3-ultra-550b-a55b`, override — переменная `REVIEW_MODEL`.
   Без ключа triage fail-soft → clarify-вопрос оператору, очередь не падает.
   Нет ключа → check run `meta-review` = failure с «reviewer unavailable»,
   merger не сливает (`verify/README.md`). **2026-12-08: kimi отвечает пусто
   (живой факт — verdict «unavailable: NVIDIA API returned an empty answer»);
   у ревьюера теперь потоковая цепочка `review.streams` и fallback
   `REVIEW_FALLBACK_MODELS` (default `nvidia/nemotron-3-ultra-550b-a55b`), а на 2026-12-08 `REVIEW_MODEL`
   был выставлен `minimaxai/minimax-m3.1-flash`** (fah-verify + fah-manage-settings).
    **2026-12-11: `REVIEW_MODEL=z-ai/glm-5.3-flash`** (fah-verify +
    fah-manage-settings) — minimax на kernel PR `fah-core#59` дважды дал unavailable
    (finish_reason=length при max_tokens 8192, затем read timeout при 16384);
    max_tokens в `meta_review` поднят до 16384 (verify@`1148016`).
2. **`REVIEWER_APP_ID`** — обязательный секрет в `fah-manage-settings`: числовой
   ID GitHub App ревьюера. Fallback на org `APP_ID` запрещён: preflight
   merger'а без секрета падает fail-closed, а `verify / meta-review` сверяет
   id ревьюера с `vars.EXPECTED_REVIEWER_APP_ID`
   (`fah-manage-settings/.github/workflows/harness-edit-merge.yml`, шаг
   «Preflight reviewer App id»; `fah-verify/.github/workflows/meta-review.yml`,
   шаг «Preflight reviewer App identity»). Merger аутентифицирует вердикт по
   App id и отклоняет чужие check
   runs; ID должен отличаться от `MANAGE_APP_ID`.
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

- **Параллельные слоты ключей** — функционал уже есть (CV136; ёмкость по
  T107 — fah-work#144, merged 2026-12-26): слот — serialization-группа, а
  не выбор ключа. Variable `HARNESS_KEY_SLOTS=N` в core/work + секреты
  `NVIDIA_API_KEY_1..N` задают только concurrency-контракт: две задачи не
  ходят в одной группе (`core/scripts/dispatch.py:key_slot` — токен
  `issue % N`, 0 → N). Ключ для issue-пути выбирает Q1-селектор —
  `work/scripts/key_slots.py select-queue` — по живым секретам и
  `fah.config.yml`. Ёмкость очереди считает
  `core/scripts/dispatch.py:dispatch_slot_capacity`: NVIDIA — 1 параллельный
  прогон на живой ключ (объявленный `limit` > 1 лишних слотов не даёт —
  concurrency-группа work по key_slot), SubQ — по лимиту на ключ (5 задач;
  сам SubQ в спячке с 2026-12-21, а в `fah-core/fah.config.yml` блок
  `providers.subq` удалён 2026-12-31 `1ae886e`).
  Лимиты объявляются в `fah.config.yml` `providers.<p>.limit`, env-override
  — `HARNESS_KEY_LIMIT_<PROVIDER>`; override читает fah-core dispatch
  (`KEY_LIMIT_ENV`), не verify-воркфлоу. Деградационный коридор прежний: живых
  ключей нет → `HARNESS_KEY_SLOTS` (по умолчанию 1).

Плюс **права Admin App**: `Pull requests: write` + `Checks: read`. Они записаны
в `fah-manage-settings/bootstrap/app-manifest.yml`, выдаются только в UI GitHub
руками. `Checks: write` нужен App ревьюера, не Admin: живой run `47694129282`
(`verify / meta-review`) показал, что токен ревьюера с read не выдавался.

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

Leaf-проект `influencer` (репо `free-autonomy-harness/influencer-fah`; старое имя редиректит) — Telegram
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

Числа `fah-shell/scripts/ab_report.py` (отчёт `.harness-state/ab_live/ab_report.md`,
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
| `model_route` | маршрут модели для pin (default `nemotron-super-vl-nvidia`) |
| `target` | alias целевого проекта (по умолчанию `fain`) |
| `max_pairs` | максимум пар за один запуск (`--max-pairs`) |
| `dry_run` | `HARNESS_DRY_RUN=true` на время батча; merge запрещён для A/B issue пары, обычные задачи остаются live; `--no-dry-run` выключает; по умолчанию включён |
| `create_issues=true` | для `new_pairs`: ищет `<!-- ab-pair:pairN -->`, переиспользует/переоткрывает issue, не ставит `harness:task`, не дублирует; несовместимо с `pairs` override |
| `max_new_pairs` (поле манифеста / `--max-new-pairs N`, НЕ input workflow) | потолок числа пар, **создаваемых** через `create_issues=true` за один запуск (`580e2fe`, 2026-12-12); без него создаются все `new_pairs` манифеста. Инцидент 12-12: create-issues создал сразу все pair17–53, лишние закрыты (62 + 12 issue) |
| `slot_wait_seconds` | сколько ждать свободный слот при `harness:active` (0 = сразу `slot_busy`). Ожидание идёт **отдельным шагом workflow до выдачи основного App-токена** (`ab_batch.py --wait-only` на `GH_TOKEN=github.token`; для lease `HARNESS_SLOT_LEASE` — `APP_ID`/`APP_PRIVATE_KEY`, скрипт сам выпускает свежий App-токен с авто-refresh; exit 0 = свободен, 3 = занят) — TTL основного App-токена (1 ч) на ожидание не тратится; `> 2700` (45 мин) → warning в логе и `report.warnings` |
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

1. **Wait for free slot** — отдельный шаг **до** основного App-токена:
   `GH_TOKEN=github.token` (`permissions: issues: read`), а для lease
   (`HARNESS_SLOT_LEASE`, repository variable — встроенному token'у API даёт
   403) передаются `APP_ID`/`APP_PRIVATE_KEY` и `ab_batch.py --wait-only`
   сам выпускает свежий App-токен с авто-refresh (exit 0 = слот свободен,
   3 = занят после ожидания). Основной App-токен на время ожидания не
   выпускается.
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

### Итоговый отчёт: `python3 fah-shell/scripts/ab_compare.py <files-or-dirs> --format md`

Leaf-скрипт живёт в `fah-shell`: запускать из checkout'а
`fah-core` как `python3 fah-shell/scripts/ab_compare.py` (так его вызывает
`core / ab-compare`). В `fah-core` есть и своя копия `scripts/ab_compare.py` —
workflow её не использует. Quality-хелперы и тесты листа:
`fah-shell/scripts/ab_quality.py`, `fah-shell/tests/test_ab_quality.py`.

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
| Merge не проходит: base ушёл вперёд (`405`/конфликт) | publish перед merge обновляет ветку PR из base (`update-branch`); при конфликте генерируемых JSON (`data/*.json`, например `news.json`/`tg_state.json`) пересобирает их из актуального main + дельты PR и пушит только ветку PR. Если разрешить нельзя — PR **остаётся открытым**, issue получает `harness:failed`, в PR пишется диагностика | разобрать конфликт в PR вручную (или дождаться повторного прогона), затем `core / publish` с тем же `run_id`; PR автоматически не закрывается |
| `harness:active` завис, нет heartbeat | idle-watchdog (`7283d41`): heartbeat в progress-комментарии старше `HARNESS_ACTIVE_IDLE_MINUTES` (default 90, repo variable) → active снят, `harness:failed`, слот освобождён. Hard limit `WATCHDOG_MINUTES` (default 450) — резерв на потерянный notify | дождаться `harness:failed`, разобрать run, вернуть задачу — `/harness retry` |
| Stagnation: `harness:blocked` после 2 пустых итераций | стоп-гард `bb4bde8`: `STAGNATION_LIMIT=2` — 2 итерации подряд без изменений кода при зелёном verify и `finished=false` → `harness:blocked` + комментарий с оставшимися внешними пунктами; issue **не закрывается**, следующая итерация **не диспатчится**. Счётчик итераций считается core-side из последнего опубликованного state-комментария — модель не может его обнулить | внешние пункты (OAuth/прод/деплой после merge) решает оператор/test-user; разблокировать: снять `harness:blocked` вручную и вернуть в очередь (`/harness retry` / лейбл `harness:task`) либо `core / resume` — помнить, что resume глобален (§2) |

`harness:blocked` снимается через `core / resume`: сбрасываются счётчики и
возвращаются в очередь все открытые failed/blocked/dry-run, поэтому перед запуском
проверьте глобальное действие из раздела 2. Лейбл `harness:task` / `/harness retry`
`harness:blocked` **не** снимает — только ручное снятие лейбла или `core / resume`.

### Safe exit: агент явно «сдаётся» (`harness:give-up`)

Если задача **нетранзиентно** невыполнима (внешнее препятствие: требование вне
досягаемости target-репо, противоречие в постановке, недоступный внешний
ресурс, прямой запрет владельца), агент может явно «сдаться» вместо
бесконечных итераций: лейбл **`harness:give-up`** на issue **плюс причина в
issue** (комментарий «почему это нетранзиентно» обязателен — без причины лейбл
не считается валидным).

Инварианты safe exit:

- снимаются `harness:active` / `harness:task` / `harness:continue` — **слот
  освобождается сразу**, очередь не ждёт watchdog;
- **PR не мержится**: publish не доводит задачу до merge, открытый PR остаётся
  без merge (как в dry-run), issue не закрывается;
- **retry без снятия лейбла запрещён**: `/harness retry` и лейбл
  `harness:task` `harness:give-up` **не снимают** (как и `harness:blocked`) —
  сначала оператор читает причину в issue и вручную снимает `harness:give-up`;
  `core / resume` его пропускает (skip) — лишь после снятия задачу вернёт resume/task.
- **транзиентные сбои — не give-up**: 429/таймаут провайдера, падение раннера,
  потеря сети остаются обычным `harness:failed` и возвращаются штатным
  `/harness retry`.

Механизм give-up в main: части 1/2 и 2/2 смержены (#269/#270, 2026-12-19);
#298 закрыт без merge. В main есть `give-up.yml`, `scripts/give_up.py`,
`/harness give-up` в dispatch и safe-exit тесты.

**Anti-loop в промпте агента** (`cd7fa68`, work, 2026-12-12 — сторона work дедлока
#65, фикс подтверждён: PR#6 смержен, issue #65 done 2026-12-12; сторона core —
стоп-гард stagnation выше): внешние требования из Done-when
(OAuth, прод, деплой после merge, права оператора) — **не блокер** `finished=true`,
агент выносит их в `next` как внешние пункты для оператора/test-user; пустой diff +
зелёный verify — не повод для нового прогона (запрет повторных верификаций без
изменений кода); «число продолжений не ограничено» заменено на реальный лимит
`HARNESS_MAX_CONTINUES_PER_ISSUE` (env, default **30**; читается в core и work,
repo variable никуда не прокинута) —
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
   Harness: ошибка», разобрать по разделу 6, затем `/harness retry` или осознанный
   `core / resume`. Issue с `harness:give-up` (safe exit, §6) — читать причину в
   issue: retry без снятия лейбла не сработает.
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
(Pages `build_type=workflow` включён 2026-12-10, CV145; проверено
2026-12-15 curl до merge `fah-console#21`: `/fah-console/` → 200 HTML,
прежний `/harness-console/` → 404; тогда HTML был собран со старым base —
ассеты по ссылкам из него `/harness-console/assets/*` → 404, а те же файлы
под реальными путями `/fah-console/assets/*` → 200. После merge #21
(см. §9) страница ссылается на ассеты `/fah-console/assets/*` (200)).
Код входа (модули `auth`/`session` в `fah-console`) смержен 2026-12-11
(CV147, PR `fah-console#3`), живой дашборд — CV155 (PR #4); ручной вход
владельца подтверждён 2026-12-17 (§8.1/§8.4). Строка этого шага
в инвентаре «Что остаётся руками» ниже.

### 8.1 Как оператор входит сегодня (OAuth подтверждён 2026-12-17; PAT — запасной путь)

- Страница входа — **только GitHub OAuth**, без паролей и без поля PAT в UI.
  Кнопка «Войти через GitHub» неактивна, пока в браузере не заданы
  `clientId` + `exchangeUrl` (localStorage `oauth:app-config`,
  `src/auth/appConfig.ts`).
- Живой диагноз владельца 2026-12-11 (комментарий `fah-core#81`):
  `oauth:app-config` пуст → кнопка disabled, callback возвращает
  `config_missing`; без exchange endpoint authorization-code flow не
  завершается.
- На 2026-12-11 консоль была в **degraded-режиме**: живой OAuth-вход
  невозможен, оператор смотрит те же данные напрямую — GitHub UI/API со
  своим PAT (спринт-план §5: «только PAT-режим»). Сам сайт при этом
  работает: deploy + live browser verify зелёные (run `48757379796`).
  **2026-12-17:** владелец подтвердил живой вход («работает, входил
  неоднократно») — degraded-оговорка снята; остаются deploy-шаги
  воркера (§8.3, строка 18 инвентаря) и UVA-7 (§8.4).

### 8.2 Ручные шаги владельца — GitHub OAuth App (API-невозможно, срок до 12-13)

App создаётся только в UI GitHub; client secret GitHub отдаёт только в UI и
по контракту не может лежать во фронтенде/Pages (проверка
`no-client-secrets` в `core/targets/console.yml`):

1. GitHub → Settings → Developer settings → OAuth Apps → **New OAuth App**
   (имя не критично: `fah-console` / `FAH Console` — факт из #81).
2. Homepage URL = `https://free-autonomy-harness.github.io/fah-console/`
   (Pages URL консоли — `deployment.url` в манифесте
   `core/targets/console.yml`; в main манифест уже `fah-console` /
   `/fah-console/` — PR#258 смержен).
3. Authorization callback URL = тот же URL: `defaultRedirectUri()` = origin +
   `BASE_PATH` `/fah-console/` (`src/auth/webFlow.ts`; `BASE_PATH` —
   `src/config.ts`; `GITHUB_AUTHORIZE_URL` там же), то есть
   `https://free-autonomy-harness.github.io/fah-console/`. Это актуально
   после merge ветки консоли `fix/auth-scopes-and-flow` (`fah-console#21`,
   2026-12-15, main `67716b45`, см. §9); до этого merge на тогдашнем main
   консоли `BASE_PATH = '/harness-console/'` (факт #20 на момент написания).
   `src/auth/oauth.ts` — Device Flow (запасной путь; из браузера упирается в
   CORS, см. `DEVICE_FLOW_CORS_NOTE`).
4. Публичный **Client ID** скопировать и ввести только в консоль: поле на
   странице входа (сохраняется в localStorage браузера, ключ
   `oauth:app-config` с префиксом приложения `fah-console:`); код читает его
   только из localStorage (`src/auth/appConfig.ts`), env-/repo-variable-
   инжекции нет, repo variable для него не используется.
5. **Client Secret — только в exchange-воркере** (серверный обмен
   code→token); в Pages/репо/конфиг фронтенда — запрещено.
6. Scopes по коду (`src/auth/oauth.ts`): обычный вход — `read:user public_repo`
   (`OAUTH_SCOPE`); операторский reauth «Войти с правами оператора» (блок
   ключей) добавляет классический `repo` — `read:user public_repo repo`
   (`OPERATOR_OAUTH_SCOPE`; без него Actions secrets/variables API отвечает
   403). Private-репо сверх этого не запрашиваются; `workflow`/`read:org`
   код не запрашивает.

Статус (2026-12-15): App `fah-console` создан, публичный Client ID есть
(`fah-core#81`, 2026-12-11). Задачи #81 (Device Flow) и #74 (вход +
персональные данные) закрыты реализацией; `fah-console#21` добавил web flow
и операторский reauth. Спринтовый срок «до 12-13» прошёл. Client ID живёт только в localStorage браузера оператора, поэтому его ввод
из репозитория не проверить; **2026-12-17 владелец подтвердил живой вход**
(«работает, входил неоднократно») — degraded-оговорка снята, остаются
deploy-шаги воркера (§8.3) и UVA-7 (§8.4, инвентарь ниже).

### 8.3 `exchangeUrl` и serverless OAuth — воркер `oauth-worker-tool` (#166)

> 2026-12-22: GitHub-репо переименовано `oauth-worker-tool` → `dev-oauth` (live 301).
> Cloudflare-worker и его URL не переименовывались; target-манифест в fah-core — `targets/oauth-worker-tool.yml`.

- Текущая реализация требует `exchangeUrl` (адрес exchange-прокси): без
  него callback падает с `config_missing`, вход не завершается.
- **Решение принято 2026-12-12 (`fah-core#166`), репо создан**: канонический
  target-репо — **`dev-oauth`** (бывш. `oauth-worker-tool`)
  (`free-autonomy-harness/dev-oauth`, `dev-` = репо только для разработки;
  target-манифест `targets/oauth-worker-tool.yml` в
  `fah-core`) — Cloudflare Worker для server-side обмена code→token.
  **Client Secret лежит только в воркере** (секрет воркера), во
  фронтенде/Pages/репо — по-прежнему запрещено (`no-client-secrets` в
  `core/targets/console.yml`).
- Обменный endpoint воркера — **`POST /exchange`** (алиасы `POST /token`,
  `POST /token/`; health `GET /health`/`/healthz` — `worker.js` в
  `oauth-worker-tool`): консоль шлёт form-encoded `code` + `redirect_uri`
  (`exchangeCodeForToken` в `src/auth/webFlow.ts`), ответ
  `{access_token, token_type, scope}`. Консоль POST'ит на `exchangeUrl` как
  есть, поэтому в настройках вводится полный URL с путём, например
  `https://<worker-subdomain>.workers.dev/exchange`
  (`https://oauth-worker-tool.<account>.workers.dev/exchange`).
- В репо уже есть `worker.js` (`POST /exchange`, алиас `/token`,
  `GET /health`), `wrangler.toml`, README, offline-тесты и CI.
  **2026-12-15 (актуально):** репо `oauth-worker-tool` уже создано,
  `worker.js` + `wrangler.toml` лежат в main. **Deploy
  воркера (владелец, при изменениях)**: `npx wrangler login` →
  `ALLOWED_ORIGIN` в `wrangler.toml` (только origin
  `https://free-autonomy-harness.github.io`, без `/fah-console/` и слэша на
  конце) → `npx wrangler deploy` → `npx wrangler secret put GITHUB_CLIENT_ID`
  и `GITHUB_CLIENT_SECRET` (секреты — `wrangler secret put`). После deploy
  публичный URL воркера с путём `/exchange` вводится как `exchangeUrl`
  только в консоль (поле на странице входа; сохраняется в localStorage
  `oauth:app-config` — код читает только его,
  env-/repo-variable-инжекции нет). 2026-12-15: воркер уже задеплоен,
  `ALLOWED_ORIGIN` исправлен в main (PR#5 merged) и применён; проверено
  live: `OPTIONS /exchange` с origin консоли → 204, пустой `POST` → 400
  `code_and_redirect_uri_required`, чужой origin → 403.
- Референсная серверная реализация того же контракта лежит в `fah-console`
  main: `oauth_exchange_server.py` (stdlib Python, `POST /token`,
  `EXCHANGE_ALLOWED_ORIGINS`); она не заменяет deploy воркера.
- #81 (Device Flow) и #74 (вход + персональные данные) закрыты, #166 закрыт
  после создания `oauth-worker-tool`. Статус: **exchange-часть
  подтверждена** — воркер задеплоен и проверен, а живой вход владельца
  2026-12-17 (§8.4) прошёл через обмен code→token: секреты
  `GITHUB_CLIENT_ID`/`GITHUB_CLIENT_SECRET` заданы и рабочие (значения
  owner-only и не читаются; наличие подтверждено и кодом 400 на пустой
  POST). Остаются `namespace_id`/Workers Builds secrets (строка 18) и
  UVA-7. (Снимок на 2026-12-12, вечер,
  до последующих закрытий: задачи консоли #65 — done (PR `fah-console#6`
  merged, закрыта `harness:done`), #80 — закрыт; #66 — dry-run per-issue
  (`1adfd71`) снял конфликт: publish resume, runs success 11:36, PR#7 на
  merge.)

### 8.4 Критерий готовности OAuth-входа

Живой вход владельцем: live URL → «Войти через GitHub» → redirect на
github.com → callback → консоль открылась с сессией владельца; ошибки API
401/403 показываются, а не маскируются (критерий спринта §4 для #74).
**2026-12-17:** владелец подтвердил живой вход («работает, входил
неоднократно») — критерий выше выполнен, включая обмен code→token:
секреты воркера заданы и рабочие (значения owner-only, не читаются).
Остаются `namespace_id`/Workers Builds secrets (deploy-гигиена, строка 18
инвентаря) и UVA-7 (authorized-путь без создания репо) — см. инвентарь
ниже.

## 9. Переименование `core`/`work`/`console` → `fah-core`/`fah-work`/`fah-console` (CV156)

**Актуально 2026-12-15:** переименование репозиториев на GitHub уже выполнено
(проверено через API: `fah-core`/`fah-work`/`fah-console` отдают 200, прежние
`harness-*` → 301; Pages-адреса при этом не редиректят — живые
`/fah-console/`, `/fah-chronicle/`, прежние `/harness-*/` → 404). Раздел ниже —
историческая процедура, сохранена как журнал.

Статус: `harness-console` → `fah-console`
(каноническое имя — `fah-console`; старое `harness-console` редиректит на
новое). Для `fah-core`/`fah-work` rename в `fah-*` был выполнен
2026-12-14, но на окно восстановления trusted merger имена core/work были
временно возвращены в `harness-core`/`harness-work`; после завершения окна
выполнен обратный rename в `fah-core`/`fah-work`. Сейчас канонические
имена — `fah-*`, старые имена редиректят на новые. Миграция
Pages/`base_path`/callback консоли **выполнена**: `fah-console#21` смержен
2026-12-15 (main `67716b4549b2`), `BASE_PATH`/`LIVE_URL` в `src/config.ts` =
`/fah-console/` и `https://free-autonomy-harness.github.io/fah-console/`;
deploy-workflow на merge-SHA зелёный. Живая страница `…/fah-console/` отдаёт
200 и ссылается на ассеты `/fah-console/assets/*` (200), старый
`…/harness-console/` — 404 (Pages сам не редиректит). Манифест в `fah-core`
main совпадает: `fah-core#258` смержен 2026-12-15T05:20:17Z (merge
`7a6bacbb78f7b9721e44aa762c36c829c6a2baf9`), `targets/console.yml` уже
`url` `…/fah-console/` и `base_path` `/fah-console/`. Живой вход
владельца подтверждён 2026-12-17 (§8.4) — обмен code→token работает;
owner-only остаются значения секретов воркера, `namespace_id` и Workers
Builds secrets (инвентарь ниже). Ранее уже
были переименованы `fah-connection`,
`fah-chronicle`, `fah-verify`, `fah-manage-settings`; пользовательский `fain`
не переименовывается. Сейчас канонические имена для всех трёх —
`fah-core`/`fah-work`/`fah-console`; старые `harness-core`/`harness-work`/
`harness-console` редиректят на новые.
Применять переименование **только вне активных agent/publish прогонов**.

Публичная процедура (не зависит от локального файла или machine-specific
пути):

1. **pre-check**: в task-репозитории core нет открытой issue с меткой
   `harness:active`; при наличии — остановиться и выбрать другое окно;
2. **API rename**: для консоли rename уже выполнен
   (`harness-console` → `fah-console`); для core/work rename в `fah-*` был
   выполнен 2026-12-14, но на окно восстановления trusted merger имена
   core/work были временно возвращены в `harness-core`/`harness-work`;
   после завершения окна выполнен обратный rename
   (`harness-core` → `fah-core`, `harness-work` → `fah-work`;
   `PATCH /repos/{owner}/{repo}`; это отдельные rename — console не следует
   из core/work). Сейчас канонические имена — `fah-*`, старые имена
   редиректят на новые. Для консоли Pages-site переехал: `url` =
   `https://free-autonomy-harness.github.io/fah-console/`, `base_path` =
   `/fah-console/`, callback (`redirect_uri` от `BASE_PATH`) мигрирован
   вместе с `fah-console#21` (main `67716b45`, 2026-12-15); манифест
   `targets/console.yml` в `fah-core` main совпадает (`fah-core#258`, merge
   `7a6bacbb`); старый `…/harness-console/` даёт 404, Pages сам не
   редиректит. Живой вход владельца подтверждён 2026-12-17 (§8.4) — обмен
   работает; owner-only остаются значения секретов воркера и
   `namespace_id`/Workers Builds secrets (инвентарь);
3. **точечное обновление ссылок**: заменить старые имена на канонические
   `fah-*` в `fah-core`, `fah-work`, `fah-console`, `fah-verify`,
   `fah-manage-settings`;
   не делать слепую замену в immunity-тестах и других намеренных исключениях;
   одновременно обновить token scopes (`repositories:` в App-манифестах и
   workflow) и Pages `url`/`base_path`;
4. **тесты** всех пяти репозиториев — переходить к коммитам только при зелёных
   результатах; команды различаются по стекам:
   - Python-репозитории (`fah-core`, `fah-work`, `fah-verify`,
     `fah-manage-settings`): `python -m unittest discover -s tests`;
   - `fah-console` (Node/Vite, не Python): `npm ci && npm run typecheck &&
     npm run test:coverage && npm run build` (scripts `typecheck`,
     `test:coverage` и `build` — из `package.json` репозитория);
5. **коммиты и push**: точечные коммиты в каждом репозитории, затем обновить
   `git remote set-url` в локальных клонах и README, где указан временный
   remote.

Шаги 2–5 выполняются владельцем только в согласованное окно; документация не
зависит от наличия локального вспомогательного скрипта.

## 10. Пилот freellmapi — failover между LLM-провайдерами (opt-in, `llm: freellmapi`)

Статус: **готово к pilot** (код смержен 2026-12-12, CV173: core `e9b2291`,
work `6631c28`; тесты work 462/462 OK). Smoke роутера был (fah-core#303 закрыт);
end-to-end chat доказан 2026-12-22 (fah-work#100 merged 2026-12-23,
`runbooks/freellmapi-runner-smoke.md` → SMOKE-OK; fah-core#323 закрыт COMPLETED).
Запускать по шагам ниже.

**Зачем.** Боль харнеса — NVIDIA NIM отвечает 429/503, агенты зависают на
модельном вызове (дальше их снимает idle-watchdog, §6). [freellmapi](https://github.com/tashfeenahmed/freellmapi)
— локальный OpenAI-compatible роутер (`http://localhost:3001/v1`) с failover
при 429/5xx между free-провайдерами (NVIDIA, Z.ai/GLM, Mistral, Groq, Cerebras,
DeepSeek), единый unified key, ключи провайдеров зашифрованы в SQLite на хосте.
Внедряем **opt-in**, не глобально: маркер в теле issue / флаг в A/B.

**Важно о границах (чтобы не было недоразумений).** freellmapi — **не
самостоятельный LLM-провайдер**: каталог моделей и маршрутизация (включая
failover при 429/5xx) встроены в локальный роутер, но сами free-tier квоты
предоставляют **внешние провайдеры** — доступны «whichever providers you've
added keys for» (по README; Quick start требует добавить provider keys).
Unified freellmapi key открывает доступ к локальному роутеру и **не заменяет
upstream keys**. Второй parallel slot при этом не создаётся (слоты считаются
по NVIDIA-ключам через `HARNESS_KEY_SLOTS` + `NVIDIA_API_KEY_1..N`, к
freellmapi это не относится). При **одном-единственном NVIDIA-ключе** failover
не сработает (направлять некуда) и практической выгоды почти нет — запросы
просто уйдут в NVIDIA. Для pilot нужен **минимум один независимый не-NVIDIA
провайдер** (Groq / Cerebras / Z.ai / Mistral / OpenRouter), лучше **2–3**:
тогда ценность роутера — объединение квот нескольких бесплатных провайдеров и
failover между ними. До их заведения прямой NVIDIA-путь проще (меньше moving
parts, тот же effective лимит).

### Как это устроено (по коду, `e9b2291` core / `6631c28` work)

- **Маркер.** Строка `llm: freellmapi` в теле issue (целая строка; регистр,
  пробелы и обратные кавычки — ок). `core / dispatch` (`scripts/dispatch.py`,
  `issue_llm`) при диспетче передаёт `llm=freellmapi` во вход `work / agent`.
  Без маркера — прежний NVIDIA-путь, ничего не меняется.
- **`work / agent`** (`agent.yml`): при `llm=freellmapi` env на шаге агента —
  `HERMES_BASE_URL` = output шага роутера (`http://<docker-gateway>:3001/v1`,
  если `HARNESS_FREELLMAPI_BASE_URL` пуст/loopback), иначе repo variable
  `HARNESS_FREELLMAPI_BASE_URL`; `FREELLMAPI_KEY` = output unified key шага
  роутера или secret `FREELLMAPI_KEY`; `HERMES_CHAIN_FILE` = repo variable
  `HARNESS_FREELLMAPI_CHAIN_FILE` (default
  `scripts/model_chain.freellmapi.json`). Без маркера/input все три пустые —
  поведение побайтово прежнее.
- **`run_chain.py`**: без `HERMES_BASE_URL` — прежние nvidia-маршруты. С ней
  провайдеры `freellmapi`/`openai` в цепочке валидны (model — свободный id
  роутера, `key_env` — любой ключ из окружения); Hermes вызывается с
  `--provider custom --base-url <url>`; для `host.docker.internal` добавляется
  `--add-host=host.docker.internal:host-gateway`; в env контейнера и
  egress-скрипта прокидываются `HERMES_BASE_URL`, `OPENAI_BASE_URL`,
  `OPENAI_API_KEY` (значение = ключ маршрута).
- **Preflight** (`preflight_once.py`): без `HERMES_BASE_URL` — как раньше,
  NVIDIA API; с ней — `POST <base>/chat/completions`, ключ: `FREELLMAPI_KEY`,
  иначе `NVIDIA_API_KEY`; для прямых провайдеров `HARNESS_PREFLIGHT_KEY_ENV`
  задаёт единственную `key_env` маршрута.
- **Egress-allowlist** (`egress-allowlist.sh`): дополнительно разрешён только
  `host:port` из `HERMES_BASE_URL`.
- **Subagent-монитор** (`run_agent.sh`): при `HERMES_BASE_URL` стартует через
  тот же роутер (`--base-url`, ключ `FREELLMAPI_KEY`; override
  `HERMES_SUBAGENT_BASE_URL`).
- **Цепочка по умолчанию** `scripts/model_chain.freellmapi.json`: одна запись
  `freellmapi-auto`, `provider: freellmapi`, `model: "auto"` (роутер сам
  выбирает модель), `key_env: FREELLMAPI_KEY`. Model id брать из
  `GET <base>/v1/models`; конкретные id при необходимости прописываются в этот
  файл или в свою цепочку через `HARNESS_FREELLMAPI_CHAIN_FILE`.

### Что завести в `fah-work`

| Где | Имя | Значение |
|---|---|---|
| repo variable | `HARNESS_FREELLMAPI_BASE_URL` | URL внешнего роутера с `/v1` (напр. `https://<host>/v1`); при пустом/loopback значении workflow сам поднимает FreeLLMAPI в Docker на runner'е и берёт URL шага роутера |
| repo secret | `FREELLMAPI_KEY` | unified key роутера; любая непустая строка подойдёт, если роутер без auth |
| repo variable (опционально) | `HARNESS_FREELLMAPI_CHAIN_FILE` | путь к своей цепочке; default `scripts/model_chain.freellmapi.json` |

### Шаги владельца (pilot)

**Важно: при пустом/loopback `HARNESS_FREELLMAPI_BASE_URL` workflow сам
поднимает роутер в Docker на runner'е** (`HERMES_BASE_URL` берётся из output
шага роутера). Публичный HTTPS endpoint нужен только для внешнего роутера.
Варианты:
- **VPS / Fly.io / Render** — поднять Docker там, получить публичный HTTPS URL;
- **Cloudflare Tunnel** на своей машине — `cloudflared tunnel` → публичный
  `https://<...>.trycloudflare.com` (или свой hostname) → проброс на
  `localhost:3001`. Подходит, если нет VPS.

1. Установка: `curl -fsSL https://freellmapi.co/install.sh | bash`
   (нужен Docker или Podman + Compose; роутер слушает 127.0.0.1:3001 на хосте).
2. Внешний доступ (только если нужен внешний роутер): VPS
   (`HOST_BIND=0.0.0.0` + reverse proxy HTTPS) или Cloudflare Tunnel на
   `localhost:3001`.
3. Dashboard `http://localhost:3001` (или публичный URL) → добавить upstream
   ключи провайдеров (README: доступны «whichever providers you've added keys
   for»). **Порог входа: минимум один независимый не-NVIDIA ключ** (Groq /
   Cerebras / Z.ai / Mistral / OpenRouter), лучше 2–3 — тогда работает
   объединение квот и failover. Только с `NVIDIA_API_KEY` failover некуда
   делать — практической выгоды почти нет и parallel slot не добавляется; в
   таком конфиге честнее остаться на прямом NVIDIA-пути (шаг 0: ничего не
   поднимать). Unified key (шаг 4) — это доступ к роутеру, он upstream keys не
   заменяет.
4. Unified key взять на странице Keys дашборда — им ходят агенты.
5. **Регистрация в freellmapi не нужна** (локальный аккаунт); регистрации нужны
   только у самих провайдеров ключей (Groq, Cerebras, …).
6. `GET https://<публичный-host>/v1/models` → снять model id; при желании
   прописать конкретные id в `scripts/model_chain.freellmapi.json` вместо
   `auto` (PR в `fah-work`).
7. Завести в `fah-work` variable `HARNESS_FREELLMAPI_BASE_URL` и secret
   `FREELLMAPI_KEY` (таблица выше).
8. Тестовая issue с маркером `llm: freellmapi` в теле → дальше обычный путь
   dispatch → agent → verify → merge. Признак, что пошло через роутер: в
   командной строке Hermes `--provider custom --base-url ...`, в логах
   preflight — `OpenAI-compatible API`.

### Opt-in для A/B

- `llm: freellmapi` в теле issue — то же самое, что для обычной задачи:
  dispatch прокинет `llm=freellmapi`.
- `ab_batch.py` принимает `--llm freellmapi` (локально:
  `python scripts/ab_batch.py --llm freellmapi ...`) и поле `llm` у пары в
  манифесте (применимо к `pairs` и к `new_pairs`; значение у пары важнее
  глобального). Значение прокидывается в `agent.yml`; **новые issue,
  созданные батчем, получают маркер `llm: freellmapi` в теле автоматически**;
  `llm` попадает в отчёт.
- В workflow `core / ab-batch` input `llm` теперь есть (проверено в коде
  2026-12-22): choices `freellmapi`; пусто = обычный путь (NVIDIA); поле `llm`
  в манифесте пары (`scripts/ab_batch.yml`) по-прежнему переопределяет input.
- A/B pin (`model_route` + `HERMES_DISABLED_ROUTES`, §5) совместим: failover
  strict — только внутри группы одной модели.

### Откат и риски

- Откат для одной issue: убрать маркер из тела (или `/harness retry` после
  правки) — задача пойдёт прежним путём. Для A/B — убрать `llm` из манифеста
  / запустить без `--llm` (или `--llm ""`).
- Глобальный откат: удалить `HARNESS_FREELLMAPI_BASE_URL` и `FREELLMAPI_KEY`
  (или очистить их) — поведение побайтово прежнее.
- Риски: ещё один moving part (Docker роутера на хосте владельца); free-tier
  лимиты и качество доп. провайдеров; unified key лежит на хосте владельца.
  Помним: freellmapi — роутер с встроенным каталогом/маршрутизацией, а не
  самостоятельный LLM; квоты дают внешние провайдеры, и без независимых
  не-NVIDIA ключей failover не работает, квоты не объединяются, второй
  parallel slot не появляется — по сути запросы уходят лишь в NVIDIA.

### Покрытие моделей нашего стека

| Модель | Через freellmapi |
|---|---|
| GLM-5.3-flash | ✅ 4 провайдера |
| MiniMax M3.1 | ✅ |
| Mistral Large 4 | ✅ |
| Nemotron Super VL | ✅ 1 провайдер |
| DeepSeek | ✅ |
| Inkling / Kimi | ❌ — маршруты придётся менять или оставить на прямом NVIDIA |

## Резюме в пяти строках

- Начинайте с `fah-core#15`: дайджест и «Итог:» показывают состояние без чтения кода.
- Лейбл issue отвечает на «что с задачей», progress-комментарий — «на каком шаге и почему».
- `HARNESS_PAUSED` останавливает очередь. Dry-run выбирается тремя разными
  способами: лейбл issue, `HARNESS_DRY_RUN_ALL` (все issue) или
  `HARNESS_DRY_RUN` (только A/B issue). `core / resume` сбрасывает
  `HARNESS_DRY_RUN` и снимает per-issue лейбл у возвращённых задач, но не
  `HARNESS_DRY_RUN_ALL`.
- Для Harness² нужны `HARNESS_OPERATOR`, обязательный секрет `REVIEWER_APP_ID`
  (fallback на org `APP_ID` запрещён, fail-closed) и права App; ключ ревьюера —
  через `review.key_chain`; для fain секреты необязательны.
- Память оставляем, но retrieved по умолчанию выключен до расширенного A/B минимум на 10 парах.


---

# Что остаётся руками (инвентарь P4.3)

> Сверено 2026-12-19 с источниками: OWNER_MEMO (сводка решений владельца),
> LAWS L5/L9, MAIN_PLAN §P1/P2, POLICY_CLEANUP, диагностика kiwi,
> OAuth live-smoke, HARNESS_YML §11, PROXY_V1 §15, VECTOR_MEMORY §9, плюс
> доки fah-docs/fah-core/fah-manage-settings/dev-oauth и workflow'ы,
> которым нужны App/org/secret-права. Живое состояние побеждает любой пункт
> ниже.
>
> Правило раздела: в регулярном цикле
> **daily → dispatch → agent → publish → verify → done** оператор не нужен.
> Всё, что ниже, — либо разовая настройка, либо реакция на сбой, либо
> сознательное «право вето» владельца.

В регулярном цикле харнеса оператор не нужен: задачи берутся, код пишется,
проверяется и сливается без человека. Ниже — все ручные шаги владельца из
планов, доков и workflow'ов: что именно нужно (право/секрет/переменная/
UI-щелчок), где это настраивается, кто это делает, что шаг разблокирует и
ровно один класс:

- **API-невозможно** — навсегда руками: GitHub/провайдер/Cloudflare не дают
  сделать это через API (права и установка App, приватные ключи, секреты,
  environment-настройки, OAuth App, `namespace_id`). Инструкция «что
  нажать» обязательна. Один и тот же пункт бывает API-невозможным только для
  текущего способа: например, `build_type=workflow` ставится PAT'ом, но не
  App-токеном.
- **автоматизируемо** — технически можно убрать доверенным шагом; путь
  автоматизации назван, кандидат стоит в очереди ниже.
- **сделано** — шаг больше не нужен: закрыт автоматизацией, fallback'ом,
  живым прогоном или решением владельца.

После каждого живого прогона классы пересматриваются; «частично» как класс
не используется. Где API технически умеет, но политика (LAWS) запрещает
агенту, класс тоже **API-невозможно** — это навсегда ручное действие
владельца, а не технический долг.

**Правило-следствие (P4.3).** Расхождение отчётности (счётчики дайджеста не
равны спискам, токены = 0 при наличии usage, «создано 6, закрыто 9, а в
списке 5») — это баг, а не косметика: он закрывается регрессионным тестом
согласованности, а не точечным фиксом. Валидатор progress/state-комментариев
уже работает в `core / health` (`core/scripts/progress_check.py`); регресс
чисел дайджеста против списков — кандидат «Регресс согласованности отчётности»
ниже.

## Инвентарь

Кто: во всех строках действующее лицо — владелец (`LAWS` L5/L10: агенты и
нода B этих шагов не делают); исключений на 2026-12-19 нет. Секреты названы
только именами.

| № | Что именно | Где и что нажать | Кто | Разблокирует | Класс | Факт |
|---|---|---|---|---|---|---|
| 1 | Право Admin App `free-autonomy-harness-settings`: `Pull requests: write` | Org → Settings → GitHub Apps → `free-autonomy-harness-settings` → Repository permissions → Pull requests = Read and write | владелец | merger мета-правок, update-branch, `manage / spec-merge` | сделано | Владелец, 2026-12-06; run `47627002710` — update-branch перестал давать 403 |
| 2 | Право Admin App: `Checks: read` (write не нужен) | там же → Checks = Read (уже выдано) | владелец | merger читает check run `meta-review` на head SHA | сделано | `checks: read` в `default_permissions` и `required_permissions` (`fah-manage-settings/bootstrap/app-manifest.yml`); подтверждено живым merge (run `48067435843`, `manage / harness-edit-merge`, 2026-12-08). `Checks: write` нужен App ревьюера (строка 3), Admin его только читает |
| 3 | Права bot-App `free-autonomy-harness-bot`: `Checks: write`, `Pull requests: write` | Org → Settings → GitHub Apps → `free-autonomy-harness-bot` → Repository permissions | владелец | ревьюер мета-редактора (`meta-review`) | сделано | 2026-12-08: checks поднят read→write после run `48052221458` («permissions … not granted to this installation») |
| 4 | Установка bot-App на новый target-репо | Settings → Install App → `free-autonomy-harness-bot` → выбрать репозиторий | владелец | действия work/verify-агента в новом target | API-невозможно | Текущий набор покрыт (2026-12-08). Покрытие печатает `core / app-check` (`GET /installation/repositories`) |
| 5 | Org-секреты `APP_ID` + `APP_PRIVATE_KEY` (fah-core/fah-work/fah-verify) и ротация ключа | GitHub App → Generate private key → `gh secret set APP_PRIVATE_KEY < key.pem --org OWNER --repos …`; имена org-level, видимость All repositories | владелец | App-токены dispatch/publish/verify | API-невозможно | Заведены (bootstrap). Приватный ключ отдаёт только UI GitHub; значения в доках не хранятся |
| 6 | Org-секреты `MANAGE_APP_ID` + `MANAGE_APP_PRIVATE_KEY` (fah-manage-settings) и ротация | `fah-manage-settings/README.md` шаг 3: App по манифесту → `.pem` → `gh secret set …` | владелец | Admin App: merger, settings, repo-new | API-невозможно | Заведены; App установлен, installation id не публикуется |
| 7 | Org-секрет `NVIDIA_API_KEY` (selected: fah-work, fah-verify, fah-core) и ротация | Settings → Secrets → Actions (org или fah-work) | владелец | модель агента, `meta-review`, LLM-triage в `core / dispatch` | API-невозможно | fah-work/fah-verify работают; fah-core обязан быть в selected для triage; выдача core владельцем 2026-12-11 |
| 8 | `REVIEW_API_KEY` (fah-verify) | — | владелец | явный override ключа ревьюера | сделано | Не нужен по умолчанию: ключ ревьюера берёт декларативная цепочка `review.key_chain` (`nvidia_key.py --chain review`; Q2: `VERIFY_NVIDIA_API_KEY` / чётные `NVIDIA_API_KEY_2..16`); явный `REVIEW_API_KEY` — только override; org `NVIDIA_API_KEY` (Q1) не подставляется (`fah-verify/.github/workflows/meta-review.yml`, шаг «Select reviewer key (declarative chain)») |
| 9 | `REVIEWER_APP_ID` (fah-manage-settings) | — | владелец | числовой ID App ревьюера | сделано | Обязателен: fallback на org `APP_ID` запрещён, preflight merger'а падает fail-closed без секрета; merger сверяет ID с `MANAGE_APP_ID` (CV122), а `verify / meta-review` требует `vars.EXPECTED_REVIEWER_APP_ID` (`fah-manage-settings/.github/workflows/harness-edit-merge.yml`; `fah-verify/.github/workflows/meta-review.yml`) |
| 10 | Org-секрет `KIWI_API_KEY_1`: перевыпустить upstream-ключ в llm.kiwi и заменить | chat.llm.kiwi → новый ключ → org Settings → Secrets and variables → Actions → обновить `KIWI_API_KEY_1` | владелец | `provider-smoke providers=kiwi` и kiwi-маршруты | API-невозможно | 2026-12-17: HTTP 403 `auth_failed` стабильно с 2026-12-14 (run `49999774362`); код-фикс не нужен |
| 11 | Org-секреты провайдеров `*_API_KEY_1..N` и `HARNESS_KEY_SLOTS` | org Settings → Secrets → Actions; Variables → `HARNESS_KEY_SLOTS` | владелец | параллельные слоты (1 ключ = 1 слот) и provider-smoke | API-невозможно | Сейчас `HARNESS_KEY_SLOTS=1` (`fah-manage-settings/harness.yml`, scope fah-work). Не включать N без N реальных ключей |
| 12 | Environment `memory-publish` в fah-shell: branch policy только `main`, reviewers, секреты `APP_ID`/`APP_PRIVATE_KEY` на уровне environment | fah-shell → Settings → Environments → `memory-publish` | владелец | безопасный dispatch `memory-publish.yml` (доверенная публикация памяти) | API-невозможно | Pending (T24; `SHELL_MEMORY_HARDENING.md` §2). Environment-настройки задаёт только владелец (`LAWS` L5) |
| 13 | OAuth App `fah-console`: создать в UI, публичный `clientId` | GitHub → Settings → Developer settings → OAuth Apps → New OAuth App | владелец | вход через GitHub в fah-console | сделано | App создан 2026-12-11 (#81), clientId есть. Client Secret — только в exchange-сервисе, не в Pages/репо |
| 14 | OAuth App: Authorization callback URL = `https://free-autonomy-harness.github.io/fah-console/` | OAuth App → Authorization callback URL (Homepage URL тот же) | владелец | redirect после authorize (иначе «redirect_uri is not associated») | сделано | 2026-12-17 владелец подтвердил живой вход («работает, входил неоднократно»). До фикса был зарегистрирован старый `/harness-console/` |
| 15 | Ввод `clientId` + `exchangeUrl` в браузере (`oauth:app-config` в localStorage) | страница входа консоли; полный URL воркера вида `https://<worker>.workers.dev/exchange` | владелец | завершение authorization-code flow | API-невозможно | В браузере владельца настроено; другой браузер/профиль = повторить (значения только в localStorage) |
| 16 | Worker `oauth-worker-tool`: deploy и `ALLOWED_ORIGIN` | `wrangler deploy`; `ALLOWED_ORIGIN` в `wrangler.toml` = `https://free-autonomy-harness.github.io` | владелец | exchange endpoint консоли | API-невозможно | Задеплоен 2026-12-15 (`oauth-worker-tool#5` merged, main `1477fbcc`); live: `OPTIONS /exchange` origin консоли → 204, чужой origin → 403 |
| 17 | Worker secrets `GITHUB_CLIENT_ID` + `GITHUB_CLIENT_SECRET` | `npx wrangler secret put GITHUB_CLIENT_ID` / `… GITHUB_CLIENT_SECRET` (dashboard → Worker → Settings → Variables and Secrets) | владелец | обмен code→token | API-невозможно | 2026-12-15: `POST /exchange {}` = 500 `server_misconfigured`; позже пустой POST = 400 `code_and_redirect_uri_required` (§8.3) — по коду 400 означает, что env-секреты на тот момент были заданы. 2026-12-17: живой вход владельца подтвердил, что обмен работает. Значения owner-only и не читаются; имена снимает `npx wrangler secret list` владельца |
| 18 | `namespace_id` воркера (настоящий вместо placeholder `918273645`) и Workers Builds secrets | Cloudflare dashboard / `wrangler` | владелец | корректный deploy/билд воркера | API-невозможно | Pending (OWNER_MEMO §B). Merge `oauth-worker-tool#7` этим не блокируется |
| 19 | UVA-7: authorized-путь без создания репо (живой вход владельца подтверждён 2026-12-17; осталась проверка этого пути) | консоль, браузер владельца | владелец | приёмку консоли (UVA) | API-невозможно | Гостевой путь подтверждён (UVA-5/6); authorized-путь pending |
| 20 | Переменная `HARNESS_OPERATOR` (fah-manage-settings, repo или org) = GitHub-логин владельца | Settings → Variables → Actions | владелец | ручной запуск `manage / harness-edit-merge` (actor-гейт) | сделано | Задана; конкретный логин в публичных доках не приводится |
| 21 | Переменная `REVIEW_MODEL` (fah-verify + fah-manage-settings) | Settings → Variables → Actions | владелец | рабочую модель ревьюера | сделано | `z-ai/glm-5.3-flash` (2026-12-11). Временные переключения восстанавливать (`LAWS` L6) |
| 22 | Runtime-переменные и kill switches: `HARNESS_PAUSED`, `HARNESS_DRY_RUN`, `HARNESS_DRY_RUN_ALL`, `WATCHDOG_MINUTES`, `HARNESS_ACTIVE_IDLE_MINUTES`, `HARNESS_PROBE_BUDGET`, `HARNESS_META_EDIT_PAUSE` | Settings → Variables → Actions (fah-core / fah-manage-settings / target) | владелец | паузу, dry-run, watchdog, бюджеты, вето на merge мета-правок | автоматизируемо | Частично уже само: `core / resume` снимает `HARNESS_PAUSED`/`HARNESS_DRY_RUN` и сбрасывает счётчики, но не трогает `HARNESS_DRY_RUN_ALL`. Путь: входы resume/`manage / settings` по манифесту — кандидат «Runtime-переменные по манифесту» |
| 23 | Право Admin App на org Variables и решения HARNESS_YML §11 (хранение индекса, копии vs runtime fetch, номер audit-issue) | Org → Settings → GitHub Apps → права; ответы владельца по §11 | владелец | управление org-переменными по `harness.yml` (сейчас scope=repo, org-записи BLOCKED) | API-невозможно | Снимок v1.1: default scope repo; org-записи строго BLOCKED до права и решения |
| 24 | PAT с правом Pages для `build_type=workflow` нового target-сайта | Создать PAT; `PUT /repos/OWNER/REPO/pages` `{"build_type":"workflow"}`; дальше сайт держит `manage / settings` | владелец | deploy Pages из Actions для нового target | API-невозможно | Текущие target'ы сделаны (CV95 = PARTIAL; App → `POST /pages` 403 run `47560168121`, `GITHUB_TOKEN` → `PUT /pages` 403 run `47558712228`). Служебным leaf не нужен (`template=leaf`) |
| 25 | Ручной approve/merge kernel-PR только при недоступности контура (fallback `harness:needs-approval`) | PR в fah-core → merge вручную | владелец | merge, если доверенный контур недоступен | сделано | В регулярном цикле шаг не нужен: автономный контур подтверждён live (CV154, `fah-core#59`, 2026-12-11). Fallback оставлен сознательно как реакция на сбой, не регулярный шаг (владелец 2026-12-11: автоматизируется не approve, а независимое ревью + доверенный merge) |
| 26 | Повтор упавшей задачи: `/harness retry` в issue и глобальный `core / resume` | комментарий в issue или Actions → `core / resume` | владелец | возврат failed/blocked/dry-run в очередь | автоматизируемо | Инструмент есть. Путь: авто-retry с backoff и лимитом в `core/scripts/dispatch.py` — кандидат «Авто-retry» |
| 27 | Лейбл `allow-deps` (`harness:needs-labels`) | лейбл в issue → повторный publish с тем же `run_id` | владелец | прохождение guard на правках зависимостей | сделано | Уже авто по телу задачи (CV141): явное намерение оператора в теле выдаёт allow-deps само. Путь не нужен; остаточный ручной случай — только когда тело задачи не просило правки deps |
| 27a | Лейбл `allow-tests` (`harness:needs-labels`) | лейбл в issue → повторный publish с тем же `run_id` | владелец | прохождение guard на правках тестов | автоматизируемо | Анти-чит вето: агент не должен ослаблять тесты сам. Путь: `auto_labels` target-манифеста — кандидат «Авто-approve allow-tests» по явным правилам манифеста, не «разрешить всё» |
| 28 | Блок нового репо в `fah-manage-settings/settings.yml` (protection + `pages`) | PR в fah-manage-settings вручную | владелец | protection и Pages нового target | API-невозможно | Не по API, а по политике: репо иммунно для агента. Манифест `core/targets/<alias>.yml` уже регистрируется сам (`core / target-register`); `apply_pages` новый репо не покрывает |
| 29 | Закрытие superseded PR/issues | UI GitHub / `gh pr close`; список ведёт владелец, live API побеждает | владелец | освобождение зон merge и чистый реестр | API-невозможно | 2026-12-22 live API: из прежнего списка открытых больше нет: fah-shell#22, fah-verify#26 и fah-manage-settings#120 merged, fah-manage-settings#107 закрыт без merge; core#269/#270 и manage#1 merged. Полный список в `BACKLOG_CONSOLIDATED.md` §5. `LAWS`: закрывает только владелец |
| 30 | Чистка дублей issue, PR-сирот и веток | UI GitHub | владелец | чистый реестр | API-невозможно | 2026-12-17: fah-core#92–#99 (дубли), 8 PR-сирот fain, 69 веток за merged PR. `LAWS`: действие владельца |
| 31 | Секреты target-проектов (fain/influencer Telegram и модельные ключи) и бот-админ канала | repo Settings → Secrets; Telegram → добавить бота админом | владелец | публикацию ленты/ответов target-проектов | API-невозможно | fain обязательных не имеет; influencer-секреты не заведены (2026-12-08). Детали — §3 |
| 32 | PROXY `fah-proxy` (PR0–PR5): отдельный GitHub App (Variables read, Secrets read/write, metadata read), установка, App ID, private key → Cloudflare; `OWNER_USER_ID`, `GITHUB_ORG`, `ALLOWED_ORIGIN`, allowlist, visibility, selected repo ids; Worker + Durable Object namespace, `wrangler deploy`, секреты `GITHUB_APP_PRIVATE_KEY`, `DEPLOYMENT_SALT`; live smoke | PROXY_V1 §15 (8 пунктов) | владелец | прокси secrets/variables для консоли и снятие owner-only с переменных | API-невозможно | Ждёт «go» владельца на PR0→PR5 и issue в `fah-proxy` (PROXY_V1 §18); открытые вопросы — allowlist и `SECRET_VISIBILITY` |
| 33 | Запуск мета-редактора `core / harness-edit` (ручной `workflow_dispatch`) | Actions → `core / harness-edit` → Run workflow (`lesson_id`, `component`, `patch_file`/`inline_diff`) | владелец | превращение нового урока в правку харнеса; ревьюер и merger дальше отрабатывают сами | автоматизируемо | 2026-12-08 (CV122) прогон был ручным: отправителя `repository_dispatch` типа `harness-edit` в коде нет (P-H2.2). Путь: авто-отправка dispatch после публикации урока (`core / lessons`, mode=publish) — кандидат «Авто-отправка `repository_dispatch` типа `harness-edit`» |

### Открытые вопросы владельцу (не шаги, а решения)

Эти пункты не получают класс: они меняют контракт или приоритет и ждут
ответа владельца. Живой реестр решений ведёт координатор (OWNER_MEMO); здесь
только те, что пришли из источников этого инвентаря 2026-12-19:

- **HARNESS_YML §11:** (1) org scope Variables; (2) где хранить индекс
  managed-переменных; (3) копии `harness.yml` по репо vs runtime fetch;
  (4) номер audit-issue.
- **VECTOR_MEMORY §9:** (1) источники v1; (2) место индекса; (3) критерий
  A/B в dry-run; (4) embedding-модель и hybrid по умолчанию.
- **PROXY_V1 §18:** окончательный allowlist `*_API_KEY_1..15`,
  `SECRET_VISIBILITY` (`all`/`selected`), sink аудита, точные JSON-ключи
  `permissions` на PR2.
- **Merge-политика:** R1/R2 depends-gate, R3 news resolver, verify cap,
  порядок `#17 → #20 → #12` (OWNER_MEMO §A).

## Чек-лист живых сценариев — разметка 2026-12-09

Тот же инвентарь, но по сценарию цикла: что происходит само, а где всё ещё
касание владельца. Разметка по живым прогонам и коду на 2026-12-09
(вечер; cleanup 28→9 ишью, chronicle автономна, sandbox/lab удалены).
Отметки: `[x]` + класс **сделано**; `[ ]` + **API-невозможно** или
**автоматизируемо** (ровно один класс на строку, как в инвентаре); у
каждого ручного пункта — почему руками и путь/гипотеза, как убрать
(гипотезы здесь только текстом: код в этом ишью не меняется).

### Dispatch и очередь

- [x] **сделано** — dispatch поднимается сам: cron `*/15` плюс события issue
  `labeled`/`closed` и `issue_comment` (`core/.github/workflows/dispatch.yml`);
  закрытие активной задачи освобождает слот сразу, ждать cron не нужно.
- [x] **сделано** — слоты ключей (CV136; выбор ключа по T107 — fah-work#144,
  merged 2026-12-26): dispatch сам считает ёмкость очереди
  (`core/scripts/dispatch.py:dispatch_slot_capacity` — по декларативным
  лимитам `providers.<p>.limit` / `HARNESS_KEY_LIMIT_<PROVIDER>` живых
  ключей; NVIDIA — 1 параллельный прогон на ключ, SubQ — лимит на ключ
  (5 задач); живых ключей нет → коридор `HARNESS_KEY_SLOTS`) и не пускает
  две задачи в одну concurrency-группу
  (`core/scripts/dispatch.py:key_slot` — serialization-токен `issue % N`).
  Сам ключ для issue-пути выбирает Q1-селектор —
  `work/scripts/key_slots.py select-queue --queue issue` (слот ключа в
  `agent.yml` — compat-вход для serialization, выбор ключа не он).
- [x] **сделано** — лейблы разрешений: `allow-deps` выдаётся сам по телу задачи,
  если та явно упоминает dependency-файлы (CV141,
  `core/scripts/common.py:auto_grant_labels`); на легитимных правках
  `package.json` лейбл `harness:needs-labels` больше не встаёт.
- [x] **сделано** — watchdog снимает зависший `harness:active` без участия человека:
  idle-watchdog по heartbeat после `HARNESS_ACTIVE_IDLE_MINUTES` (default 90,
  `7283d41`) плюс hard limit `WATCHDOG_MINUTES` (450) резервом; ставится
  `harness:failed`, слот освобождается.

### Retry

- [x] **сделано** (инструмент) — сам retry: один комментарий `/harness retry` в issue —
  команду разбирает dispatch (`apply_comment_command`), лейблы руками
  ставить и workflow запускать не нужно; dry-run-состояние игнорирует.
- [ ] **автоматизируемо** — решение «повторять ли»: после `harness:failed` никто не
  читает причину ошибки и не решает, осмысленно ли повторять — команда
  ждёт владельца. Гипотеза устранения: один автоматический retry с backoff
  внутри dispatch (счётчик уже есть в state-комментарии), с лимитом повторов
  и запретом для dry-run — кандидат «Авто-retry» в таблице ниже.

### needs-labels

- [x] **сделано** — `allow-deps` по телу задачи (CV141, см. выше).
- [ ] **автоматизируемо** — `allow-tests`: анти-чит гейт — агент не должен ослаблять
  защищённые тесты, поэтому лейбл ставит только оператор. Гипотеза:
  сознательно не убирать (это право вето по конструкции guard); сузить
  боль можно перечнем типовых тестовых путей в `auto_labels` манифеста
  target, чтобы guard останавливался реже (кандидат в таблице ниже).

### Approve/reject и merge

- [x] **сделано** — мета-правки Harness²: ревьюер-модель (approve/reject) и merger
  работают без человека (CV122), хроника мержит свой PR сама (CV121,
  cron ежечасно + `sync --merge`).
- [x] **сделано** — kernel-PR в core: `core/publish` dispatch'ит `meta-review`
  (независимый AI-ревьюер, fah-verify; ревьюер вне контура агента) и
  `manage / kernel-merge` (`fah-manage-settings`, доверенный мерджер). Merge
  только при зелёном `meta-review` на head SHA (App ревьюера), зелёных
  `harness/verify` + `external/verify` + нативном `test`, с выключенными
  kill switches; immune-пути (`manage-settings/`, `verify/`) при
  `immune_review.enabled=true` (default) требуют `Immune verdict: approve`
  Harness²-панели на exact head, при `enabled=false` — прежний hard ban
  (fah-verify#96, fah-manage-settings#676); rebase —
  один, с полным перезапуском гейтов и свежим вердиктом на новом head SHA.
  Выключатель: `HARNESS_KERNEL_AUTO_MERGE=false`. Fallback при недоступности
  контура (нет `VERIFY_REPO`/`VERIFY_TOKEN`/`MANAGE_TOKEN` или dispatch не
  ушёл) — прежний `harness:needs-approval`. Гипотеза 2026-12-10 «не
  автоматизировать сам approve» пересмотрена владельцем 2026-12-11:
  автоматизируется не approve, а независимое ревью + доверенный merge.
  Живой прогон подтверждён CV154 (`fah-core#59`, 2026-12-11).
- [ ] **автоматизируемо** — merge dry-run PR: решение «этот PR
  годится» принимает оператор (`core / publish` с `force_merge=true`),
  `core / resume` PR не мержит. Гипотеза: авто-merge dry-run PR после
  зелёного `external/verify` и вердикта тест-юзера — только для target без
  kernel-путей и с дневным лимитом; пока сознательно не делано.
- [ ] **автоматизируемо** — запуск мета-редактора `core / harness-edit`: отправителя
  `repository_dispatch` типа `harness-edit` в коде нет (P-H2.2), живой
  прогон CV122 был ручным. Гипотеза: после публикации урока
  (`core / lessons`, mode=publish) харнес сам шлёт dispatch в core по
  образцу `meta-review` — кандидат в таблице ниже.

### Вердикты

- [ ] **автоматизируемо** — done-вердикт тестирующего юзера (`work / test-user`):
  закрытие задачи решает человек, а не харнес — правило владельца, маркер
  `<!-- test-user:verdict -->` в дневник ставится руками. Гипотеза:
  авто-запуск `work / test-user` после merge с черновиком вердикта по
  `Done when` изначального ишью; финальное «done/continue» — по-прежнему
  за владельцем.

### Секреты

- [x] **сделано** — использование секретов: workflow читают org-секреты сами;
  `REVIEWER_APP_ID` — обязателен (fallback на `APP_ID` запрещён, preflight
  merger'а fail-closed), ключ ревьюера — декларативная цепочка
  `review.key_chain` (`nvidia_key.py --chain review`), явный `REVIEW_API_KEY`
  — только override — отдельные репо-секреты для Harness² заводить не нужно.
- [ ] **API-невозможно** — заведение и ротация секретов (`APP_ID` +
  `APP_PRIVATE_KEY`, `NVIDIA_API_KEY`, `MANAGE_APP_ID` +
  `MANAGE_APP_PRIVATE_KEY`): значения выдаёт GitHub/провайдер моделей в UI
  (файл `.pem`), через API создать нельзя. Гипотезы устранения нет — это
  постоянное «API-невозможно»; смягчение уже сделано (fallback на org).

### Variables

- [ ] **автоматизируемо** — постановка `HARNESS_PAUSED` / `HARNESS_DRY_RUN` /
  `HARNESS_DRY_RUN_ALL` / `WATCHDOG_MINUTES` /
  `HARNESS_ACTIVE_IDLE_MINUTES` / `HARNESS_PROBE_BUDGET`: значения меняются
  в UI Settings → Variables. Частично уже само: `core / resume` снимает паузу,
  сбрасывает `HARNESS_DRY_RUN` и удаляет per-issue лейбл `harness:dry-run`
  у возвращённых задач, но не меняет `HARNESS_DRY_RUN_ALL`; health печатает
  значения в сводке каждые 10 минут.
  Гипотеза: расширить `core / resume` входами (`--watchdog N`,
  `--probe-budget N`) или научить `manage / settings` править variables по
  манифесту — тогда UI-касание останется только для нештатных ситуаций.

### Создание репо

- [x] **сделано** — служебный лист: `manage / repo-new` (`template=leaf`) сам
  создаёт репо и включает Pages «Deploy from a branch» (CV123), protection
  подхватывается через `discover_repositories`.
- [x] **сделано** — новый target-проект, манифест: issue «создай репо» → triage →
  `manage / repo-new` → `core / target-register` открывает PR с
  `core/targets/<alias>.yml` + variable-мост `HARNESS_TARGET_<ALIAS>`, PR
  мержится штатным контуром (#88, `6039d97`); после merge мост удалить.
- [ ] **API-невозможно** — блок нового репо в `fah-manage-settings/settings.yml` (репо
  иммунно для агента — PR делает человек).

### Гигиена ишью и наблюдаемость

- [x] **сделано** — issues-cleanup закрывает хлам сам (cron 06:23 UTC ежедневно;
  живой прогон 2026-12-09: 28→9 ишью), каждое закрытие — с комментарием
  «почему».
- [x] **сделано** — `core / health` каждые 10 минут пишет сводку и с 2026-12-09
  сам проверяет progress/state-комментарии на взаимоисключающие
  утверждения (валидатор P4.3 «отчёт противоречит сам себе»,
  `core/scripts/progress_check.py`): противоречия — один комментарий в
  issue с маркером `harness-progress-check` + лог, падение цикла
  исключено (fail-soft).
- [ ] **автоматизируемо** — гигиена дневника: архивация `fah-core#15` запускается
  вручную (инпут `archive_days` в `core / daily`). Гипотеза: перевести в
  cron с тем же порогом дней — изменений кода почти нет, отдельное ишью.

## Автоматизируемо — кандидаты

Не «сделать», а конкретные пути, которые убирают ручной шаг. Приоритет — по
частоте и по риску. Кандидаты, закрытые автономным режимом, помечены.

| Кандидат | Что автоматизируем | Путь | Оценка риска | Куда в очередь |
|---|---|---|---|---|
| ~~Merge PR хроники~~ | ежедневный ручной merge в `fah-chronicle` | — | — | **закрыто** (CV121: cron ежечасно + `sync --merge`, свой PR мёржится сам) |
| Авто-отправка `repository_dispatch` типа `harness-edit` | ручной запуск мета-редактора `core / harness-edit` | после публикации урока (`core / lessons`, mode=publish) харнес сам шлёт dispatch в core по образцу, как `core / harness-edit` шлёт `meta-review` в fah-verify | средний: нужен белый список компонентов и тот же allow-list, что у merge-пути; иначе мета-правка может инициироваться без причины | P-H2.2; критерий приёмки — в публичном реестре возможностей |
| Смысловая сверка хроники с дневником | «файл дня не врёт» — сейчас проверяется только redact и идемпотентность | регресс согласованности: числа из файла дня == числа из дайджеста `core / daily` и issue за день (требование P4.3 и правило AGENTS.md про баги отчётности) | низкий: тест, а не изменение поведения | P4.3 (критерий приёмки) |
| Проверка прав `checks: write` | ручную проверку «а выдано ли право» после выдачи | `manage / app-permissions` уже снимает факт и пишет отчёт в дневник — не хватает явного «список недостающих прав → шаг оператору» в дайджесте | низкий: отчёт уже есть, нужен только формат | P4.3 / CV110 |
| Сверка покрытия bot-App по репо | ручную установку App на новый target | `manage / settings` (уже видит все репо установки) сверял бы список target'ов из `core/targets/*.yml` с фактом `GET /installation/repositories` и писал в дневник «App не установлен на <repo>» | низкий: только чтение | P4.3 |
| Авто-approve `allow-tests`/`allow-deps` по правилам target | ручное добавление лейблов guard'а | расширить `auto_labels` (как в `core/targets/sandbox.yml`) на остальные target по манифесту, чтобы guard не останавливал типовое изменение | средний: ослабляет guard ровно на перечисленные пути — правило должно быть явным в манифесте, не «разрешить всё» | P4.3 |
| Авто-retry упавшей задачи | ручной `/harness retry` | один автоматический retry с backoff внутри `core/scripts/dispatch.py` (счётчик уже есть в state-комментарии) | средний: риск цикла падений; нужен лимит и запрет для dry-run-состояния | P4.3 |
| Публикация активной конфигурации Harness² в дневник | ручную проверку «какие App/переменные сейчас активны» | fah-manage-settings публиковал бы в дневник факт (без значений секретов): какой App-ID используется как ревьюер, задана ли `HARNESS_OPERATOR`, какая `REVIEW_MODEL` | низкий: это идентификаторы и имена, не ключи; actor-гейт при этом не трогается | P-H2.7; критерий приёмки — в публичном реестре возможностей |
| Регресс согласованности отчётности | ручной разбор жалоб «счётчики не сходятся» | тест, который сверяет числа в дайджесте со списками (счётчики == списки, токены ≠ 0 при наличии usage) — это уже требование P4.3 | низкий: тест, а не изменение поведения | P4.3 (критерий приёмки) |
| Runtime-переменные по манифесту | ручную постановку `HARNESS_*`/kill switches в UI | расширить `core / resume` входами (`--watchdog`, `--probe-budget`) и/или управлять переменными через `manage / settings` по `harness.yml` (HARNESS_YML §11) | низкий: переменные уже читаются fail-closed, нужен явный allowlist управляемых имён | P4.3 / HARNESS_YML §11 |

## Шаблон новой строки

| № | Что именно | Где и что нажать | Кто | Разблокирует | Класс | Факт |
|---|---|---|---|---|---|---|
| <n> | <право/секрет/переменная/UI-щелчок> | <где в UI/API и что нажать> | владелец | <что станет возможно> | <ровно один: API-невозможно / автоматизируемо / сделано> | <дата и run id, или pending + источник> |

Правила заполнения:

- «Где и что нажать» — шаги, по которым это можно повторить без чтения
  кода; для «API-невозможно» инструкция обязательна;
- «Класс» — ровно один на строку; «частично» не используется;
- «Автоматизируемо» без названного пути и кандидата в таблице выше не
  пишется;
- «Факт» — с датой и run id, если был живой прогон; иначе `pending` и
  источник, без выдуманной даты;
- секреты — только именами, значения не попадают в доку ни в каком виде.

## Расхождения план↔код↔доки (зафиксировать, не чинить здесь)

1. ~~**Права App: README против журнала плана.**~~ **Исправлено 2026-12-10:**
   README обновлён по живым фактам (pulls — run `47627002710`, checks —
   merge run `48067435843`); окончательный факт добирает
   `manage / app-permissions`.
2. ~~**`core/docs/bootstrap.md` устарел по правам бота.**~~ **Исправлено
   2026-12-10:** checks write и установка App на все репо уже в документе,
   sandbox/lab заменены на target-репо, актуальные labels и первый push.
3. **PAT для Pages не упомянут в runbook §3.** Раздел 3 перечисляет секреты и
   права App, но разовый PAT-шаг (`build_type=workflow` для сайта, созданного
   `GITHUB_TOKEN`) там не описан, хотя он есть в плане (блок «Окружение vs
   harness», CV95 = PARTIAL). Для служебных листьев PAT больше не нужен
   (`template=leaf` сам включает Pages), для target-сайтов — нужен.
4. **План P4.3 говорит «approve на protected-пути», код — про kernel-пути
   core.** Guard помечает `requires_approval` для kernel-путей `core`
   (`core/targets/core.yml`) и для `.github/workflows/**` в `core`; в
   target-репо protected-путь approve'а не требует. Формулировка плана
   шире факта.
5. **Инвентарь сам по себе не закрывает P4.3.** Критерий приёмки P4.3 —
   чек-лист с разметкой **плюс** подтверждённый живой полностью автономный
   цикл **плюс** регрессия на «отчёт противоречит сам себе». Здесь есть
   только чек-лист; статус P4.3 остаётся `[ ]`.
6. **CV95 и план описывают создание Pages-сайта по-разному.** CV95: сайт
   создаёт scaffold (`configure-pages@v5`, enablement — живой run
   `47555813657`), а PAT нужен только для `build_type=workflow`. Блок
   «Окружение vs harness» в плане говорит «одноразовое создание Pages-сайта
   и `build_type` (PAT)». Фактически нужен только `build_type`.
7. **У мета-редактора нет автоматического триггера.** План P-H2.2 описывает
   доверенный процесс публикации памяти, но отправителя `repository_dispatch`
   типа `harness-edit` в коде нет (см. строку таблицы выше): живой прогон
   CV122 — ручной `workflow_dispatch`. До появления автоматического триггера
   запуск мета-редактора остаётся ручным шагом.
8. **CV118 (жизненный цикл SPEC) — PARTIAL:** правки 2026-12-08 (пересборка
   ветки снимка от base, честный комментарий о merge, привязка кодовых PR к
   задаче) ещё не прогонялись вживую — живого `work / test-user` с вердиктом
   `done` после правок не было. Это не ручной шаг владельца, но повод не
   считать цикл SPEC полностью закрытым.
9. **CV110 в реестре.** Табличная строка CV110 остаётся `PARTIAL` (append-only),
   но живой approve/reject зафиксирован отдельной записью реестра 2026-12-08
   (`CV110 → OK`, run `48052174129` → `48067435843` → merge; reject —
   PR `fah-work#3`). Переписывать табличную строку нельзя; вопрос закрыт.
10. ~~**Текст runbook §3 «Harness²» местами сбит.**~~ **Исправлено 2026-12-10:**
    восстановлено предложение о значении `HARNESS_OPERATOR` в §3.
11. **`core / app-check` нигде не упомянут в доках.** Это единственный
    workflow, печатающий фактический `GET /installation/repositories`
    (покрытие App), но ни runbook (§6 «с чего начать день»), ни план его не
    называют.
12. **Инвентарь отставал от контура владельца (2026-12-08 → 2026-12-19).**
    Сверка с OWNER_MEMO/LAWS L5/HARNESS_YML §11/PROXY_V1 §15/
    VECTOR_MEMORY §9 добавила пункты контура B: Environment
    `memory-publish`, `KIWI_API_KEY_1`, `namespace_id`/Workers-секреты
    воркера, провайдерные слоты, PROXY, закрытия superseded и чистку
    GitHub. Один класс на строку теперь обязателен; «частично» как класс
    убран.
13. **§8.4 против OWNER_MEMO 2026-12-17.** Раздел говорил «живой вход не
    подтверждён», владелец подтвердил вход 2026-12-17. Обновлено в
    §8.2/§8.4; UVA-7 (authorized-путь без создания репо) остаётся
    отдельным pending.
14. **«Не автоматизировано» ≠ «автоматизируемо».** P4.3 требует у ручного
    пункта путь автоматизации; старый инвентарь использовал «не
    автоматизировано». Теперь каждый такой пункт ссылается на кандидата
    в таблице «Автоматизируемо», иначе класс был бы голословным.
