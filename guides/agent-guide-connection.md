# Справочник агента: fah-connection

Компактный рабочий справочник для агента и субагента, который работает в
`fah-connection` — шине модулей FAH: event-store, канонический реестр
модулей, console-view и downstream-коннекторы. Точка входа события из базы и
модулей — `connectors/telegram/send.py`: `repository_dispatch` типа
`harness-event` сначала пишет событие в `data/events.jsonl`, затем запускает
подписчиков из `modules.json`. Шина работает в порядке store-first. Факты
сверены с live `main` `9e37fdc` (2026-12-29).

## Где что лежит

| Путь | Назначение |
|---|---|
| `fah_connection/event_store.py` | нормализация события `fah-event/v1`, канонический id, append-only JSONL, `flock` (`LOCK_SH`/`LOCK_EX`), fsync, карантин хвоста |
| `fah_connection/event_store.schema.json` | машиночитаемое зеркало контракта: definitions `harnessEventDispatch`, `clientPayload`, `eventRecord`, `legacyEventRecord` |
| `fah_connection/bus.py` | store-first `EventBus.publish`, доставка модулям, delivery-ledger и ack-журнал; CLI `python -m fah_connection.bus` |
| `fah_connection/durable_store.py` | durable commit+push event-store и delivery-ledger для GitHub Actions (`GitEventStore`/`GitLedger`), CLI `append`/`commit-ledger` |
| `fah_connection/manifest.py` | строгая валидация `module.yml` (контракт ядра) |
| `fah_connection/modules.py` | валидация `modules.json`, `ModuleRegistry`, `secret_values_from_env` (только секретоподобные имена СЕКРЕТ/TOKEN/KEY/PASSWORD/AUTH/CREDENTIALS/BEARER длиной ≥8), fail-closed чтение файлов |
| `fah_connection/executor.py` | изолированный запуск entrypoint/healthcheck: subprocess, таймауты (30 с/5 с), минимальный env, группа процессов, bounded stdout/stderr (`MAX_OUTPUT_CHARS = 1 MiB`) |
| `fah_connection/sources.py` | загрузка внешних pinned-модулей `repo@sha` (40-hex), кэш вне дерева, `FAH_MODULE_FETCH_TOKEN` |
| `fah_connection/stdio.py` | bounded stdin для entrypoint-модулей: `DEFAULT_STDIN_LIMIT = 1 MiB`, `read_event_stdin`, `StdinEventTooLarge` (импортируют telegram/github-issue-sync/hello-export/webhook-notify) |
| `fah_connection/console.py` | console-consumer и UI-view реестра (`--view`), собственный bounded `read_stdin_event` (`MAX_STDIN_EVENT_BYTES = 1 MiB`) |
| `fah_connection/errors.py` | общие ошибки контракта `RegistryValidationError`/`ManifestError` |
| `modules.json` | канонический реестр `{version: 1, modules: [...]}` (6 записей) |
| `module.yml` | манифест модуля `console` (kind `ui`) |
| `connectors/telegram/module.yml`, `send.py` | модуль `telegram` (connector): top-level dispatch + consumer |
| `modules/hello-export/` | вендоренный эталонный модуль (kind `workflow`) |
| `modules/webhook-notify/` | вендоренный модуль POST события на URL с HMAC-SHA256 |
| `modules/telegram-digest/` | вендоренный модуль дайджеста (по умолчанию `enabled: false`) |
| `modules/github-issue-sync/` | вендоренный модуль синхронизации события в issue GitHub |
| `modules/_template/` | шаблон манифеста/кода нового leaf-модуля |
| `data/events.jsonl` | event-store (append-only JSONL) |
| `examples/` | готовые payload'ы и изолированные реестры для локального прогона |
| `docs/module-dev-guide.md` | гайд разработчика leaf-модуля «за 10 минут» |
| `fah.config.yml` | identity-карта репозиториев харнеса (A-39); загрузчика в connection нет, файл фиксирует карту |
| `scripts/wake_train.py`, `tests/test_wake_train.py` | пробуждение `manage / merge-train` (`producer-complete` `repository_dispatch`) после `ci` PR и его stdlib-тесты |
| `.github/workflows/telegram.yml` | `integrations / telegram`: jobs `store` → `send` → `ledger` |
| `.github/workflows/ci.yml` | native CI: unit-тесты, тесты Telegram-коннектора и fail-soft job `wake` (будит `merge-train` в `fah-manage-settings` из доверенного `main` на `pull_request` того же репо) |

