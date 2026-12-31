# Bootstrap

Пошаговая установка harness. Все имена ниже — дефолтные; если репозитории
называются иначе, поправьте `core/targets/*.yml` и repo variables.

## 1. Репозитории

Создайте репозитории (private или public):

- `fah-core` — диспетчер, проверки, publish;
- `fah-work` — worker и model chain;
- `fah-verify` — отдельный внешний проверяющий `external / verify`;
- `fah-manage-settings` — доверенные workflow'ы управления репо и правами.

(Это имена после rename: прежние `harness-core`/`harness-work`/`harness-verify`/
`manage-settings` на GitHub редиректят на `fah-*`.)

Target-репозитории (например, `fain`) не создаются вручную: их
создаёт `manage / repo-new` (`mode=create`) по задаче, манифест —
`core/targets/<alias>.yml`. Репозитории должны иметь ветку `main`.

## 2. GitHub App `free-autonomy-harness-bot`

Settings -> Developer settings -> GitHub Apps -> New GitHub App.

- Homepage URL: любой (например, `https://github.com/OWNER/fah-core`).
- Webhook: выключен.
- Repository permissions:
  - Contents: Read and write
  - Pull requests: Read and write
  - Issues: Read and write
  - Commit statuses: Read and write
  - Checks: Read and write (write нужен ревьюеру мета-редактора — check run
    `meta-review`; живой факт 2026-12-08: с read токен ревьюера не создавался)
  - Actions: Read and write
  - Secrets: Read and write
  - Variables: Read and write (репозиторное право Variables; `actions_variables` —
    org-level и для переменных репо не нужно; именно Variables даёт доступ к
    `HARNESS_PAUSED`, `HARNESS_DRY_RUN`, `HARNESS_DRY_RUN_ALL`, `HARNESS_FAILURES`)
  - Workflows: Read and write (нужно для kernel PR, меняющих `.github/workflows`)
  - Metadata: Read-only
- Install App на все репозитории организации (2026-12-08 — App установлен на
  все репо, включая новые `fain` (тогда ещё `harness-fain`),
  `fah-chronicle` — тогда `harness-chronicle`).

Отдельный **Admin App** `free-autonomy-harness-settings` — для branch
protection/Pages/создания репо и доверенных merge'ей (`manage / spec-merge`,
`kernel-merge`, `harness-edit-merge`, `manual-dev-merge`). Файл-источник его
прав — `fah-manage-settings/bootstrap/app-manifest.yml` (в нём `default_permissions`:
`administration`, `contents`, `issues`, `pull_requests`, `actions`, `pages`,
`variables`, `workflows` — write; `checks`, `statuses` — read; `metadata` —
read; секреты в манифесте отсутствуют). Его секреты — `MANAGE_APP_ID` и
`MANAGE_APP_PRIVATE_KEY` в `fah-manage-settings`, плюс `REVIEWER_APP_ID`
(отдельный App ревьюера, `REVIEWER_APP_ID != MANAGE_APP_ID`; `fah-verify`
сверяет его с `EXPECTED_REVIEWER_APP_ID`). `manage / app-permissions`
fail-closed сверяет фактические права с манифестом.

Сгенерируйте private key. `APP_ID` и `APP_PRIVATE_KEY` удобнее сделать
организационными secrets с видимостью **All repositories** — тогда их видят
все репозитории организации, включая `fah-verify`. Если secrets локальные,
добавьте их минимум в `fah-core`, `fah-work` и `fah-verify`:

- `APP_ID`
- `APP_PRIVATE_KEY` (содержимое `.pem`, полный PEM с реальными переносами строк; задать через `gh secret set APP_PRIVATE_KEY < key.pem`)

Имя приложения не влияет на аутентификацию: `actions/create-github-app-token`
использует только `APP_ID` и приватный ключ. Оно нужно лишь для атрибуции
коммитов. Бот-пользователь приложения — `free-autonomy-harness-bot[bot]`
(user ID `361107743`), поэтому author коммитов в `publish/apply.py` должен быть
`free-autonomy-harness-bot[bot] <361107743+free-autonomy-harness-bot[bot]@users.noreply.github.com>`.

Если `core / dispatch` падает на шаге `GitHub App token` с `Invalid keyData`,
секрет `APP_PRIVATE_KEY` содержит некорректный PEM. Убедитесь, что это полное
содержимое `.pem` (включая строки `BEGIN`/`END`) с реальными переносами строк,
без кавычек и экранированных `\n`, и что секрет задан в том же репозитории, где
запускается workflow. Проверить файл локально можно так:

```bash
openssl pkey -in key.pem -noout -check
gh secret set APP_PRIVATE_KEY < key.pem --repo OWNER/fah-core
gh secret set APP_PRIVATE_KEY < key.pem --repo OWNER/fah-work
gh secret set APP_PRIVATE_KEY < key.pem --repo OWNER/fah-verify
```

## 3. Secrets и variables

В `fah-work` -> Settings -> Secrets and variables -> Actions:

Secrets:

- `NVIDIA_API_KEY` — ключ маршрута `nemotron-super-vl-nvidia` из
  `work/scripts/model_chain.json` (timeout 3300 с).

Variables (опционально):

- `HERMES_IMAGE` — digest образа; по умолчанию
  `nousresearch/hermes-agent@sha256:ef0650d523ee1b5ab32c779acabc446d9936869a9932591553688a62bcf0c42f`.
- `HERMES_SMOKE_TIMEOUT_SECONDS` — таймаут быстрого preflight в `check-models`
  (по умолчанию 300 сек). Не влияет на рабочие таймауты маршрутов.
- `HERMES_DISABLED_ROUTES` — гейт `check-models` выставляет в `none` при зелёном
  smoke (preflight маршруты не отключает); при неполном/упавшем smoke переменная
  не меняется; вручную используется для pin модели в A/B.
- `HARNESS_CORE_REPO` — `OWNER/fah-core` (для `work/notify`).

В `fah-core` variables:

- `HARNESS_WORK_REPO` — `OWNER/fah-work` (для `core/dispatch`, `core/daily`, `core/harness-edit`).
- `HARNESS_VERIFY_REPO` — `OWNER/fah-verify`; без него внешняя проверка не
  dispatch'ится. Для target с `require_external_verify: true` merge без
  успешного `external/verify` невозможен.
- `HARNESS_DRY_RUN_ALL` — глобальный dry-run: `true` запрещает merge для всех
  issue. Это режим phase 0; после проверки верните `false`. `core / resume`
  сбрасывает только `HARNESS_DRY_RUN`, поэтому `HARNESS_DRY_RUN_ALL` снимайте
  явно.
- `HARNESS_DRY_RUN` — dry-run только для A/B issue с маркером
  `<!-- ab-pair:`; обычные issue при `true` идут live.
- Лейбл `harness:dry-run` на конкретной issue всегда переводит её в dry-run.
- `FORCE_MERGE` (или input `core / publish` `force_merge=true`) осознанно
  обходит любой dry-run для выбранного publish.
- `HARNESS_PAUSED` и `HARNESS_FAILURES` создаются автоматически.
- `WATCHDOG_MINUTES` (опционально) — override core watchdog; без переменной 450
  минут. Меняйте при изменении суммарного timeout work/model chain.

## 4. Labels

В `fah-core`:

```bash
GH_TOKEN=<token> python scripts/bootstrap_labels.py --repo OWNER/fah-core
```

Или создайте вручную:

| Label | Назначение |
|---|---|
| `harness:task` | открытая задача |
| `harness:active` | взята в работу |
| `harness:failed` | была ошибка |
| `harness:blocked` | вторая ошибка, не брать |
| `harness:give-up` | терминальная остановка safe exit; снимает только оператор |
| `harness:done` | закрыта |
| `harness:project` | umbrella-ишью проекта (родитель sub-issues), не диспатчится |
| `harness:backlog` | в очереди, не брать (задачи тест-юзера; продвигаются `daily`/dispatch) |
| `harness:archive` | закрыто гигиеной `core / issues-cleanup` |
| `harness:needs-approval` | fallback kernel PR: авто-контур недоступен, нужен ручной approve |
| `harness:needs-labels` | guard ждёт `allow-deps` / `allow-tests` |
| `harness:dry-run` | эта issue всегда получает PR без merge |
| `harness:continue` | незавершённая итерация в очереди на следующий прогон |
| `harness:publish` | повтор publish для существующего PR |
| `allow-tests` | разрешить менять tests |
| `allow-deps` | разрешить менять зависимости |
| `allow-assets` | разрешить бинарные ассеты в `assets/` (≤ 1 МБ); создаётся не `bootstrap_labels.py`, а `auto_labels` target'а (`fain`) |
| `target:fain` | target fain (`fain`) |
| `target:console` | target console (`fah-console`) |
| `target:integrations` | target integrations (`fah-connection`) |
| `target:influencer` | target influencer (`influencer-fah`) |
| `target:core` | target core |

`harness:project` создаётся/применяется dispatch'ом, `harness:archive` —
гигиеной (`issues_cleanup.py`), `harness:backlog` — `repo_new.py`/dispatch/
тест-юзером; `harness:give-up` есть в `bootstrap_labels.py`, а
`harness:autocreated`/`harness:autocreated-pending` применяются dispatch'ом
(`dispatch.py`). `harness:needs-input` кодом не создаётся и не выдаётся
`ensure_label` — существует только как GitHub-label в `fah-core`.

## 5. Branch protection

Для `fah-core` и target-репо (например, `fain`):

- Require a pull request before merging.
- Require status checks:
  - `harness/verify` (commit status от `core/publish`);
  - `external/verify` (commit status от `fah-verify`);
  - для `fah-core` ещё `test` — это **имя job** в `.github/workflows/ci.yml`,
    а не имя workflow `ci`.
- «Require branches to be up to date» можно не включать: для target-PR update-branch
  не делается; в `fah-core` trusted merger может один раз обновить ветку
  (`PUT /pulls/{n}/update-branch`) при конфликте (kernel-merge, meta-edit merge,
  spec-merge).
