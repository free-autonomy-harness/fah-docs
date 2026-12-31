# Architecture

Один issue = одна многошаговая задача. Состояние между прогонами хранится в
комментарии `<!-- harness-state v1 -->`, а накопленный код — в ветке
`harness/issue-N-continue`. Жёсткого лимита «N/7» больше нет: продолжение —
`harness:continue`, параллельная декомпозиция — саб-ишью. Каждая итерация с
изменениями даёт PR; verification-only задача может завершиться без PR, но её
финальный комментарий должен содержать отчёт агента и покрытие Done when.

## Роли

- `fah-work` — Hermes worker. Read-only checkout target, патч как artifact.
  GitHub-токен в контейнер не передаётся; контейнер получает только ключ
  выбранного маршрута.
- `fah-core` — диспетчер, guard/verify, PR, merge, revert. Единственный
  репозиторий с write/merge. **Все issues, очередь, саб-ишью и дневник живут
  здесь.**
- `fah-manage-settings` — отдельный Admin App для protection/Pages/создания репо;
  кода агента не получает и не пишет. Здесь же доверенные контуры merge:
  `manage / kernel-merge`, `manage / harness-edit-merge`,
  `manage / spec-merge`, `manage / manual-dev-merge`.
- `fah-verify` — независимый внешний проверяющий `external/verify` и
  `verify / meta-review`.
- `fah-shell` — Python/bash-оболочка рекурсии и анализа вокруг harness
  (Harness², `ab_report`, `probe_budget`, `candidate_report`), не target-код
  агента; задачи и надзор — в `fah-core` (`target:fah-shell`).
- `fah-docs` — документация harness (этот репозиторий).
- target (прод — `fain`, `console` (`fah-console`), `influencer`,
  `integrations` (`fah-connection`), `work`; `sandbox`/`lab` удалены
  2026-12-09, их манифесты архивные `enabled: false`) — код, PR и `SPEC.md`;
  локальных harness-issues там быть не должно.
- служебный лист `fah-chronicle` — не target: создаётся `manage / repo-new`
  с `template=leaf` (public + `auto_init` + Pages «Deploy from a branch», без
  первого issue/манифеста — CV123), `homepage` = Pages URL (CV124); пишет в
  него только доверенные PR из `fah-core`. Отдельные target-листы с
  манифестами: `fah-proxy` (owner-only Cloudflare Worker прокси org
  variables/secrets, PROXY_V1), `oauth-worker-tool` (`dev-oauth`, серверный
  Cloudflare Worker для OAuth), `fah-shell`, `fah-docs`, `fah-verify`,
  `fah-manage-settings`, `nyad`.
- `fah-connection` — шина подключаемых модулей; target-лист `integrations`
  (alias `integrations`, `founding_issue: 76`, `require_native_ci: false`,
  `require_external_verify: false`), но агентского write-доступа к ядру не
  получает.

## Цепочка

