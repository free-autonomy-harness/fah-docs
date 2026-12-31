# Справочник агента: fah-work

Компактный рабочий справочник для агента и субагента, который работает в
`fah-work` — воркере FAH. Получает задачу из `fah-core`, запускает модель в
Docker, отдаёт патч артефактом. Переименование CV156 применено 2026-12-14:
старое имя `harness-work` осталось историческим (GitHub редиректит его на
`fah-work`); каноническое название — `fah-work`.

## Модели и цепочка (`model_chain.json`)

Единый список для основного агента и субагентов (live `scripts/model_chain.json`,
2026-12-31), с таймаутом каждого маршрута:

1. `nemotron-super-vl-nvidia` — Nemotron 3 Ultra (`nvidia/nemotron-3-ultra-550b-a55b`, `nvidia`, `NVIDIA_API_KEY`, 3300)

При нескольких маршрутах fallback сохраняет накопленные правки и передаёт
следующему маршруту ограниченный redacted handoff (`harness-state`, список
файлов, хвост лога); в live-цепочке маршрут один, поэтому перехода к
следующей модели нет. Общий бюджет
цепочки `HARNESS_CHAIN_BUDGET_SECONDS` workflow считает как лимит job минус
20 минут запаса: при штатных 360 минутах это 20400 с (340 мин); в
`task-runner.yml` default `HARNESS_CHAIN_BUDGET_SECONDS=19800` (запас 30 мин).
Единственный маршрут `nemotron-super-vl-nvidia` — 3300 с (55 мин) плюс
preflight 300 с;
цепочка останавливается МЯГКО на бюджете, чтобы шаг Upload harness output
успел отдать артефакт.

Watchdog простоя маршрута: раз в минуту (`HEARTBEAT_SECONDS`) heartbeat пишет
`elapsed`, `last_activity` и `age` и убивает контейнер, если прогресса нет
дольше `HARNESS_ROUTE_IDLE_SECONDS` (default 1200 с, 0 отключает). Прогрессом
считаются и изменения файлов workspace/out, и непустой вывод контейнера
(stdout/stderr читаются потоком), поэтому живой медленный вызов не выглядит
зависшим. Некорректное значение переменной (не число или отрицательное)
игнорируется с warning'ом в пользу дефолта.

- `scripts/preflight_once.py` — короткий `2+2` preflight перед каждым маршрутом:
  NVIDIA по умолчанию, иначе endpoint провайдера (прямые) или
  `HERMES_BASE_URL`; лимит 300 с (`PREFLIGHT_TIMEOUT_SECONDS`), при неудаче
  маршрут пропускается без основного вызова.
