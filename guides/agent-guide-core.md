# Справочник агента: fah-core

Компактный рабочий справочник для агента и субагента, который работает в
`fah-core` — диспетчере и единственном write/merge-узле харнеса. Канонические
имена инфраструктуры — `fah-*`. Переименование CV156 применено 2026-12-14:
`harness-core` → `fah-core`, `harness-work` → `fah-work`,
`harness-console` → `fah-console` (GitHub редиректит старые имена; они не
являются актуальными названиями инфраструктуры).

## Имена репо (fah-*)

| Назначение | Каноническое имя | Роль |
|---|---|---|
| Диспетчер / очередь / publish | `fah-core` | этот репо: issues = задачи, dispatch, guard/verify, PR, merge, deploy |
| Воркер / агент | `fah-work` | модель в Docker, патч артефактом |
| Внешний проверяющий | `fah-verify` | `external/verify`, meta-review (AI-ревьюер) |
| Настройки GitHub | `fah-manage-settings` | protection, Pages, trusted merge, repo-new |
| Веб-консоль | `fah-console` | дашборд владельца |
| Шина модулей | `fah-connection` | модули через `modules.json`, без правок ядра |
| Хроника | `fah-chronicle` | публичная хроника на Pages |
| Пользовательский проект | `fain` | **не переименовывается** |

`fain` — пользовательский проект, не править руками. `sandbox`/`lab` — удалены
2026-12-09; манифесты `targets/sandbox.yml`/`targets/lab.yml` остались
архивными (`enabled: false`) только как фикстуры тестов.

## Манифесты и workflow (где что лежит)

- `targets/<alias>.yml` — манифест целевого проекта (`fain.yml`,
  `console.yml` в проде; `sandbox.yml`/`lab.yml` архивные).
- `guard/rules.yml` — правила проверки патча (запрещённые пути, секреты,
  лимиты, `allow-tests`/`allow-deps`/`allow-assets`).
- `scripts/dispatch.py` — `core / dispatch`: очередь `harness:task`,
  triage target, запуск `work/agent`, watchdog.
- `publish/run.py` — `core / publish`: prepare → clone → apply → guard →
  verify → PR → проверки → merge → deploy.
- `scripts/daily.py` — `core / daily`: дневной цикл, дайджест, тест-юзер,
  backlog → task (кап 1/день/проект).
- `scripts/resume.py` — `core / resume`: снять паузу, вернуть failed/blocked в очередь.
- `.github/workflows/` — dispatch.yml, publish.yml, daily.yml, health.yml,
  target-register.yml, ab-batch.yml, harness-edit.yml, resume.yml, state.yml,
  issues-cleanup.yml, scaffold.yml, selftest.yml, verify-pr.yml, chronicle.yml,
  app-check.yml, give-up.yml, ab-compare.yml, unconfirmed.yml,
  unconfirmed-review.yml, issue-watch.yml, ci.yml
  (полный список — API workflows).

## Verify mode (site|app|python|bot) #87

Поле манифеста target `mode: site|app|python|bot`. Порядок разрешения режима:
1. явный `mode:` — приоритет;
2. `profile:` / `profiles:` — алиасы на режимы: `static-site → site`, `node-app` / `node-vite → app`;
3. автодетект по содержимому checkout'а (бот-маркеры → python → app → site).
Неизвестный mode/profile — fail-closed ошибка (падающая проверка, не silent skip).
site/app переиспользуют текущие проверки; python и bot — compile/tests/артефакты/безопасные
секреты без внешних сервисов. Во внешнем verify (`fah-verify`) `checks.yml` — секция `modes:`.

## Регистрация target после create_repo #88

После `triage create_repo` (задача требует новый репо) цепочка:
1. `_triage_create_repo` — гейты (`HARNESS_AUTOCREATE_REPOS=1`, дневной кэп `HARNESS_AUTOCREATE_DAILY`,
   валидное имя `<slug>` по `AUTO_SLUG_RE` (`^[a-z0-9][a-z0-9-]{1,30}$`)), доверенный workflow
   `manage / repo-new` создаёт репо, ставит лейбл `harness:autocreated`. `build_repo_name` принимает
   произвольные имена без принудительного `harness-` префикса: `oauth-worker`, `fah-xyz`,
   `harness-xyz` — как есть; `alias = repo_name` (полное имя как есть).
2. Авто-регистрация target — clarify **не нужен**: workflow `.github/workflows/target-register.yml`
   открывает PR с `targets/<alias>.yml`, а repo variable `HARNESS_TARGET_<ALIAS>` (JSON манифеста)
   работает мостом до merge.