1. `core/dispatch` (cron 15m, manual, `issues: [opened, labeled, closed]`
   — `opened` будит dispatch даже для полностью unlabelled intake, `closed`
   освобождает слот и будит следующую задачу; `issue_comment` — доверенная
   команда `/harness …` в issue; `repository_dispatch: [review-fix,
   merge-failure]` от merger'а):
   - перед `scripts/dispatch.py` шаг `Intake untriaged`
     (`scripts/intake_untriaged.py`) выдаёт стартовый `harness:task`
     доверенному автору или `harness:backlog` доверенному боту у open issue
     без `harness:*`/`target:*`; ошибка intake не блокирует dispatch;
   - проверяет `HARNESS_PAUSED` (если `true` — выход без обработки issue);
   - не запускает второй прогон, если есть `harness:active`;
   - берёт старейшую (по `created_at`) `harness:task` или `harness:continue`, ставит `harness:active`; саб-ишью тест-юзера продвигаются в `harness:task` немедленно (P4.8, CV135), дневной кап — только для новых идей daily;
   - явный retry лейблом `harness:task` снимает `harness:failed`, но не обходит
     `harness:blocked` и `harness:give-up` (safe exit: нетранзиентная причина в
     issue, слот освобождён, PR не мержится); обычная ошибка оставляет только
     `harness:failed`, без неоднозначной пары queue-label + failed;
   - для continue берёт base SHA ветки `harness/issue-N-continue`, иначе
     `harness/issue-N` / `main`;
   - читает `targets/<alias>.yml`, dispatch `work/agent`.
2. `work/agent`:
   - checkout target на base SHA с `persist-credentials: false`;
   - host забирает title/body issue, последний state-комментарий, точные ID
     моделей из `model_chain.json` и команды verify из манифеста, затем рендерит prompt;
   - `run_chain.py` по очереди запускает Hermes в Docker (`--init`, без PID 1
     warning) для каждого маршрута;
   - workspace сбрасывается перед попыткой; ключ передаётся только в свой контейнер;
   - harness сам запускает read-only **explore** до вызова модели
     (best-effort: `EXPLORE_MAX_SECONDS = 600`, зависший/пустой explore не
     валит маршрут) и обязательный **review** итогового diff (нужен `completed`
     + `PASS`, иначе `independent review rejected patch`); дополнительные вызовы
     идут через atomic queue `.harness-subagents/` с route deadline (оставшееся
     время main route);
   - при nonzero Hermes диагностика читается из `usage-<route>.json` (failure,
     api_calls, duration, turn_exit_reason), а не из хвоста stderr с обрывком prompt;
   - память: рабочая очередь — shadow (snapshot читается только в `memory.json`,
     prompt byte-identical baseline). Для явного A/B `work/agent` принимает
     `memory_mode=baseline|playbook|retrieved|full`: playbook добавляет статические
     правила из `memory/playbook.md`, retrieved — lessons из snapshot;
   - `node_modules/`, `dist/`, `build/`, `coverage/` исключаются при сборке патча;
   - патч прогоняет verify-команды манифеста до того, как маршрут считается успешным;
   - успешный патч собирается в чистом worktree на base SHA;
   - artifact `harness-output` (`meta.json`, `patch.diff`, `usage*.json`, `memory.json`, логи).
3. `work/notify` (workflow_run):
   - скачивает `meta.json`;
   - dispatch `core/publish` с target/issue/run_id.
4. `core/publish`:

   - скачивает artifact из `fah-work` по `actions/download-artifact` (cross-repo token);
   - чистый clone target на base SHA;
   - `git apply --index --binary`;
   - guard (пути, сгенерированные каталоги, клиентские секреты, режимы, binary,
     размеры, labels, gitleaks);
   - verify: сначала команды манифеста, затем режимы из
     `verify/profiles.py` (`mode: site|app|python|bot`; команды генерируются по
     фактическому содержимому workdir и явному режиму, fail-closed: неполное
     окружение падает, а не пропускается);
   - commit + push ветки (`-continue` для итераций), PR, status `harness/verify`.
     Body PR единый (`publish/pr.py::pr_body`): cross-repo `Closes <issue URL>`
     + route/model/attempts/base/head; при reused PR body обновляется на каждой
     итерации (`refresh_pr_body`);
   - при `require_external_verify` и заданном `HARNESS_VERIFY_REPO` dispatch'ит
     `fah-verify`; тот применяет патч к `base_sha` и ставит `external/verify`
     на head PR — без него merge не произойдёт;
   - state итерации публикуется комментарием всегда, включая `finished=true`;
   - multi-run: `finished=false` → поставить `harness:continue`, завершить cleanup
     active/task/failed и после записи state/progress явно dispatch'ить следующий
     `core/dispatch`. Ранний label-event видит active и выходит, поэтому следующий
     прогон не стартует до готовности state; cron остаётся резервным wake-up;
   - dry-run: PR без merge; режим определяется лейблом `harness:dry-run`,
     глобальным `HARNESS_DRY_RUN_ALL=true` либо A/B-специфичным
     `HARNESS_DRY_RUN=true`; `FORCE_MERGE` обходит любой dry-run;
   - kernel core: PR → независимый AI review (`meta-review` в fah-verify) →
     доверенный merge (`manage / kernel-merge`); для immune-путей
     `manage-settings/`/`verify/` при `immune_review.enabled=true` (default)
     обязательна Harness²-панель и строка `Immune verdict: approve` в summary
     `meta-review` на exact head (fah-verify#96, fah-manage-settings#676), иначе
     deferral; при недоступности контура —
     fallback на `harness:needs-approval` (ручной merge);
   - иначе wait CI -> squash merge -> post-merge verify -> post-deploy gate;
   - post-deploy gate (`publish/deploy.py`, только при `deployment` в манифесте
     target): ждать Actions deployment на `merge_sha` (имена workflow из
     `deployment.workflow_names`, не старый Jekyll run), затем dispatch
     `verify-live` в `HARNESS_VERIFY_REPO` с `live_url` из манифеста —
     внешний verifier гоняет trusted browser против опубликованного URL и
     ставит `external/verify` на `merge_sha`; gate ждёт success статуса.
     Только после этого выставляется `harness:done` и закрывается issue;
   - ошибка (в т.ч. на post-deploy gate): revert PR + issue + `harness:failed`;
     исключение — таймаут ожидания деплоя и bookkeeping-сбой gate: merge
     остаётся, задача эскалируется `harness:needs-approval` (таймаут не
     доказывает сбой; revert только на подтверждённом failure деплоя);
     счётчик per-issue: 2 ошибки в одной issue → `harness:blocked` только у неё,
     3-я ошибка той же issue → глобальная `HARNESS_PAUSED=true`;
     ветка `-continue` при ошибке не удаляется.
5. `core/resume` снимает pause, сбрасывает failures и возвращает failed/blocked в
   task/continue по сохранённому state, затем явно будит dispatch.

## Режимы verify и post-deploy gate

Манифест `targets/<alias>.yml` объявляет режим проверки, а не набор команд:

- `mode: site|app|python|bot` — актуальный контракт. Явный `mode:` имеет
  приоритет; если он не объявлен, используются исторические `profile:` /
  `profiles:` как алиасы (`static-site` → `site`, `node-app` / `node-vite` →
  `app`), и только затем — автодетект (`bot > python > app > site`).
  Неизвестный режим/профиль — fail-closed ошибка, а не «всё зелёное».
- `site` — структура HTML и локальные ссылки, без `npm ci`.
- `app` — полный Node/Vite-набор: `npm ci`, typecheck, unit/coverage,
  production build. Нет lockfile или обязательных scripts — падающая
  проверка, а не silent skip. Внешний verifier (`fah-verify`) добавляет
  trusted Playwright smoke против production `vite preview` (Chromium
  устанавливается явно; сохраняются диагностики браузера, console и network).
- `python` — компиляция, unittest, проверка generated-артефактов и безопасная
  hygiene-скан секретов.
- `bot` — проверки `python` плюс bot-маркеры и bot-секреты.
- Во внешнем verifier тот же контракт задаёт секция `modes:` в
  `fah-verify/checks.yml`; CLI `--mode` имеет приоритет над ней.
- `deployment: {kind: github-pages, url: ..., workflow_names: [...]}` —
  включает post-deploy gate после squash merge: ожидание Actions deployment
  именно на `merge_sha` (имена workflow из манифеста + `workflow_name`,
  постранично и с фильтром ветки/события/environment), затем dispatch
  `verify-live` с `live_url` во внешний verifier; gate ждёт СВЕЖИЙ
  `external/verify` success на `merge_sha`, и только потом выставляется
  `harness:done` / закрывается issue. Подтверждённый failure деплоя/live —
  `harness:failed` + revert; таймаут или bookkeeping-сбой gate merge не
  откатывают, а эскалируются в `harness:needs-approval`.

## Модели и watchdog

Актуальные ID и порядок chain находятся в `work/scripts/model_chain.json`. Для
расчёта core watchdog используются маршруты chain v2 из этого файла (решение
владельца 2026-12-07 — по убыванию способностей в кодинге); снимок live
`fah-work` main на 2026-12-30 — один активный маршрут (SubQ в `model_chain.json`
нет; в `fah-verify/fah.config.yml` активных SubQ-ключей нет — убран 2026-12-21,
блок `providers.subq` оставлен как канон семейства; `run_chain.py` по-прежнему
поддерживает прямой провайдер `subq` при наличии маршрута/`SUBQ_API_KEY`):

| Маршрут | Model call timeout |
|---|---:|
| Nemotron 3.5 Super VL 120B A12B (`nvidia`) | 3300 с |

Перед каждым основным вызовом выполняется отдельный `2+2` preflight с жёстким
лимитом 300 секунд; failed/empty/timeout пропускает модель без запуска Hermes.
После failed main-route накопленные правки не сбрасываются: следующая модель
получает workspace, `harness-state` и ограниченный redacted handoff. Сабагенты
читают тот же `model_chain.json` и идут в том же порядке fallback, но используют
таймаут конкретного subagent-запроса, а не многочасовой main timeout.

Сумма model calls по снимку 2026-12-23 — **55 минут** (3300 с); один
preflight на 300 секунд добавляет до 5 минут, итого **60 минут до
setup/verify**. Общий мягкий бюджет
цепочки workflow считает сам: `(лимит job − 20 минут запаса) × 60`, при штатных
360 минутах это `HARNESS_CHAIN_BUDGET_SECONDS=20400` (340 мин); в `run_chain.py`
default 0 (значение не хардкодится), без переменной бюджет выключен. Бюджет
останавливает цепочку до следующего маршрута, сохраняя partial. GitHub-hosted
job принудительно ограничен 360 минутами, поэтому `work/notify` обязан
очистить `harness:active` и при таком принудительном завершении. Core watchdog
по умолчанию равен **450 минутам** и служит резервом на потерянный notify,
а не способом продлить GitHub job. При изменении chain или общего timeout
work согласуйте `WATCHDOG_MINUTES` в core.

## Живой статус задачи

`<!-- harness-progress v1 -->` — один обновляемый комментарий в issue, который
показывает текущий этап конвейера (очередь → dispatch → агент → патч → verify →
PR → внешняя проверка → merge → итог). Обновляется dispatch'ом, work/notify и
core/publish; детали короткие и проходят редукцию секретов. Каждый upsert ставит
`heartbeat_at`; `core/health` обновляет тот же комментарий для активного агента.
State-комментарий `<!-- harness-state v1 -->` по-прежнему отдельный — это план
итераций; краткая summary между `harness-summary`-маркерами живёт в теле issue.
Оба state-upsert выполняются через одну реализацию и не подписаны на
`issues:edited`, поэтому обновление summary не создаёт цикл запусков.

## Пакет A/B и бюджет проб

Пакет A/B — серия «проб» на свежих held-out issue: прогоны с одного base SHA в
режимах `baseline`/`playbook`/`retrieved` (`memory_mode` в `work/agent`;
фактический режим прогона пишется в `memory.json`). Пробой считается только
экспериментальный режим (`playbook`/`retrieved`): baseline/shadow прогоны не
тратят бюджет пакета.

Как считать и гейтить (P-H2.6):

- Артефакты пакета выгружаются в один каталог: подкаталог на прогон с
  `meta.json`, `memory.json` и `usage*.json` — тот же формат, что у
  `fah-shell/scripts/ab_report.py` (скрипт живёт в `fah-shell`, не в core).
- `python3 fah-shell/scripts/probe_budget.py --artifacts DIR [--budget N]` считает пробы
  (режим из `derive_mode` ∈ {playbook, retrieved, full}), суммирует стоимость из
  `usage*.json` (`scripts/usage.aggregate`) и печатает строку
  «проб: N, стоимость: $X, бюджет: Y, остаток: Z».
- Бюджет — максимум проб на пакет (не на issue): `--budget N` или repo
  variable `HARNESS_PROBE_BUDGET` в fah-core (читается через GH_TOKEN;
  `--repo` переопределяет репозиторий). Fail-closed: нет ни флага, ни
  переменной (нет токена, 404, значение не число) — явная ошибка и exit 2;
  скрипт никогда не подразумевает «бюджет 0» и «без лимита».
- Коды выхода: 0 — в бюджете; 1 — превышен (таблица с пробами/стоимостью/
  остатком печатается в обоих случаях); 2 — ошибка конфигурации/входа.

При исчерпании бюджета оператор не запускает новые пробы: вывод добирается из
уже собранных артефактов (`ab_report` по тем же каталогам), фактическая
стоимость пакета и новое значение бюджета фиксируются в публичном журнале
A/B и реестре возможностей. Скрипт — гейт отчётности рядом с `ab_report` в
`fah-shell`: он не трогает и не блокирует ядро dispatch.

## Мета-редактор харнеса

`core / harness-edit` — доверенный PR-only процесс для точечной правки
компонента по опубликованному уроку (`core/scripts/harness_edit.py`). Workflow
запускается вручную (`workflow_dispatch`) или доверенным
`repository_dispatch` (`event_type=harness-edit`). Он читает `fah-work` из
repo variable `HARNESS_WORK_REPO`; вход — `lesson_id`, `component` и либо
`patch_file`, либо inline unified diff.

Урок-источник берётся только из `work/memory/published.json`: PR body содержит
его `id` и `source_run`. Diff проходит fail-closed guard до push/PR:

- изменяется ровно один файл;
- файл обязан совпадать с выбранным компонентом;
- файл уже существует и является обычным tracked text-файлом;
- `git apply --check --index` и последующая проверка индекса должны пройти.

Компонентная карта P-H2.5 (`COMPONENT_FILES` в `harness_edit.py`):

| Компонент | Файл в workspace | Мета-редактор | Кто владеет изменением |
|---|---|---:|---|
| system prompt + subagent protocol | `work/scripts/prompt.md` | да | `core / harness-edit`, PR-only |
| rules/playbook | `work/memory/playbook.md` | да | `core / harness-edit`, PR-only |
| memory snapshot | `work/memory/published.json` | нет | только `fah-shell / memory-publish` |
| experience index | `work/memory/EXPERIENCE.md` | нет | только `fah-shell / memory-publish` |
| model chain | `work/scripts/model_chain.json` | нет | только оператор |
| guard/publish/targets/workflows | `core/guard/**`, `core/publish/**`, `core/targets/**`, `core/.github/**` | нет | вне досягаемости редактора |

На успешном guard создаётся ветка и PR в `fah-work` с label
`harness:meta-edit`. Этот компонент **не merge'ит PR**: независимый ревьюер и
доверенный merger живут вне `fah-core`; merge выполняется только отдельным
процессом после ревью и всех его гейтов.

## Хроника, интеграции и гигиена (P4 / A6)

- **Хроника** — лист `fah-chronicle` (Pages,
  https://free-autonomy-harness.github.io/fah-chronicle/ — канонический URL,
  не `harness-chronicle`): `core / chronicle` собирает
  факты дня (`YYYY-MM/YYYY-MM-DD.md`) и сайт `index.html`. Анкоры сайта —
  стабильный контракт для карточки P4.7 и консоли: `#r-<alias>` (секция
  репозитория), `#d-<alias>-<YYYY-MM-DD>` (карточка дня). Формат v2
  (P4.6, CV131): факты группируются по репозиториям → внутри по дням; задачи
  — по событиям issue (создана / взята в работу / PR / закрыта) с блоком
  «Сделано/Проверено/Осталось», плюс провалы и вердикты тест-юзера; фонового
  шума (прогоны Actions, дайджест, health, dispatch-кики) нет вообще —
  App-токен хроники не просит `actions: read`. Автономный режим (CV121):
  часовой cron + `workflow_run` после `core / daily` и `core / publish`;
  `sync --merge` мержит свой PR только после общего `premerge_gate`
  (`scripts/premerge_gate.py`) на exact head SHA (свежий `meta-review` от App
  ревьюера); без gate-evidence PR остаётся открытым. A6-аудит встраивается
  автоматически (секция файла дня + карточка сайта, CV134).
- **Интеграции** подключаются динамически через `fah-connection`:
  `repository_dispatch` `harness-event` из `work / notify` и `core / daily` →
  коннекторы (Telegram и др.), fail-soft; падение интеграции не влияет на цикл
  задач. Telegram по решению владельца — мини-ап (сайт хроники), секреты бота
  опциональны.
- **Гигиена ishью** (CV133): `core / issues-cleanup` сам закрывает хлам —
  A/B-эксперименты по возрасту от `created_at`, `harness:failed`/`harness:dry-run`
  по давности без активности, ishью с удалённым target-репо; каждое закрытие —
  комментарий-причина + `harness:archive`; дневник и активные не трогаются.
- **Аудит A6** (CV134): `core/scripts/audit_autonomy.py` — 7 дней дневника,
  0 cap-нарушений и 0 kernel-push вне PR (PASS 2026-12-09, `audit-autonomy.md`).
- **Manual-dev контур** (`fah-manage-settings`): каналы описаны в
  `manual-dev-channels.yml`; `manage / merge-train` находит готовые каналы и
  диспатчит `manage / manual-dev-merge` (свой merge не делает),
  `manage / auto-channel` готовит policy-PR для merge-ready PR при
  `HARNESS_AUTO_CHANNELS=1`, `manage / channel-cleanup` ежедневно выключает
  каналы merged/closed PR (dry-run по умолчанию вручную), `manage / config-sync`
  разносит каноническую identity-карту из `fah.config.yml` PR'ами в остальные
  репо. Автоматические merge-пути `fah-core` (publish/revert/scaffold/
  chronicle) проходят общий `scripts/premerge_gate.py` на exact head SHA;
  manage-контуры (`kernel_merge.py`, `manual_dev_merge.py`,
  `harness_edit_merge.py`) в `fah-manage-settings` `premerge_gate` не
  вызывают — у них собственные гейты (`evaluate_gates`/`review_verdict` +
  `meta-review` от App). `manage / harness-edit-merge` сливает meta-edit PR
  после `meta-review` от App ревьюера.

## Границы

- Патч применяется в чистый clone на base SHA; рабочее дерево агента копируется
  без `.git`.
- Kernel core — пути из `targets/core.yml` (`kernel_paths`): `guard/`,
  `verify/`, `publish/`, `.github/`, `targets/`, `scripts/common.py`,
  `scripts/premerge_gate.py`, `scripts/dispatch.py`, `scripts/notify.py`,
  `scripts/resume.py`, `scripts/usage.py`, `scripts/bootstrap_labels.py`,
  `scripts/check_config.py`, `scripts/verify_pr.py`. Immune-пути
  (`immune_paths`): `manage-settings/`, `verify/` — их нельзя менять обычным
  publish/revert PR; в `manage / kernel-merge` при `immune_review.enabled=true`
  (default) immune-touching PR мержится только с approve Harness²-панели
  (`Immune verdict: approve` в summary `meta-review` на exact head), при
  `enabled=false` — прежний hard ban. Kernel PR → независимый AI-review →
  доверенный merger (`manage / kernel-merge`). Ручной approve — fallback только
  при недоступности contour или `HARNESS_KERNEL_AUTO_MERGE=false`.
- Остальной core (docs, tests, helpers) может мержиться автоматически.
- Verify всегда берёт манифест из base-версии core, не из патча.

## Dry-run

Три независимых механизма выбирают режим issue:

1. лейбл `harness:dry-run` на issue — всегда dry-run для этой issue;
2. `HARNESS_DRY_RUN_ALL=true` в `fah-core` — глобальный dry-run для всех issue;
3. `HARNESS_DRY_RUN=true` — dry-run только для A/B issue с маркером
   `<!-- ab-pair:`; обычные issue продолжаются live.

`FORCE_MERGE` (или input `core / publish` `force_merge=true`) осознанно
переводит выбранный publish в live. Для phase 0 используйте
`HARNESS_DRY_RUN_ALL=true`, а не `HARNESS_DRY_RUN=true`: обычная phase-0 issue
без A/B-маркера иначе дойдёт до merge. После phase 0 явно верните
`HARNESS_DRY_RUN_ALL=false`; `core / resume` сбрасывает только
`HARNESS_DRY_RUN`.
