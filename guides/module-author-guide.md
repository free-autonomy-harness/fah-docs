# Как создать модуль для FAH

Практический гайд для внешнего разработчика или ИИ-агента, который делает
первый модуль для Free Autonomy Harness (FAH) в **своём** репозитории, не
меняя ядро харнеса. Гайд описывает канонический контракт и честно разделяет:
что уже работает на `main`, а что ещё только проектируется.

Роли репозиториев (подробнее — [architecture/architecture.md](../architecture/architecture.md)):

| Роль | Репозиторий | Ответственность |
|---|---|---|
| Ядро / база | `fah-core` | канонический контракт `module.yml` и `modules.json` — `scripts/module_manifest.py`, JSON-схема, producer-side event-store |
| Шина | `fah-connection` | event-store (JSONL), реестр модулей, dispatch событий, health-check, коннекторы |
| Хост / UI | `fah-console` | читает публичные `events.jsonl` и `modules.json`, рисует панели «События» и «Модули» |
| Модуль | ваш отдельный репозиторий | `module.yml`, entrypoint, healthcheck, тесты, README |

Модуль — это отдельный репо-плагин. Он подключается к шине записью в реестр,
а не правкой кода ядра. Ядро (`fah-core`) задаёт и валидирует канонический
контракт манифеста и реестра (`scripts/module_manifest.py`), но само модули
не запускает. Реестр читает шина: `fah_connection/modules.py` загружает
`modules.json`, вызывает entrypoint и healthcheck модулей; `fah-connection`
хранит события и раздаёт их подписчикам; `fah-console` показывает ленту и
список модулей.

## 1. Статус: что уже работает и что ещё нет

Проверено по коду `origin/main` на 2026-12-15, обновлено по live 2026-12-28.

> **Про `hello-export`.** Модуль уже вендорен на `main` шины и включён в
> реестр (`modules/hello-export/module.yml`); PR `fah-connection#3` смержен
> 2026-12-16. Упоминания ветки `feat/hello-export-e2e` в гайде исторические.

### Уже работает

- **Event-store JSONL в `fah-connection`** (`fah_connection/event_store.py`):
  append-only, `flock` на время проверки идентификатора и записи, `fsync`,
  нормализация по whitelist полей. Повтор с тем же `id` (или `run_id`, если
  `id` нет) не добавляет вторую строку.
- **Store-first шина** (`fah_connection/bus.py`): сначала durable append,
  затем чтение сохранённого события обратно и только потом dispatch.
  Сломанный реестр или падение модуля не откатывают append.
- **Изоляция падений модулей** (`fah_connection/modules.py`,
  `tests/test_modules_isolation.py`, `tests/test_bus.py`): исключение или `SystemExit`
  одного модуля даёт статус `error`, остальные модули продолжают работу.
  Недоступный health-check → `unhealthy`, отсутствие секрета →
  `missing-secrets`, `enabled: false` → `disabled`.
- **Реестр и шаблон манифеста** (`modules.json`, `module.yml`,
  `fah_connection/manifest.py`): канонический реестр
  `{version, modules[{name, repo, manifest, enabled}]}`, строгая валидация
  `module.yml`, health-check и диспетчеризация через subprocess.
- **Канонический строгий валидатор** в ядре
  (`scripts/module_manifest.py`, `scripts/module_manifest.schema.json`,
  `tests/test_module_manifest.py`): fail-closed проверка `module.yml` и
  `modules.json`, без сети и без запуска модулей.
- **Console читает публичные файлы** (`src/eventBus.ts`, `src/config.ts`):
  только GET, без токенов; лента `events.jsonl` и реестр `modules.json`.
- **Продюсер `harness-event`** в ядре (`scripts/daily.py`, функция
  `kick_integrations`): `repository_dispatch` с payload
  `{id, type, title, detail, url[, run_id]}` в `fah-connection`.

### Загрузчик `repo@sha` и durable event-store (есть на main)