3. `load_target` читает **файл первыми**, переменную — только если файла ещё нет (файл
   приоритетнее переменной).
4. При 404 target-репо (репо ещё создаётся асинхронно) issue **откладывается** (`deferred`) — не
   `failed`; следующий dispatch подхватит после создания репо.

**Правило ишью создания репо:** title должен содержать фразу создания («создай репо <имя>»,
«new repo <имя>») **БЕЗ `[alias]` скобок** — иначе dispatch берёт target из скобок и падает на
несуществующем репо. Имя извлекается детерминированно (`extract_create_repo_name`): из markdown-кода,
кавычек или голого slug после фразы создания; модель не зовётся.

## Лейблы и FSM

| Лейбл | Значение |
|---|---|
| `harness:task` | в очереди, ждёт dispatch |
| `harness:active` | взята в работу; повторный агент не запустится |
| `harness:continue` | следующая итерация многошаговой задачи |
| `harness:failed` | пайплайн остановлен, ничего не смерджено; `/harness retry` |
| `harness:blocked` | 2 ошибки подряд в этой issue; разбор + `core / resume` |
| `harness:give-up` | агент явно «сдался» по нетранзиентной причине (причина в issue); слот свободен, PR не мержится, retry без снятия лейбла запрещён |
| `harness:backlog` | идея, не в работе (продвигается 1/день/проект) |
| `harness:done` | закрыта после merge; финал «Сделано / Проверено / Осталось» |
| `harness:dry-run` | PR без merge (per-issue: лейбл → всегда dry-run; `HARNESS_DRY_RUN_ALL=true` → все; `HARNESS_DRY_RUN=true` → только A/B `<!-- ab-pair:`, иначе live) |
| `harness:needs-approval` | kernel PR ждёт approve (fallback; обычно авто-merge контуром) |
| `harness:needs-labels` | guard ждёт `allow-deps` / `allow-tests` |
| `harness:publish` | повтор publish для существующего PR |
| `target:<alias>` | целевой проект (ручной override авто-triage) |

FSM: `task` → `active` → (publish/done) или `failed` → `blocked` (2 ошибки) →
`resume` возвращает в `task`. `continue` — для итераций. Ручной retry снимает
`failed`, но не `blocked`/`give-up`. Глобальная пауза `HARNESS_PAUSED=true`
останавливает dispatch.

## Sub-issues / родитель целевого репо (миграция применена)