- Allow squash merging; merge commit и rebase можно выключить.
- Restrict direct pushes (включить branch protection / ruleset).
- Не требовать approvals от владельца: kernel PR по умолчанию проходит
  независимый AI-review и доверенный merger. Ручной approve нужен только как
  fallback, когда этот контур недоступен и выставлен `harness:needs-approval`.
- Не включать «Require signed commits»: bot-коммиты не подписаны.

Для `fah-work`: PR + `test`, direct push запрещён. Для `fah-verify`:
PR + `verify` (имя job в `verify.yml`).

Важно: branch protection не должна требовать `harness/verify` на `fah-work`.

Настройки применяет `manage / settings` из `fah-manage-settings/settings.yml` — там
же находятся актуальные списки required checks. `enforce_admins: false` означает,
что администраторы GitHub всё же могут обойти protection: это осознанный компромисс,
не «полный запрет direct push».

## 6. Первый push

```bash
cd core && git init -b main && git add -A && git commit -m "core: phase 0-2 skeleton"
git remote add origin git@github.com:free-autonomy-harness/fah-core.git && git push -u origin main

cd ../work && git init -b main && git add -A && git commit -m "work: hermes model chain"
git remote add origin git@github.com:free-autonomy-harness/fah-work.git && git push -u origin main

cd ../verify && git init -b main && git add -A && git commit -m "verify: external verifier"
git remote add origin git@github.com:free-autonomy-harness/fah-verify.git && git push -u origin main
```

Сначала запушьте `fah-verify` и создайте target-репо: `core/dispatch` читает
base SHA из target, а `external/verify` — из verify.

## 7. Smoke моделей

В `fah-work` запустите `work / check-models` (workflow_dispatch). Список
маршрутов — `route_names()` из всех `scripts/model_chain*.json` (включая
`model_chain.freellmapi.json`); live `fah-work` main 2026-12-31: основной
маршрут `nemotron-super-vl-nvidia` (Nemotron 3 Ultra,
`nvidia/nemotron-3-ultra-550b-a55b`, timeout 3300 с) и
отдельный `freellmapi-auto` (opt-in `llm: freellmapi`, 3300 с). Secrets
workflow — `NVIDIA_API_KEY` и `MISTRAL_API_KEY_1`; preflight `freellmapi-auto`
без `FREELLMAPI_KEY`/`HERMES_BASE_URL` падает fail-closed. Расчёт общего
бюджета цепочки и резервного core watchdog описан в
[`architecture.md`](../architecture/architecture.md).

## 8. Phase 0: глобальный dry-run

Для phase 0 нужен **глобальный** режим: обычная issue не должна получить
merge. `HARNESS_DRY_RUN=true` для этого не подходит — он действует только на
A/B issue.

1. Выставьте `HARNESS_DRY_RUN_ALL=true` в `fah-core` и убедитесь, что
   `HARNESS_DRY_RUN` не используется как замена глобальному переключателю.
2. Создайте issue (target можно не задавать — авто-triage определит его по
   тексту задачи, CV144; `[<alias>]` в title или лейбл `target:<alias>` —
   явный override):
   - title: `[<alias>] Add README`
   - labels: `harness:task`, `target:<alias>`
   - body:
     ```
     Details: Create README.md with project name and how to run.
     Done when: README.md exists and is not empty.
     Constraints: Only README.md.
     ```
3. Запустите `core / dispatch` вручную.
4. Проверьте цепочку: `work / agent` -> `work / notify` -> `core / publish`.
5. В issue появится PR и комментарий `Dry-run`; merge не произойдёт.
6. Проверьте патч и лог. Если всё ок — явно выставьте
   `HARNESS_DRY_RUN_ALL=false`, закройте dry-run issue или создайте новую
   задачу. `core / resume` сам сбрасывает только `HARNESS_DRY_RUN`, не
   `HARNESS_DRY_RUN_ALL`.

Для одной issue можно вместо глобального переключателя поставить лейбл
`harness:dry-run`. Для A/B issue используется `HARNESS_DRY_RUN=true`; эти три
механизма не взаимозаменяемы.

## 9. Phase 1: первый merge

С `HARNESS_DRY_RUN_ALL=false` и без лейбла `harness:dry-run` создайте ту же
задачу. Ожидаемый результат:

- PR в target-репо (`fain` или ваш alias) с `README.md`;
- status `harness/verify` = success;
- squash merge;
- issue закрыт с `harness:done`.

Повторите 3 раза, чтобы проверить стабильность.

## 10. Проверка предохранителей

- Создайте задачу, которая меняет `.env` — guard должен отклонить.
- Создайте core-задачу, меняющую `guard/rules.yml` — PR попадёт в kernel
  contour: независимый AI-review + доверенный merger. Только если contour
  недоступен, issue получит fallback `harness:needs-approval` и PR будет ждать
  ручного approve.
- Две ошибки в одной issue -> `harness:blocked` только у неё; третья ошибка
  той же issue -> `HARNESS_PAUSED=true`; `core / resume` снимает паузу и
  обнуляет per-issue счётчики.