- `scripts/run_chain.py` — цепочка маршрутов, handoff между ними.
- `scripts/run_chain.py:make_patch` — патч из workspace без `.git`
  (`git worktree` base + rsync + `git diff --cached --binary`; `make_patch.sh`
  удалён в work#160).
- `scripts/smoke_model.py` — smoke одного маршрута (`--preflight`, `--deep`).
- `scripts/fetch_issue.py` — промпт из issue + state + команды verify;
  `--verify-json` передаёт секцию проверок из манифеста в промпт.

## Субагенты (explore / обязательный review)

- До основного вызова — read-only **explore** (best-effort: потолок
  `EXPLORE_MAX_SECONDS=600`, при ошибке/таймауте маршрут идёт дальше без него,
  fail-open). После изменений — независимый **review** итогового diff:
  обязательный гейт — без статуса `completed` и `PASS` в первой строке патч
  отклоняется (`independent review rejected patch`).
- Дополнительные вызовы — через atomic queue `.harness-subagents/<id>/`
  (запись tmp + rename, уникальные id, namespace request/response). Ответы
  прошлых routes не принимаются (stale response).
- Нет жёсткого лимита 120 с: `timeout_seconds: null` = оставшееся время текущего
  main route (`HARNESS_ROUTE_DEADLINE`).
- `scripts/subagent_once.py` — один bounded вызов отдельным процессом
  (`NVIDIA_SUBAGENT_HTTP_TIMEOUT`, default 110 с). Без `HERMES_BASE_URL` —
  NVIDIA API и `NVIDIA_API_KEY`; с `HERMES_BASE_URL` — OpenAI-compatible
  роутер `<base>/chat/completions` (`FREELLMAPI_KEY`, fallback
  `NVIDIA_API_KEY`). Роль `coding` остаётся NVIDIA-only: при router endpoint
  она fail-closed. Монитор: `--base-url` (default `HERMES_BASE_URL`),
  `--max-parallel "${HARNESS_SUBAGENT_MAX_PARALLEL:-4}"`.

## Память агента (shadow / baseline / playbook / retrieved)

- `scripts/structured_memory.py` — read-only retrieval из versioned snapshot
  `memory/published.json` (записи нет, online learning нет). Schema +
  forbidden-pattern checks, лексический top-k (без BM25), максимум 3
  урока, ограниченный token budget, namespace target+task+language;
  карантин невалидных уроков ведёт публикатор `extract_lesson.py`.
- Обычная очередь — **shadow**: snapshot читается, выборка пишется в
  `memory.json`, но prompt остаётся byte-identical baseline.
- `HARNESS_MEMORY_ENABLED=true` — только после живого A/B-решения.
- `memory/playbook.md` — статические правила для экспериментального режима;
  `HARNESS_MEMORY_PLAYBOOK=true` добавляет секцию правил в prompt.
- `work / agent` принимает `memory_mode=baseline|shadow|playbook|retrieved|full`.
  Обычная очередь — `shadow` (prompt без изменений).

## P5.5: английский промпт, русский ответ

- `scripts/prompt.en.md` — английская версия промпта, ответ **на русском**.
- Переключатель `EN_PROMPT_RU_RESPONSE` (default off).

## Test-user: request ledger

- `scripts/test_user_requests.py` строит **rebuilt materialized view** запросов:
  GitHub (`issues?state=all`) — source of truth, локальный ledger состояние не
  коммитит.
- В unresolved ledger попадают только открытые запросы. Любой закрытый
  issue (независимо от `state_reason`, не только `harness:done`) удаляется из
  unresolved, но остаётся duplicate witness: отклонённый владельцем запрос не
  пересоздаётся автоматически. Предикат witness'а — `resolved`
  (`state == "closed"`), а `completed = resolved and harness:done` — только
  классификация done/rejected для отчёта (закрытый `not_planned`:
  `resolved=true, completed=false`); линковка закрытого witness'а запрещена
  по `resolved`. Retry-событие — только `closed` + `harness:retry`: такой
  issue не witness и попадает в `retries[]` dedup-артефакта. Открытый issue
  с `harness:retry` или `state_reason="reopened"` имеет `retry=true`, но
  остаётся canonical/open witness и в `retries[]` не попадает.
- Открытые дубли с одинаковым canonical key схлопываются: canonical issue —
  минимальный номер, остальные получают `duplicate_of`, не считаются
  unresolved и не закрываются автоматически.
- Identity запроса: короткий key (`console.create_repository`), нормализованный
  title и fingerprint details; marker хранится в body issue.
- Legacy issue без marker учитываются по `target:<alias>`; parent marker
  необязателен, но если присутствует — должен совпадать.
- Ошибка reconciliation/list запрещает создание нового issue (fail-closed),
  но не роняет review/comment. В `dry_run` GitHub только читается: issue,
  comment и sub-issue не меняются.
- Concurrency workflow — по паре `issue_repo+issue` (один родитель-проект):
  задачи создаёт только прогон своего родителя, поэтому одинаковые parent
  не гоняются между reconcile и create, а разные проекты
  (console/fain/ручной dispatch) идут параллельно и не отменяют pending
  друг друга. `cancel-in-progress: false` сохранён (окно дубликата между
  create_issue и записью ledger).
- `out/test-user-ledger.json` (только unresolved, без body/transcript) и
  компактный `out/test-user-dedup.json` попадают в существующий artifact
  workflow. Witness для кандидата выбирается детерминированно по тирам:
  open canonical → closed done (`closed_done`) → closed rejected
  (`closed_rejected`); любой closed подавляет по совпадению `key` (также
  title/details), классификация done/rejected меняет только
  `reason`/`witness_class`. В dedup-файле для подавления есть `duplicate_of`
  (`repo#issue` первичного witness'а), `also` (остальные совпавшие
  witness'ы), `reason` (`open_key` / `open_title` / `open_details` /
  `closed_done` / `closed_rejected` / `legacy_key` / `open_duplicate`),
  `match`, `witness_class`, `state`, `state_reason`, `completed`, `url`,
  `retry` и canonical `key`; `retries[]` содержит только
  `closed` + `harness:retry` с `reason="harness:retry"`.

## Диагностика и секреты

- NVIDIA-маршрут использует `NVIDIA_API_KEY` (`key_env` в `model_chain.json`).
  Ключ только в env-file своего маршрута (`0600`), удаляется после вызова.
- Ключи и очереди: Q1 (`issue`) — base `NVIDIA_API_KEY` и нечётные
  `NVIDIA_API_KEY_1/3/5…`; Q2 (`service`) — чётные `NVIDIA_API_KEY_2/4/6…`
  (без fallback между очередями). Ключ issue-пути выбирает Q1-селектор
  `scripts/key_slots.py select-queue --queue issue --discriminator <issue>
  --config fah.config.yml` (T107, work#144): явный алиас из `fah.config.yml`
  приоритетен, иначе стабильная ротация `index = discriminator % len(pool)`.
- Слот — это serialization-группа concurrency (`work-agent-slot-<K>`), а не
  выбор ключа: `HARNESS_KEY_SLOTS=N` + `inputs.key_slot` дают токен
  `issue % N` (0 → N). Ёмкость очереди — сумма декларативных лимитов
  `providers.<p>.limit` живых ключей (`HARNESS_KEY_LIMIT_<PROVIDER>`
  перекрывает); отсутствующий ключ не подменяется чужим (fail-closed).
- `egress-allowlist.sh` — iptables default DROP, белый список ассетов; в лог
  попадают только provider/model, число аргументов, имена флагов.
- `notify.py` читает `meta.attempts` и `usage-<route>.json` — structured
  цепочка вида `route: HTTP 429 … → next-route: success …`.

## Запреты агента

- Не писать уроки, не править target-репо (sandbox/lab/fain) и контент-репо
  (хроника) руками, не закрывать/чистить issue напрямую.
- Не трогать внутренние планы (`docs/plan/*`) и `AGENTS.md`.
- Не делать `manage / repo-new`, не создавать `targets/*.yml` вручную.

## Команды тестов (work)

```bash
pip install -r requirements.txt
python -m unittest discover -s tests -v
python -m py_compile scripts/*.py
bash tests/test_runner.sh
```