Один родитель на target — `founding_issue` (console #48, fain #25); лейбл
`harness:project` — umbrella, не dispatch'ится. 9 issues линковано
(#66/#68/#75/#77/#81/#91 → #48; #79/#85/#86 → #25). Маркер
`Родитель: <core_repo>#N` в body + native sub_issues API. Новые issues —
авто-линковка в dispatch (реализует GLM).
`scripts/migrate_project_parents.py` — dry-run по умолчанию, `--apply` для линковки.

## Статус на 2026-12-27

- #282 (сплит документации в `fah-docs`) закрыт 2026-12-20: в корне `fah-core`
  остались README и аудит-файлы (`audit-autonomy.md`/`audit-autonomy.json`),
  канон документации и `check_docs.py` — в `fah-docs`.
- #65 (P6.3, управление NVIDIA-ключами из UI) и #78 (self-kick health)
  закрыты 2026-12-12.
- Live main на 2026-12-27: `8b42f03` (merge core#454); основные merged-PR
  дня — core#440–#454 (redact/hardening, `ab-batch` redaction).

## Dry-run / live (per-issue, см. `compute_issue_dry_run` в `publish/run.py`)

Порядок (по приоритету):
1. `FORCE_MERGE` → всегда live (выключает любой dry-run).
2. Лейбл `harness:dry-run` на issue → всегда dry-run (оператор/ab_batch маркирует).
3. `HARNESS_DRY_RUN_ALL=true` → все issue dry-run (явный глобальный режим, opt-in).
4. `HARNESS_DRY_RUN=true` **и** `is_ab_pair(issue)` — маркер `<!-- ab-pair:` в теле — → dry-run только A/B-issues. Обычная задача при переменной=true идёт LIVE (merge): батч не ломает обычный PR (#66 PR#7).
5. Иначе → live (обычная задача мержится).

- Живой прогон: merge → deploy → `verify-live` (`external/verify` на `live_url`) → `harness:done`.
- `HARNESS_DRY_RUN=true` только на время A/B-эксперимента, сразу вернуть `false`. После батча проверьте: `HARNESS_DRY_RUN=false` (core), `HERMES_DISABLED_ROUTES=none` (work; restore в finally, но проверять).
- Для явного «всё dry-run» — `HARNESS_DRY_RUN_ALL=true`. Для принудительного merge — `FORCE_MERGE`.
- Dry-run PR не считается выполненной задачей.
- Для одного осознанного merge — `core / publish` с `force_merge=true`.
  `core / resume` сбрасывает `HARNESS_DRY_RUN=false`, снимает `harness:dry-run`
  с возвращённых issue, но не меняет `HARNESS_DRY_RUN_ALL`.

## A/B памяти (P1.3 / P1.4)

- 3 пары held-out issue 18–23 (`<!-- ab-pair:pairN -->`), базовый SHA `fa49ca0`,
  режимы `baseline` / `retrieved`, dry-run; все 6 прогонов success,
  PR `sandbox#17–#22` без merge (исторический P1.3).
- Live-манифест `scripts/ab_batch.yml`: `pairs` — pair11 (46:47), pair12
  (70:71), pair13 (72:73) (issues закрыты `harness:archive`); `new_pairs` —
  pair17–53 (37 шаблонов; `--create-issues` переиспользует/переоткрывает
  issues по маркеру, без `harness:task`, потолок `--max-new-pairs N`).
- Порог вердикта P1.4 — **50 сравнимых пар**: `fah-shell/scripts/ab_compare.py`
  (`--min-pairs`, default 50; workflow `core / ab-compare`, input
  `min_pairs`=50); ниже порога вердикт `insufficient_data`. Обычная очередь —
  `shadow` (prompt без изменений), `retrieved` не включён;
  `HARNESS_MEMORY_ENABLED=true` — только после живого A/B-решения владельца.
- `work / agent` input `memory_mode=baseline|shadow|playbook|retrieved|full`;
  arm-фичи A/B (`arm_features`) — закрытый реестр в `scripts/ab_batch.py`
  (`memory_shadow`, `meta_evo_playbook`, `memory_lessons`, `memory_full`,
  `en_prompt`, `complexity_grading`).

## Guard / безопасность

- Guard проверяет патч до PR: запрещённые пути (`.env`, ключи, workflows в
  target, `node_modules`/`dist`/build и т.п.), клиентские секреты в добавленных
  строках, лимиты (300 файлов / 2 МБ патча / 20k строк / 1 МБ файл),
  `allow-tests`/`allow-deps` для тестов/зависимостей, `allow-assets` для ассетов.
- Kernel-пути core → `requires_approval`. Источник истины — `kernel_paths` в
  `targets/core.yml`; на 2026-12-26: `guard/`, `verify/`, `publish/`, `.github/`,
  `targets/`, `scripts/common.py`, `scripts/premerge_gate.py`,
  `scripts/dispatch.py`, `scripts/notify.py`, `scripts/resume.py`,
  `scripts/usage.py`, `scripts/bootstrap_labels.py`, `scripts/check_config.py`,
  `scripts/verify_pr.py`. Ручной merge не норма: авто-merge заменён контуром
  независимого AI-review (`verify / meta-review`) + trusted merge
  (`manage / kernel-merge`).
- Imмунные пути: `manage-settings/` и `verify/` — агент не может трогать.
- Серверный OAuth и event-store — живые: code-exchange воркер в `dev-oauth`
  (Cloudflare Worker, см. ниже), event-store шины — в `fah-connection`
  (`fah_connection/event_store.py`, durable-ветка `event-store` и connector
  `telegram` там же; target-лист `integrations` в core —
  `targets/integrations.yml` — указывает на `fah-connection`; connection#29/#32).
- Gemini заменён на одну `NVIDIA_API_KEY` (CV148).

## Kernel auto-merge

- `core / publish` (`publish/run.py`) при `requires_approval` dispatch'ит `meta-review` (fah-verify)
  и `manage / kernel-merge` (fah-manage-settings).
- Гейты: `meta-review` = `success` на head SHA; `harness/verify` +
  `external/verify` + нативный `test` = success; immune-пути
  `manage-settings/`/`verify/` при `immune_review.enabled=true` (default) —
  обязательный `Immune verdict: approve` Harness²-панели на exact head,
  `enabled=false` — прежний hard ban; kill
  switches `HARNESS_META_EDIT_PAUSE` / `HARNESS_PAUSED` выключены; multi-file PR
  разрешён.
- Контур недоступен → `harness:needs-approval` (ручной merge как fallback).

## OAuth-worker (dev-oauth, бывш. oauth-worker-tool) #166

#166: мусорный `oauth-worker` удалён (`repo-new mode=delete`), PR#167 закрыт,
variable удалена; канонический репо — `dev-oauth` (бывш. `oauth-worker-tool`,
`dev-` = репо только для разработки; target-манифест `targets/oauth-worker-tool.yml`). Это
Cloudflare Worker для code-exchange OAuth (`/exchange`, алиас `/token`,
`/health`); client secret хранится только в секретах воркера. В main уже
есть `worker.js`, `wrangler.toml`, README и offline-тесты; deploy воркера
делает владелец через `wrangler`, секреты `GITHUB_CLIENT_ID` и
`GITHUB_CLIENT_SECRET` ставит через `wrangler secret put`. `ALLOWED_ORIGIN` —
не секрет: это `[vars]` в `wrangler.toml`, применяется при `wrangler deploy`.
Статус 2026-12-15: воркер задеплоен и проверен live (`OPTIONS /exchange` с
origin консоли → 204, пустой `POST` → 400, чужой origin → 403); deploy нужен
только при будущих изменениях кода/переменных, живой вход в консоль остаётся
за владельцем.

## freellmapi (opt-in `llm: freellmapi`)

При пустом/loopback `HARNESS_FREELLMAPI_BASE_URL` роутер поднимается внутри job
агента (docker), и шаг роутера отдаёт base URL/unified key; внешний HTTPS endpoint
(VPS/Fly.io/Render или Cloudflare Tunnel на `localhost:3001`) нужен только внешним
потребителям. Пустой `HERMES_BASE_URL` при `llm: freellmapi` — fail-closed.
Поддержка `HERMES_BASE_URL` + маркер реализована в CV173 (core `e9b2291`, work `6631c28`).

## Dispatch: самопробуждение без cron #78

Health (`core / health`) будит `core / dispatch` через явный API-kick, а не
`workflow_run`-триггер (health уже слушает завершение dispatch — взаимная пара
workflow_run зациклила бы события). Предохранители:
- анти-цикл: если health запущен `workflow_run` от `core / dispatch` → `exit 0`, кик не шлёт;
- guard от дублей: если прогон dispatch уже `queued`/`in_progress` — кик не шлёт;
- кап: не чаще одного кика за `DISPATCH_KICK_MINUTES` (по умолчанию 15 мин, repo variable).
Любая ошибка API — лог и `exit 0`; health никогда не падает из-за кика.

## ab-batch: ожидание слота и TTL токена

Ожидание свободного слота — отдельный шаг workflow **до** основного App-токена:
`ab_batch.py --wait-only` получает `GH_TOKEN=github.token`, а для lease
(repository variable, Actions variables API даёт 403 встроенному token'у) —
`APP_ID`/`APP_PRIVATE_KEY` и сам выпускает свежий App-токен с авто-refresh.
Основной App-токен выпускается после ожидания, поэтому его TTL (1 ч) покрывает
только активную фазу (preflight → set variables → dispatch/poll → restore).
- guard: `slot_wait_seconds > 2700` (45 мин) → `::warning::` в лог и `report.warnings`;
- 401 во время poll/restore → явная ошибка «GitHub token expired (TTL 1h)…»; restore
  переменных повторяет попытку свежим клиентом из env, при неудаче — warning в report вместо
  тихого падения.
- `ab_batch --max-new-pairs N` (`580e2fe`) — лимит создаваемых пар (инцидент: create-issues
  создал все pair17–53, закрыто 62 + 12 лишних).

## Harness² durable lab (переехала в fah-shell)

Лаборатории `harness2_lab.sh` в `fah-core` больше нет: реализация и workflow
`harness2-lab.yml` живут в `fah-shell` (регрессионный тест
`tests/test_harness2_lab_removed.py` запрещает их возврат в core). Режимы
`setup/check/run/path`, кэш и artifact-шаги описаны в README/гайде `fah-shell`.

## Команды тестов (core)

```bash
pip install -r requirements.txt
python -m unittest discover -s tests -v
python scripts/check_config.py    # манифесты, guard rules, workflowы
python3 -m unittest tests.test_report_consistency -q
```

Docs check живёт в `fah-docs`: `python scripts/check_docs.py` и
`tests.test_check_docs` запускаются её workflow `test.yml`; в `fah-core` CI
гоняет только unittest и `check_config.py`. Канон документации и реестр CVxx
живут в `fah-docs` (`guides/CAPABILITIES.md`); после #282 core-копии
документации нет.

## Запреты агента

- Не писать уроки, не править target-репо (sandbox/lab/fain) и контент-репо
  (хроника) руками, не закрывать/чистить issue напрямую, не подменять цикл
  ручными диспетчами.
- Не трогать внутренние планы и `AGENTS.md` (внутренние документы сессии).
- Не делать `manage / repo-new`, не создавать `targets/*.yml` вручную — если
  можно выразить ишью, пишите ишью; triage/create_repo сделают сами.