- **Загрузчик внешнего модуля (`repo@sha`) существует**:
  `fah_connection/sources.py` (`ModuleSourceLoader`, `normalize_pin`) и
  `fah_connection/modules.py` поддерживают запись реестра с полем `sha` —
  полный 40-hex commit SHA. Loader забирает репозиторий строго на этом SHA
  во внешний кэш (`FAH_MODULE_CACHE` или `$XDG_CACHE_HOME/fah-connection/modules`,
  кэш внутри дерева шины отвергается), после checkout сверяет `HEAD == sha`;
  ветки/теги/`latest`/сокращённый SHA запрещены. Токен приватного репо —
  `FAH_MODULE_FETCH_TOKEN` (env, не попадает в argv/логи/окружение модуля).
  Канонический валидатор ядра (`fah-core/scripts/module_manifest.py`)
  разрешает опциональный `sha` в записи `modules.json` (`ALLOWED_REGISTRY_ENTRY_KEYS`
  включает `sha`, проверяется `COMMIT_SHA_RE ^[0-9a-fA-F]{40}$`).
- **Durable event-store в GitHub Actions есть**:
  `fah_connection/durable_store.py` (вариант A — `contents: write` +
  commit-шаг в том же репо, без внешних сервисов) коммитит событие в ветку
  `event-store` (незащищённая ветка; `main` защищён и push бота в него
  отклоняется) с ограниченным retry, затем коммитит delivery-ledger
  (`data/events.jsonl.delivery/`). Вход `telegram.yml`:
  repository_dispatch `harness-event`, порядок commit события → доставка →
  commit ledger (at-least-once). См. `fah-connection/README.md`, раздел
  «Durable event-store в GitHub Actions».
- **Переключение console на `fah-connection`** (ещё не сделано): по-прежнему
  `EVENT_BUS_REPO` = `KEY_VAULT_REPO` = `fah-core` (`fah-console/src/config.ts`),
  console читает `data/` из ядра, а не единый store организации в
  `fah-connection`.
- ~~**Sandbox / subprocess-исполнение.**~~ Реализовано:
  `fah_connection/executor.py` запускает entrypoint и healthcheck отдельным
  subprocess (таймауты 30 s / 5 s) с минимумом env и только собственными
  `required_secrets` модуля.
- ~~**Единый формат реестра.**~~ Сведено: шина читает канонический реестр
  `{version, modules[{name, repo, manifest, enabled}]}` и валидирует
  `module.yml` контрактом ядра (`fah_connection/manifest.py`).
- **`id`/`run_id` от продюсеров.** Store принимает их, а без них выводит
  канонический `id` из содержимого, так что дедуп работает и без
  идентификатора. Продюсер `core / daily` (`kick_integrations` /
  `integration_payload`) сам вычисляет детерминированный `id` по
  run+type+url и шлёт `run_id` из `GITHUB_RUN_ID`, если это положительное
  целое.

### Решения владельца (2026-12-14), на которые ориентируется гайд

| Решение | Что значит для модуля |
|---|---|
| Канон = строгий формат ядра | `module.yml`/`modules.json` валидируются по `scripts/module_manifest.py`, а не по мягкому парсеру шины |
| Event-store один на организацию, в `fah-connection` | не храните события в репо модуля; читайте/пишите только через шину |
| `id`/`run_id` шлют продюсеры | ваш модуль, публикующий события, обязан передавать стабильный `id` (или `run_id`) |
| Исполнение модуля — subprocess с таймаутом и только `required_secrets` | не полагайтесь на чужие переменные окружения и не работайте дольше таймаута |
| Загрузка `repo@sha` (уже работает) | модуль должен быть самодостаточным: один репо, без соседних модулей |

## 2. Контракт `module.yml`

Канонический контракт задаёт `fah-core/scripts/module_manifest.py`
(докстринг модуля и код — единственный авторитет; JSON-схема зеркалит его
для редакторов). Верхний уровень YAML — строго mapping с разрешёнными
ключами.

Пример ниже живой: `modules/hello-export/module.yml` уже на `main` шины
(вендорен на фиксированном SHA). Сам манифест описан в канонической форме ядра.