## Контракт события (`fah-event/v1`)

`client_payload` должен быть JSON-объектом:

- `type` — обязательный непустой тип события (например, `daily_digest`,
  `publish_dispatched`, `agent_failed`, `export_completed`);
- `title` — обязательный непустой заголовок;
- `schema` — опциональный маркер `fah-event/v1`; чужая версия отклоняется
  (`EventValidationError`);
- `detail`, `url` — опциональные строки; `id` — опциональный идентификатор;
- `run_id` — опциональное положительное целое (JSON number или decimal
  string), приводится к канонической десятичной строке без ведущих нулей;
  `"abc"`, дробное, отрицательное, ноль и bool отклоняются;
- `source` — опциональный источник события (`daily`, `publish`, …).

Канонический id события:

1. `id` из payload, если передан;
2. иначе `run:<run_id>:<type>`, если передан `run_id`;
3. иначе `sha256:<hex>` от канонического JSON
   `{type, title, detail, url, source}` (`received_at` не входит).

Повтор без `id`/`run_id` дедуплицируется по тому же контенту. Legacy-запись
без `id` получает стабильный производный ключ из
`run_id+type+title+detail+url+source+received_at` и не схлопывается с другой
legacy-записью. В `event_store` сохраняются только whitelist-поля
`EVENT_FIELDS`: `schema`, `id`, `run_id`, `type`, `title`, `detail`, `url`,
`source`, `received_at`. `received_at` — строгий ISO-8601 UTC с суффиксом `Z`
(дробная часть 1–6 цифр), проверяется и при записи, и при чтении.
Исторические записи без `schema`/`id`/`received_at` читаются, но
присутствующий `received_at` обязан быть валидным.

## Event-store: fail-closed гарантии

- Файл store открывается через `_open_store_file`: `os.O_NONBLOCK`, затем
  `fstat` и `S_ISREG` — FIFO, `/dev/zero` и каталог отклоняются
  (`EventStoreError`, fail-closed, без зависания/OOM).
- Чтение — под `LOCK_SH`, проверка идентификатора и append — под `LOCK_EX`;
  перед append проверяется завершающий newline; незавершённая последняя
  строка после сбоя писателя карантинится в `events.jsonl.quarantine` и
  отрезается до последней валидной строки с fsync; создание файла/каталога
  завершается fsync каталога.
- Некорректный UTF-8/JSONL читается как `EventStoreError`; невалидный
  payload не изменяет store; лишние поля и значения секретов в JSONL не
  сохраняются (redaction через `secret_values_from_env(registry)`).
- Потоковые входы ограничены: файл события читается `read(MAX+1)` после
  `O_NONBLOCK` + `fstat` + `S_ISREG` в `bus.py` (`MAX_EVENT_FILE_BYTES = 1 MiB`),
  `durable_store.py` (`MAX_EVENT_BYTES = 1 MiB`, включая stdin), а также в
  `manifest.py`/`modules.py`; `console.py` читает stdin не более
  `MAX_STDIN_EVENT_BYTES = 1 MiB` (`limit + 1`, превышение —
  `StdinEventTooLarge`, exit 2). Глубокий JSON и слишком длинные
  `id`/`run_id` дают чистый отказ, без traceback.

## Шина store-first и delivery-ledger

`EventBus.publish()`: сначала завершается append, затем событие читается
обратно (до `READ_BACK_ATTEMPTS = 3` попыток; если read-back не удался,
наружу исключение не выходит — диспатчится уже записанный объект), затем
событие уходит подписчикам. Ошибка одного модуля не откатывает запись и не
мешает остальным.

Идентичность события — `event_identity(event)`; успешные доставки пишутся в
delivery-ledger `<store>.delivery/<sha256(identity)>.json` (поля `identity`
и `received_by`) под bounded `flock` (`LEDGER_LOCK_TIMEOUT_SECONDS = 5.0`):
повтор события не перезапускает модули с `delivered`, а до-доставляет
остальным. Битый ledger карантинится в `<path>.corrupt`; ошибка ledger не
отменяет доставку (худший случай — повторная доставка). Активный ack-журнал
успешных доставок — `<store>.acks.jsonl` или `--ack-log` / `FAH_ACK_LOG`.
Console и Telegram — только потребители store.