```yaml
name: hello-export
kind: workflow
entrypoint: hello_export/events.py
enabled: true
subscribe:
  - daily_digest
  - agent_failed
  - publish_dispatched
publish:
  - export_completed
required_secrets:
  - FAH_HELLO_EXPORT_OUT
healthcheck:
  type: command
  argv: [python3, hello_export/events.py, --healthcheck]
```

Поля:

| Поле | Обяз. | Тип / правило |
|---|---|---|
| `name` | да | строка `^[a-z0-9][a-z0-9_-]{1,62}$`; то же имя в записи реестра |
| `kind` | да | `connector`, `ui` или `workflow` |
| `entrypoint` | да | безопасный относительный posix-путь внутри репо модуля; файл обязан существовать |
| `enabled` | нет | bool, по умолчанию `true` (строки `"true"` запрещены) |
| `subscribe` | нет | список имён событий `^[a-z0-9][a-z0-9._-]{0,126}$`; разрешён хвостовой `.*` (`telegram.*`); по умолчанию `[]` |
| `publish` | нет | список точных имён событий, wildcard запрещён; по умолчанию `[]` |
| `required_secrets` | нет | только имена `^[A-Z][A-Z0-9_]*$`, без значений; по умолчанию `[]` |
| `healthcheck` | да | command-строка, `{type: command, command}`, `{type: command, argv}`, `{type: http, ...}` или `{type: tcp, ...}` |