Пути переопределяются `FAH_EVENT_STORE` (store) и `FAH_MODULES` (реестр).

CLI шины:

```bash
# локальный прогон без GitHub
FAH_EVENT_STORE=/tmp/fah/events.jsonl python3 -m fah_connection.bus \
  --event examples/daily_digest.json

python3 -m fah_connection.bus --event '{"type": "daily_digest", "title": "local"}'
python3 -m fah_connection.bus --event - --dry-run
```

Опции: `--event PATH|JSON|-` (иначе `EVENT_JSON`), `--store`, `--registry`,
`--ack-log`, `--dry-run` (валидирует и печатает нормализованное событие без
записи и запуска модулей). Коды выхода: `0` — событие обработано (ожидаемые
пропуски не ошибка), `1` — хотя бы один модуль в статусе
`error|timeout|unhealthy|invalid`, `2` — событие отклонено до append.

## Durable event-store в GitHub Actions (вариант A)

`fah-core#299`, вариант A: `contents: write` + commit-шаг в этом же
репозитории (`fah_connection/durable_store.py`), без внешнего сервиса.
Workflow `integrations / telegram` (`.github/workflows/telegram.yml`):

- триггер только `repository_dispatch` типа `harness-event`; concurrency-группа
  `integrations-telegram-event-store`, `cancel-in-progress: false` (concurrency
  не заменяет retry: третий dispatch может вытеснить pending);
- durable-коммиты `store` и `ledger` идут в незащищённую ветку
  `EVENT_STORE_BRANCH: event-store` (push бота в защищённый `main`
  отклоняется GH006; bootstrap-шаг создаёт ветку от HEAD, если её нет);
- payload передаётся через временный файл `$RUNNER_TEMP/event.json` (шаг с
  `EVENT_JSON` в env — только запись файла; в `send` переменная
  экспортируется в рантайме из скачанного артефакта), чтобы произвольный
  текст payload'а не попадал в env-дамп лога;
- job `store` (`contents: write`): `python3 -m fah_connection.durable_store
  append --repo . --store data/events.jsonl --branch "$EVENT_STORE_BRANCH"
  --event "$EVENT_FILE" --attempts 5`, затем artifact `event-payload`
  (1 день); outputs `status`: `appended|duplicate|invalid|failed`;
- job `send` (`contents: read`, `persist-credentials: false`, без
  `GITHUB_TOKEN`, `if: needs.store.outputs.status != 'invalid'`): скачивает
  `event-payload`, запускает `python3 connectors/telegram/send.py` с
  `TELEGRAM_BOT_TOKEN`/`TELEGRAM_CHAT_ID`, выгружает artifact
  `delivery-ledger` (`data/events.jsonl.delivery`, без `*.corrupt`, 1 день);
- job `ledger` (`contents: write`, `if: always() && needs.store.result ==
  'success' && needs.store.outputs.status != 'invalid'`):
  `python3 -m fah_connection.durable_store commit-ledger --repo .
  --ledger data/events.jsonl.delivery --branch "$EVENT_STORE_BRANCH"
  --attempts 5`.

Порядок A2: commit события → доставка модулям → commit delivery-ledger.
Семантика доставки — at-least-once: сбой между commit события и доставкой
повторит доставку всем модулям; сбой между доставкой и commit ledger
повторит доставку модулям, чей success не закоммичен.

Гарантии `durable_store.py`:

- push-конфликт разрешает ограниченный retry-цикл (`--attempts`, default 5):
  `git fetch origin` → `reset --hard origin/<branch>` → заново
  `EventStore.append` к свежему дереву (идемпотентность по каноническому id
  перепроверяется) → commit → push; исчерпание попыток — `DurableStoreError`
  (падающий run), force-push запрещён;