Правила `entrypoint`: запрещены абсолютные пути, `..`, `.`, `\`, префикс
`./`, Windows-диск, выход за корень модуля через symlink; длина до 512
символов. Правила `healthcheck` описаны в разделе 6.

Валидатор **fail-closed**: любое отклонение — ошибка. В частности,
запрещены неизвестные ключи, ключи не-строки, неправильные типы, дубликаты
YAML-ключей и элементов списков, вложенность глубже 24 уровней, файл больше
256 KiB, а также секретоподобные ключи и значения на любой глубине
(`token`, `api_key`, `password`, `secret`, `auth`, ...; `ghp_...`, `sk-...`,
`xox...`, `AKIA...`, `Bearer ...`; секрет в query-параметре URL).

Проверка манифеста локально:

```bash
git clone https://github.com/free-autonomy-harness/fah-core
cd fah-core
python3 -m scripts.module_manifest /path/to/hello-export/module.yml
```

Валидатор ничего не запускает и никуда не ходит по сети. Это только контракт
формы; исполнение и sandbox — зона шины.

### Шина читает тот же канон

`fah_connection/modules.py` на `main` шины читает канонический реестр
`{version, modules[{name, repo, manifest, enabled}]}` и загружает каждый
`module.yml` строгим контрактом ядра (`fah_connection/manifest.py`).
Отдельного «рантаймного» формата больше нет: одно объявление — `module.yml`
плюс запись реестра.

## 3. Registry-запись

### Канонический формат ядра

`modules.json` — JSON-объект рядом с каталогом манифестов:

```json
{
  "version": 1,
  "modules": [
    {
      "name": "hello-export",
      "repo": "your-org/hello-export",
      "manifest": "hello-export/module.yml",
      "enabled": false
    }
  ]
}
```

- `version` — по умолчанию 1; сейчас допустимо только `1`.
- `modules` — обязательный список (может быть пустым), не больше 64 записей.
- Запись: `name` (обязателен, совпадает с `name` в `module.yml`), `repo`
  (обязателен, `owner/repo`), `manifest` (по умолчанию `module.yml`;
  относительный путь внутри каталога реестра, имя файла строго
  `module.yml`/`module.yaml`), `enabled` (bool, по умолчанию `true`).
- Дубликаты `name`, неизвестные ключи, дубликаты JSON-ключей и манифесты
  вне каталога реестра отклоняются (несколько модулей в одном `repo`
  допустимы: `repo` может повторяться).
- Манифест и файл entrypoint должны физически существовать в checkout:
  валидатор ядра резолвит `manifest` от каталога реестра и `entrypoint` от
  каталога манифеста (в том числе для записи с `sha`: он проверяет форму
  полного 40-hex SHA, но `manifest` всё равно обязан существовать по пути
  от каталога реестра, имя в нём совпадать с `name` записи; без сети). Внешний pinned-
  модуль (`sha`) забирает и валидирует по fetched-дереву `repo@sha` шина
  (`fah_connection/modules.py`, загрузчик `fah_connection/sources.py` — см.
  раздел «Загрузчик `repo@sha` и durable event-store» выше).
  Запись **без** `sha` означает вендоренный модуль — код рядом с манифестом
  в `fah-connection`.
  На `main` реестр уже канонический: все 6 модулей (`console`, `telegram`,
  `hello-export`, `webhook-notify`, `telegram-digest`, `github-issue-sync`)
  вендорены в самом `fah-connection` со своими `module.yml` без `sha`.

Проверка реестра:

```bash
python3 -m scripts.module_manifest /path/to/modules.json
```

### Формат шины

`fah-connection/modules.json` на `main` уже в каноническом виде:
`{version: 1, modules: [{name, repo, manifest, enabled}, ...]}` — записи
ссылаются на `module.yml`, а не на импортируемые функции. Поведение модуля
(entrypoint, healthcheck, события, секреты) описывает только `module.yml`.

### Что читает console

UI (`src/eventBus.ts`) ожидает `modules.json` как **JSON-массив** записей
вида `{name, kind, enabled, healthcheck, repo, readme, entrypoint}`; поле
`healthcheck` может быть https-ссылкой, `repo` превращается в ссылку на
GitHub, `readme`/`entrypoint` — в blob-ссылки. Это read-модель для
отображения, а не канонический реестр. Пока console не переключён на store
организации, не ориентируйтесь на неё как на контракт подключения.

## 4. Контракт событий

Событие шины — один JSON-объект в строке append-only файла JSONL. Схема
строки, которую пишет `fah_connection/event_store.py`:

```json
{"schema":"fah-event/v1","type":"publish_dispatched","title":"[fain] #43","detail":"success via minimax","url":"https://example.com/run/43","received_at":"2026-01-02T03:04:05.000Z","source":"publish","id":"publish-43","run_id":43}
```

| Поле | Обяз. | Правило |
|---|---|---|
| `type` | да | непустая строка, обрезается по краям |
| `title` | да | непустая строка |
| `detail` | нет | строка, по умолчанию `""` |
| `url` | нет | строка, по умолчанию `""` |
| `received_at` | нет | ставит store: ISO-8601 UTC с миллисекундами и `Z`; из payload не берётся |
| `source` | нет | строка, по умолчанию `repository_dispatch` |
| `id` | нет | строка или целое → строка; главный идентификатор; при отсутствии `id`/`run_id` выводится канонический id |
| `run_id` | нет | положительное целое (number или decimal string); fallback-идентификатор |

Всё остальное из payload отбрасывается: лишние поля в store не попадают.
Store пишет `schema: "fah-event/v1"`, редактирует значения разрешённых полей
(известные значения секретов модулей, query-параметры URL вида `?token=` и
`Bearer ...`) и выводит канонический `id`: явный `id` → `run:<run_id>:<type>`
→ sha256 содержимого. Поэтому событие дедуплицируется и без `id`/`run_id` от
продюсера; `run_id` принимается только положительным целым.

Producer-side `fah-core/scripts/event_store.py` делает то же самое (schema,
redaction, вывод `id` из `run_id` или хэша содержимого). Кода по-прежнему два;
решение владельца — один store организации в `fah-connection`.

### Идемпотентность

Дедупликация есть только на **append**: идентификатор события — `("id", id)`,
иначе `("run_id", f"{run_id}:{type}")`, иначе производный `("legacy", sha256)`
по полям/`received_at`. Повтор с тем же ключом не добавляет строку в store, но
модули, которым это событие ещё не доставлено с `delivered`, получают его
повторно (delivery-ledger шины). И consume может быть вызван повторно: ручной
replay, перезапуск после падения, другой подписчик, повторная публикация с
другим `id`.
Поэтому обработчик обязан быть **идемпотентным по ключу события**:

```python
import hashlib
import json


def event_key(event: dict) -> str:
    if event.get("id"):
        return f"id:{event['id']}"
    if event.get("run_id"):
        return f"run:{event['run_id']}"
    canonical = json.dumps(
        {k: event.get(k) for k in ("type", "title", "detail", "url", "source")},
        ensure_ascii=False,
        sort_keys=True,
    )
    return "sha256:" + hashlib.sha256(canonical.encode("utf-8")).hexdigest()
```

Перед побочным эффектом проверьте ключ в своём состоянии, после эффекта
запишите его атомарно (temp-файл + `os.replace`). Побочный эффект тоже
должен быть идемпотентным: upsert вместо double-append, стабильное имя файла
вместо новой копии, проверка «уже отправлено» до отправки.

### Fail-closed

Модуль должен отказываться от обработки, а не делать её наполовину:

- невалидное событие (нет `type`/`title`, неверный тип поля) → исключение;
- нет обязательной конфигурации/секрета → не выполнять работу;
- ошибка записи/сети → `False` или исключение, но не `True`;
- никогда не возвращайте `True`, если эффект не применён.

Шина при этом fail-soft по отношению к модулям: append уже зафиксирован,
исключение или `SystemExit` модуля ловятся, остальные модули получают
событие. Статусы результата dispatch: `delivered`, `skipped` (обработчик
вернул `False`), `error`, `disabled`, `missing-secrets`, `unhealthy`,
`timeout` (entrypoint превысил 30 с); на уровне шины возможен `invalid` для
сломанного реестра.

### Изоляция падений

- Один модуль не может отменить append или остановить других.
- Каждый entrypoint исполняется отдельным процессом (`executor.py`):
  событие приходит JSON'ом в `stdin`, `cwd` — каталог модуля, мутировать
  событие соседа невозможно; `0` → `delivered`, `3` → `skipped`, иначе
  `error`, таймаут 30 с → `timeout`.
- Не полагайтесь на порядок модулей и на их глобальное состояние.
- Долгая работа упирается в таймаут 30 с на entrypoint (и 5 с на healthcheck):
  один короткий запрос с таймаутом, ограниченное число попыток, ошибка наружу.

## 5. `required_secrets`: только имена

`required_secrets` — список **имён** переменных окружения, например
`TELEGRAM_BOT_TOKEN` или `FAH_HELLO_EXPORT_OUT`. Значения в манифест,
реестр, код, тесты, README, событие или лог не попадают никогда:

- значения живут в secret store (GitHub Actions secrets/variables) или в
  окружении локального запуска;
- шина проверяет только наличие непустого значения; отсутствие даёт
  `missing-secrets` и пропуск модуля, остальные модули работают;
- в целевом контракте (решение владельца) модуль-подпроцесс получает
  **только свои** `required_secrets`, без остального окружения шины. Не
  читайте чужие токены и не рассчитывайте, что они вообще будут;
- если модулю нужна обязательная не-секретная конфигурация (путь вывода,
  каталог), её тоже объявляют именем в `required_secrets` — другого канала
  передачи окружения контракт не даёт (пример такого имени в этом гайде —
  `FAH_HELLO_EXPORT_OUT`);
- значения секретов маскируйте в логах; текст исключений с конфигурацией не
  печатайте.

## 6. Healthcheck

Канонические формы (`scripts/module_manifest.py`):

```yaml
healthcheck: python3 bus.py --healthcheck     # command-строка
```

```yaml
healthcheck:
  type: command
  argv: [python3, hello_export/events.py, --healthcheck]
```

```yaml
healthcheck:
  type: http
  url: https://console.example/healthz
  expect_status: 200        # по умолчанию 200
  timeout_seconds: 5       # по умолчанию 5, диапазон (0, 30]
```

```yaml
healthcheck:
  type: tcp
  host: 127.0.0.1
  port: 8080
  timeout_seconds: 5