- коммитятся только allowlist-пути (`data/events.jsonl` и JSON ledger),
  автор `github-actions[bot]`, пустой коммит не создаётся, неожиданные пути
  в worktree валят шаг; `.quarantine`, `*.acks.jsonl`, `*.corrupt` не
  коммитятся никогда (`.gitignore`: `*.delivery/*`, `!*.delivery/*.json`);
- имена ledger-файлов проверяются fail-closed на
  `^[0-9a-f]{64}\.json$` (path traversal невозможен); при слиянии
  `received_by` объединяется, `delivered` не понижается, несовпадение
  identity или битый ledger — fail-closed;
- значения секретов redactятся `EventStore` до append; URL с credentials
  вырезаются из вывода git/ошибок; невалидный payload — `status=invalid`,
  store не меняется, exit 0.

Ограничения варианта A: `events.jsonl` растёт в git-истории неограниченно
(ротация/compaction вне объёма), а секрет, попавший в коммит, остаётся в
истории навсегда — поэтому redaction обязателен до append.

## Реестр модулей, манифесты и внешние pinned-модули

`modules.json`: `version` — целое `1`; `modules` — список записей только с
ключами `name`, `repo`, `manifest`, `enabled`, `sha` (опционально); `manifest`
— безопасный относительный путь к `module.yml` внутри каталога реестра (для
записи с `sha` — внутри fetched-дерева); `enabled` — bool (по умолчанию
`true`), модуль исполняется только если включён и в реестре, и в манифесте
(fail-closed); `sha` — полный 40-hex commit SHA внешнего leaf-модуля. Запись
без `sha` вендорена в дереве `fah-connection`; с `sha` — внешний источник:
`fah_connection/sources.py` забирает `repo` строго на этом SHA во внешний
кэш (`FAH_MODULE_CACHE` или `$XDG_CACHE_HOME/fah-connection/modules`, кэш
внутри дерева шины отвергается), сверяет `HEAD == sha`, валидирует fetched
`module.yml` и перепроверяет traversal/symlink; ошибка → запись в `failures`,
модуль не исполняется и не подменяется вендоренной копией. Токен приватного
источника — только `FAH_MODULE_FETCH_TOKEN` (передаётся git через env, не в
argv/логи, модулю не передаётся никогда — `executor.LOADER_ONLY_ENV`).

`module.yml` (строгий контракт `fah_connection/manifest.py`): обязательные
`name`, `kind` (`connector`/`ui`/`workflow`), `entrypoint`, `healthcheck`;
опциональные `enabled`, `subscribe`, `publish`, `required_secrets`.
`entrypoint` — относительный posix-путь к существующему файлу внутри
каталога манифеста (абсолютные пути, `..`, `./`-префикс, `\`, symlink за
корень запрещены). `subscribe` — имена событий, разрешён хвостовой wildcard
`telegram.*`; `publish` — только точные имена; `subscribe: ["*"]` запрещён.
`required_secrets` — только ИМЕНА переменных `[A-Z][A-Z0-9_]*`.
`healthcheck` — `command` (`command`-строка без `$`/backtick/переводов строк
или `argv`), `http` (`url`, `expect_status`, `timeout_seconds`) или `tcp`
(`host`, `port`, `timeout_seconds`).

Текущий реестр `modules.json` (6 записей, все `repo` =
`free-autonomy-harness/fah-connection`, без `sha`):

| Модуль | kind | enabled | Подписки | required_secrets (имена) |
|---|---|---|---|---|
| `console` (`module.yml`) | `ui` | true | `daily_digest`, `agent_failed`, `publish_dispatched`, `export_completed` | — |
| `telegram` (`connectors/telegram/module.yml`) | `connector` | true | те же 4 | `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID` |
| `hello-export` (`modules/hello-export/module.yml`) | `workflow` | true | `daily_digest`, `agent_failed`, `publish_dispatched` | `FAH_HELLO_EXPORT_OUT` |
| `webhook-notify` (`modules/webhook-notify/module.yml`) | `connector` | true | те же 4 | `FAH_WEBHOOK_URL`, `FAH_WEBHOOK_SECRET` |
| `telegram-digest` (`modules/telegram-digest/module.yml`) | `connector` | **false** (и в реестре, и в манифесте) | те же 4 | `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID` |
| `github-issue-sync` (`modules/github-issue-sync/module.yml`) | `connector` | true | те же 4 | `GITHUB_TOKEN`, `FAH_ISSUE_REPO`, `FAH_ISSUE_SYNC_MODE` |

`hello-export` дополнительно публикует `export_completed` (`publish`).

Проверка и нормализованный вывод:

```bash
python3 -m fah_connection.manifest modules/hello-export/module.yml --json
python3 -m fah_connection.modules --registry modules.json
python3 -m fah_connection.modules --registry modules.json --health
```

## Исполнение модулей (изоляция)

Модуль не импортируется в процесс шины (`fah_connection/executor.py`): каждый
entrypoint и healthcheck запускается отдельным subprocess-ом:

- `cwd` — каталог манифеста модуля (для внешнего pinned — fetched-каталог);
- таймауты: 30 с на entrypoint (`DISPATCH_TIMEOUT_SECONDS`), 5 с на
  command-healthcheck (`HEALTHCHECK_TIMEOUT_SECONDS`; http/tcp — из
  манифеста); по таймауту убивается вся группа процессов (SIGKILL), процесс
  запускается лидером сессии;
- окружение: только `PATH`, `LANG`, `LC_ALL`, `TZ`, `TMPDIR`, `PYTHONPATH`
  (каталог модуля + корень шины) и `PYTHONIOENCODING`; значения
  `required_secrets` этого модуля — только для entrypoint, healthcheck
  секретов не получает вообще; `FAH_MODULE_FETCH_TOKEN` не передаётся даже
  при объявлении в `required_secrets`;
- событие передаётся в stdin как JSON сохранённого события (не сырого
  payload); коды exit: `0` — delivered, `3` — skipped (`consume` вернул
  `False`/`EXIT_SKIPPED`), остальные — error; таймаут — `timeout`;
- stdout/stderr ретранслируются с маскировкой значений секретов модуля;
  текст ошибок не логируется; статусы в результате — `delivered`, `skipped`,
  `disabled`, `missing-secrets`, `unhealthy`, `timeout`, `error`;
- падение/таймаут/нездоровый healthcheck дают статус и не прерывают
  остальных; ошибка реестра не откатывает append.

## Коннекторы и модули

- **Telegram** (`connectors/telegram/send.py`): один и тот же `send.py` в
  двух ролях — top-level dispatch (задан `EVENT_JSON`: `EventBus().publish_json`,
  затем exit 0) и модуль-подписчик шины (событие в stdin; пустой stdin/терминал
  → skip с кодом 0; отсутствие секретов или неудачная отправка → `EXIT_SKIPPED`
  = 3, шина ставит `skipped`). Отправка — Bot API `sendMessage`, текст режется
  до `MAX_TEXT_LENGTH = 3900`. `TELEGRAM_BOT_TOKEN`/`TELEGRAM_CHAT_ID` — только
  из env; токен не печатается. HTTP 429, 5xx и сетевые ошибки повторяются с
  backoff (`retry_after` учитывается, не более 30 с, отрицательное → 0);
  HTTP 200 с `{"ok": false}` — тоже недоставка, успех только при `ok is true`.
  `healthcheck()` — локальный, без сети и секретов.
- **github-issue-sync**: событие шины → создание/обновление issue в целевом
  репозитории. Дедуп по маркеру `<!-- fah-issue-sync:key=<32 hex> -->`:
  key — первые 32 hex sha256 нормализованного `id` события
  (`hexdigest()[:32]`, `KEY_RE = ^[0-9a-f]{32}$`), managed-блок
  `<!-- fah:managed:begin/end -->` обновляется идемпотентно, ручные правки
  вне блока сохраняются. `FAH_ISSUE_SYNC_MODE`: `dry-run` или
  `live` (любое иное значение = `dry-run`); dry-run полностью офлайн.
  `GITHUB_TOKEN` — fine-grained с `issues:write` только на целевой репо;
  `FAH_ISSUE_REPO` — `owner/repo`.
- **webhook-notify**: POST канонического JSON (`sort_keys`, компактные
  разделители, UTF-8) на `FAH_WEBHOOK_URL` с HMAC-SHA256 подписью
  `FAH_WEBHOOK_SECRET`: `X-FAH-Signature: sha256=<hmac>` по
  `<X-FAH-Timestamp>.<raw_body>`; заголовки `Content-Type`, `User-Agent`,
  `X-FAH-Event-Id`, `X-FAH-Event-Type`, `X-FAH-Timestamp` (unix seconds),
  `X-FAH-Delivery-Attempt` (1..3), `X-FAH-Signature`; 2xx = доставлено. Обе
  переменные обязательны (иначе `missing-secrets`).
- **hello-export**: эталонный вендоренный модуль; `consume` дописывает событие
  строкой JSONL в `FAH_HELLO_EXPORT_OUT` (или `data/hello-export.jsonl`) и
  возвращает `False` при ошибке записи; `healthcheck` проверяет каталог
  экспорта; `main()` читает событие из stdin. Внешний pinned-источник не
  предоставлен — остаётся вендоренным.
- **telegram-digest**: выключен намеренно (`enabled: false` в `modules.json`
  и в `module.yml`); включение обоих `telegram` и `telegram-digest` на одном
  чате даёт двойные сообщения. Для изолированного прогона есть реестр
  `examples/registries/telegram-digest/`.

Секреты живут только в GitHub Secrets/env; в `modules.json`, `module.yml`,
`data/events.jsonl`, коде и логах их быть не должно.

## Console-view и console consumer

- `python3 -m fah_connection.console --view --registry modules.json` печатает
  JSON-массив карточек модулей: `name`, `kind`, `enabled` (effective = AND
  реестра и манифеста), `repo`, `manifest`, `subscribe`, `publish`,
  `required_secrets` (только имена), `healthcheck` (тип). Значения секретов в
  view не попадают никогда.
- `python3 -m fah_connection.console [--store PATH] [--registry PATH]`: при
  событии в stdin рендерит его; без stdin (или терминал) рендерит весь
  event-store. `read_stdin_event` ограничен `MAX_STDIN_EVENT_BYTES = 1 MiB`
  (`limit + 1`), превышение — `StdinEventTooLarge` (подкласс `ValueError`,
  фиксированное сообщение без эха, exit 2); некорректный JSON/не-объект —
  exit 2. `--healthcheck` — exit 0/1.
- Комментарии в `console.py` ссылаются на `fah_connection/stdio.py`; модуль
  теперь есть (`read_event_stdin`, PR #26), но `console.py` оставил свой
  дублирующий `read_stdin_event` (`MAX_STDIN_EVENT_BYTES = 1 MiB`).

## Устаревшее (не использовать)

- Старое имя `harness-integrations` заменено на `fah-connection` (CV156,
  редиректит); каноническое — `fah-connection`.
- `fah_connection/stdio.py` есть на live `main` (`read_event_stdin`,
  `DEFAULT_STDIN_LIMIT = 1 MiB`); `console.py` по-прежнему использует свой
  `read_stdin_event`.
- Push durable-коммитов в `main` не работает (GH006: main защищён) — только
  ветка `event-store`; bypass branch protection не использовать.
- `fah_connection/durable_store.py` и `data/events.jsonl.delivery/*.corrupt`,
  `*.quarantine`, `*.acks.jsonl` не коммитить; сырой payload не передавать
  через env `EVENT_JSON` в шагах `store`/`send`.
- `EVENT_JSON` — только legacy/локальный вход; в workflow payload идёт
  временным файлом.
- Внешние модули без `sha` или с плавающими ссылками (ветка/тег/короткий SHA)
  запрещены контрактом; `NYAD` записи в `modules.json` не имеет (внешний
  `repo@sha` владельцем не предоставлен).

## Команды тестов (fah-connection)

```bash
pip install -r requirements.txt
python3 -m unittest discover -s tests -v
python3 -m unittest discover -s connectors/telegram -p 'test_*.py' -v
```

На live `main` `9e37fdc` (2026-12-29): `Ran 481 tests` — `OK`, плюс
`Ran 20 tests` — `OK` для Telegram-коннектора. Тесты используют временные
модули, локальные временные git-репозитории для loader и mock
HTTP/sleep: секретов и сети не требуют. `requirements.txt`: `PyYAML>=6.0,<7`.
Тот же набор команд выполняет native `ci.yml` (`pull_request`,
`workflow_dispatch`).