```

Требования контракта (и хорошая практика независимо от рантайма):

- command-строка не содержит `$`, backtick, переводов строки и имён
  `required_secrets` — интерполяция окружения запрещена контрактом;
- healthcheck не должен требовать секреты и обязан работать без них;
- healthcheck быстрый, без побочных эффектов и без обязательной сети;
- `enabled: false` = `disabled`, healthcheck не вызывается.

Что делает рантайм шины на `main`: healthcheck из `module.yml` запускается
отдельным subprocess (`cwd` каталога модуля) с таймаутом 5 s (entrypoint —
30 s), env = только базовые переменные (`PATH`, `LANG`, `LC_ALL`, `TZ`,
`TMPDIR`, `PYTHONPATH` = каталог модуля + корень шины, `PYTHONIOENCODING`),
без `required_secrets`; `false`, исключение или таймаут = `unhealthy`, модуль
пропускается.

Держите healthcheck маленьким и совместимым с формами из раздела 2.

## 7. Подключение через PR в `fah-connection`

Путь (формат реестра и загрузчик `repo@sha` уже на `main`):

1. **Подготовьте репо модуля.** `module.yml` в корне, entrypoint-файл,
   тесты, README, ни одного секрета. Проверьте манифест каноническим
   валидатором (раздел 2).
2. **Сделайте форк `fah-connection` и ветку.** Не пушьте в `main`.
3. **Добавьте манифест и запись реестра.** Два пути:
   - вендоренный: каталог `modules/<name>/` с `module.yml` и кодом; в
     `modules.json` — запись
     `{"name": "<name>", "repo": "<owner>/<repo>", "manifest": "modules/<name>/module.yml", "enabled": false}` (без `sha`);
   - внешний pinned-модуль: запись
     `{"name": "<name>", "repo": "<owner>/<repo>", "manifest": "module.yml", "sha": "<полный 40-hex commit SHA>", "enabled": false}`
     — код остаётся в репо модуля на этом SHA, loader забирает его сам.
4. **Проверьте реестр и health-check** в checkout шины:
   ```bash
   python3 -m fah_connection.modules --registry modules.json --health
   ```
   Секреты для локальной проверки берите только из своего окружения, не
   коммитьте их.
5. **Прогоните тесты шины:** `python3 -m unittest discover -s tests -v`.
6. **Откройте PR** с описанием: имя модуля, события, которые он слушает и
   публикует, список `required_secrets` (только имена), как проверяли.
   Секреты в PR не прикладывать; их добавляет владелец репозитория в
   настройках.
7. **После merge** включите `enabled: true` отдельным PR только после
   успешного health-check и smoke-события. До этого модуль остаётся
   выключенным и не мешает шине.
8. **Откат** — `enabled: false`; append и другие модули не затрагиваются.

Шина читает тот же канонический реестр, что и ядро: инлайн-формата с
восемью полями больше нет. Код модуля либо вендорен в checkout шины рядом с
манифестом (запись без `sha`), либо подтягивается загрузчиком `repo@sha`
(запись с полным 40-hex `sha`, см. `fah_connection/sources.py`).

## 8. Локальное тестирование

В чистом checkout `fah-connection` (ветка `main`):

```bash
python3 -m unittest discover -s tests -v
```

Сквозной smoke шины на текущем `main` (значения переменных — пример):

```bash
export FAH_EVENT_STORE=/tmp/fah/events.jsonl
export FAH_MODULES=/path/to/fah-connection/modules.json

EVENT_JSON='{"type":"daily_digest","title":"local smoke","id":"local-1"}' \
  python3 -m fah_connection.bus
```

- `FAH_EVENT_STORE` — путь к JSONL event-store (иначе `data/events.jsonl`
  в репо шины).
- `FAH_MODULES` — путь к реестру модулей (иначе `modules.json` в корне
  шины). На `main` в нём 6 вендоренных модулей (`console`, `telegram`,
  `hello-export`, `webhook-notify`, `telegram-digest`, `github-issue-sync`).
- `EVENT_JSON` — сырое событие; `fah_connection.bus` нормализует его,
  пишет в store и раздаёт подписчикам.

Ожидаемый вывод на `main` (проверено реальным запуском):

```text
[daily_digest] local smoke
event-store: appended
console: delivered
telegram: missing-secrets
hello-export: missing-secrets
webhook-notify: missing-secrets
telegram-digest: disabled
github-issue-sync: missing-secrets
```

Первая строка — рендер события `console`-consumer'ом. `telegram` без
`TELEGRAM_BOT_TOKEN`/`TELEGRAM_CHAT_ID` даёт `missing-secrets`; остальные
подписчики без секретов (`hello-export`, `webhook-notify`,
`github-issue-sync` — на `daily_digest` подписаны все) тоже видны с
`missing-secrets` (их `required_secrets` не выставлены в окружении), а
выключенный `telegram-digest` — `disabled`; событие при этом уже в store.
Повтор с тем же `id`:

```text
event-store: duplicate
```

(После `event-store: duplicate` снова печатаются статусы модулей, которым
событие ещё не доставлено успешно; в stderr — строка `[bus] duplicate event
...: delivering to modules without success` и `ack-log: N records`.)

Проверка остальных состояний на `main`:

```bash
# health-check реестра: все enabled-модули healthy, telegram-digest: disabled
python3 -m fah_connection.modules --registry "$FAH_MODULES" --health

# лента глазами console-consumer
python3 -m fah_connection.console --store "$FAH_EVENT_STORE"
```

### Пример: `hello-export`

`hello-export` уже вендорен на `main` шины. Модуль объявляет
`FAH_HELLO_EXPORT_OUT` в `required_secrets`.

```bash
export FAH_HELLO_EXPORT_OUT=/tmp/fah/hello-export.jsonl

EVENT_JSON='{"type":"daily_digest","title":"local smoke","id":"local-1"}' \
  python3 -m fah_connection.bus
```

- `FAH_HELLO_EXPORT_OUT` — **не** переменная шины: это пример
  module-specific конфигурации эталонного `hello-export`, которую модуль
  объявляет в своём `required_secrets`. Для своего модуля используйте свои
  имена.

Ожидаемый вывод (строки остальных модулей не показываются):

```text
event-store: appended
hello-export: delivered
```

Без обязательной переменной модуль пропускается, но событие уже в store:

```bash
unset FAH_HELLO_EXPORT_OUT
EVENT_JSON='{"type":"daily_digest","title":"no secret","id":"local-2"}' \
  python3 -m fah_connection.bus
# hello-export: missing-secrets
```

Проверьте также: падающий модуль даёт `error`, следующий модуль получает
событие; битый JSONL в store не превращается в валидные события; пустой
`EVENT_JSON` ничего не делает; код возврата `bus` равен 1 при
`error`/`timeout`/`unhealthy`/`invalid`, иначе 0.

## 9. Чек-лист ИИ-агента

| # | Шаг | Готово, когда |
|---|---|---|
| 1 | Создать репо модуля с `module.yml` в корне | манифест проходит `python3 -m scripts.module_manifest module.yml` |
| 2 | Реализовать entrypoint | файл существует по относительному пути; функция `consume(event) -> bool` и `main()` для запуска |
| 3 | Реализовать healthcheck | быстрый, без секретов и побочных эффектов; возвращает явный результат |
| 4 | Объявить `required_secrets` | только имена `[A-Z][A-Z0-9_]*`, значений нет ни в одном файле |
| 5 | Сделать consume идемпотентным | ключ `id` → `run_id` → sha256; повтор не дублирует эффект |
| 6 | Проверить fail-closed | невалидное событие → исключение; ошибка эффекта → `False`, не `True` |
| 7 | Написать тесты | покрыты: валидное событие, дубликат, отсутствие секрета, исключение обработчика, невалидный payload |
| 8 | Прогнать smoke шины локально | `append` + `delivered`; дубликат → `duplicate`; без секрета → `missing-secrets`; падение → `error` и следующий модуль жив |
| 9 | Проверить ссылки/секреты в репо | нет токенов, паролей, приватных URL с параметрами; `grep` по именам секретов находит только имена |
| 10 | Открыть PR в `fah-connection` | запись реестра добавлена с `enabled: false`, манифест и код на месте, PR не содержит секретов |
| 11 | Включить после проверки | health-check зелёный, smoke-событие дало `delivered`, откат = `enabled: false` |

## 10. Анти-примеры

**Не писать секреты в репо.** Плохо: `required_secrets: [TELEGRAM_BOT_TOKEN]`
и рядом `TELEGRAM_BOT_TOKEN: "123:abc"` в `modules.json`, коде или тесте.
Токен останется в истории git, в логах и в артефактах навсегда. Правильно:
только имя в манифесте, значение — в secret store или локальном окружении.

**Не блокировать bus.** Плохо: бесконечный retry, `sleep`, синхронная сеть
без таймаута в `consume`. Каждый entrypoint и так идёт отдельным процессом с
таймаутом 30 с: зависший модуль получит `timeout`, но задержит остальных.
Правильно: один короткий запрос с таймаутом, ограниченное число попыток,
ошибка наружу.

**Не зависеть от чужих модулей.** Плохо: импорт `connectors.telegram.send`,
чтение файлов другого модуля, общие глобальные переменные. Другой модуль
могут выключить или переписать. Правильно: модули общаются только
событиями шины; ваш модуль самодостаточен.

**Не глотать ошибки.** Плохо: `try: ... except Exception: return True`.
Шина запишет `delivered`, хотя ничего не произошло. Правильно: `False` или
исключение; текст исключения без секретов.

**Не публиковать событие в себя вечно.** `consume` → `publish` того же
события с новым `id` → бесконечный цикл. Если модуль публикует, фиксируйте
новый тип и проверяйте, что не зациклились.

**Не хранить события в своём репо.** Append-only store организации живёт в
`fah-connection`; данные модуля (`data/`, jsonl) не коммитить.

**Не читать чужие env.** Всё, что модулю нужно, объявлено в
`required_secrets`. `GH_TOKEN`, `EVENT_JSON`, пути store и токены других
модулей модулю не передаются: entrypoint получает только базовые переменные
рантайма и собственные `required_secrets`.

**Не объявлять `publish: ["*"]`.** Wildcard разрешён только в `subscribe`;
публикуйте конкретное имя события.

**Не делать healthcheck работой.** Healthcheck, который ходит в сеть,
читает секреты или пишет файлы, превращает проверку в источник побочных
эффектов и таймаутов.

## 11. Проверенные пути

Контракт и валидатор (ядро, `fah-core`, ветка `main`):

- `scripts/module_manifest.py` — канонический контракт `module.yml` и
  `modules.json`;
- `scripts/module_manifest.schema.json` — зеркальная JSON-схема;
- `tests/test_module_manifest.py` — примеры валидных манифестов и реестров;
- `scripts/event_store.py` — producer-side append с `schema: fah-event/v1`;
- `scripts/daily.py` (`kick_integrations`) — текущий продюсер `harness-event`;
- `targets/core.yml` — манифест самого ядра.

Шина (`fah-connection`, ветка `main`):

- `README.md` — контракт события, store и реестра;
- `modules/_template/module.yml` — шаблон, `modules/hello-export/module.yml` —
  эталон манифеста leaf-модуля, `module.yml` — манифест модуля `console`
  (канон ядра — раздел 2);
- `modules.json` — канонический реестр вендоренных модулей;
- `fah_connection/event_store.py` — нормализация, redaction и идемпотентный append;
- `fah_connection/executor.py` — subprocess-исполнение с таймаутами;
- `fah_connection/bus.py` — store-first dispatch;
- `fah_connection/modules.py` — реестр, health-check, изоляция;
- `fah_connection/manifest.py` — строгий парсер `module.yml`;
- `fah_connection/console.py` — consumer для UI;
- `tests/test_event_store.py`, `tests/test_bus.py`, `tests/test_modules_isolation.py`, `tests/test_registry.py`;
- `.github/workflows/telegram.yml` — пример `repository_dispatch`-входа.

Хост (`fah-console`, ветка `main`):

- `src/eventBus.ts` — парсинг ленты и реестра;
- `src/config.ts` — `EVENT_BUS_REPO`, кандидаты URL, имена файлов;
- `src/components/EventBusPanels.tsx` — панели «События» и «Модули».

Документация FAH:

- `architecture/architecture.md` (этот репозиторий, `fah-docs`);
- `guides/agent-guide-core.md` (этот репозиторий) — карта репо и ролей.
