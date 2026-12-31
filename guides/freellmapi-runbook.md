# Runbook: FreeLLMAPI-роутер как LLM-endpoint (opt-in)

Пошаговый гайд для владельца: upstream keys в дашборде роутера → endpoint
(по умолчанию роутер поднимается in-job в Docker; внешний публичный HTTPS —
опционально) → единый key/base URL в `fah-work` → opt-in pilot через
`HERMES_BASE_URL`. Дополняет пилотный раздел
[operator-runbook §10](../runbooks/operator-runbook.md) и справочник
[agent-guide-work](agent-guide-work.md); здесь больше деталей про окружение,
проверку и откат.

Статус на 2026-12-14: код поддержки в харнесе есть (`llm: freellmapi`),
живой pilot не проводился — роутер и секреты поднимает владелец.
Обновление 2026-12-31: 2026-12-22 in-job smoke прошёл end-to-end
(fah-work#100 merged 2026-12-23, `runbooks/freellmapi-runner-smoke.md` →
SMOKE-OK; fah-core#323 закрыт COMPLETED).

## 1. Что такое роутер

[FreeLLMAPI](https://github.com/tashfeenahmed/freellmapi) — локальный
OpenAI-compatible роутер (`/v1`) с дашбордом на `http://localhost:3001`.
Он агрегирует free-tier'ы внешних провайдеров за одним endpoint'ом: держит
upstream-ключи, трекает их лимиты (RPM/RPD/TPM/TPD), при 429/5xx переключается
на следующую модель/провайдера и отдаёт ответ через единый unified key
(`freellmapi-…`). Ключи провайдеров шифруются в SQLite (AES-256-GCM),
дашборд и каталог моделей обновляются подписанным фидом.

Границы, которые важно не путать:

- Это **не самостоятельный LLM-провайдер**: квоты дают upstream-провайдеры,
  а unified key открывает только доступ к роутеру и **не заменяет** их ключи.
- Харнес не знает про upstream-провайдеров: он получает только base URL,
  единый ключ и model id (или `auto`). Upstream-ключи, выбор free-модели,
  cooldown и failover — ответственность роутера.
- В манифесте цепочки `provider: freellmapi` (допустим и `openai`) — это
  ярлык харнеса. Hermes для произвольного OpenAI-compatible endpoint'а умеет
  только `--provider custom --base-url <url>`.

## 2. Имена переменных и секретов (только имена)

Значения секретов не попадают в код, документы и PR — здесь только имена.

**Репозиторий `fah-work` (GitHub Actions):**

| Где | Имя | Назначение |
|---|---|---|
| repo variable (опционально) | `HARNESS_FREELLMAPI_BASE_URL` | внешний base URL роутера с `/v1`; пусто или loopback (`localhost`/`127.0.0.1`/`::1`) → `work / agent` поднимает FreeLLMAPI in-job Docker |
| repo secret (опционально) | `FREELLMAPI_KEY` | unified key внешнего роутера (в in-job режиме ключ генерируется на прогон; fallback ключа — этот секрет) |
| repo variable (опционально) | `HARNESS_FREELLMAPI_CHAIN_FILE` | своя цепочка вместо `scripts/model_chain.freellmapi.json` |
| repo variable | `HERMES_DISABLED_ROUTES` | список отключённых маршрутов NVIDIA-цепочки (smoke gate), не выключатель роутера |

**Runtime-окружение прогона (ставит `agent.yml`, руками не настраивается):**

`HERMES_BASE_URL`, `FREELLMAPI_KEY`, `HERMES_CHAIN_FILE`, `LLM_MODE`,
`HERMES_DISABLED_ROUTES` (как `DISABLED_ROUTES`), внутри контейнера ещё
`OPENAI_BASE_URL` и `OPENAI_API_KEY` (значение — ключ маршрута).

**Upstream-ключи (org-level secrets; используются роутером и
`work / provider-smoke`, 14 провайдеров):**

`ANYAPI_API_KEY_1`, `KIWI_API_KEY_1`, `TOKENREPLY_API_KEY_1`,
`TAVILY_API_KEY_1`, `EXA_API_KEY_1`, `COHERE_API_KEY_1`, `GROQ_API_KEY_1`,
`MISTRAL_API_KEY_1`, `ZAI_API_KEY_1`, `FIRECRAWL_API_KEY_1`,
`OPENCODE_API_KEY_1`, `AGNES_API_KEY_1`, `ROUTEWAY_API_KEY_1`,
`BAZAARLINK_API_KEY_1`.

В in-job режиме шаг `Start FreeLLMAPI router` (`agent.yml`) дополнительно
читает `NVIDIA_API_KEY_1`; из search-only `tavily`/`exa`/`firecrawl` чат не
построить — без хотя бы одного chat-capable ключа (`*_API_KEY_1`) шаг
падает fail-closed до `docker run`.

**Окружение самого роутера (FreeLLMAPI):** `HOST_BIND`, `PORT`,
`DASHBOARD_ORIGINS` (comma-separated origins для дашборда, без пути).

## 3. Шаги владельца

### 3.1 Upstream keys в дашборде роутера

1. Установить роутер: `curl -fsSL https://freellmapi.co/install.sh | bash`
   (нужен Docker; по умолчанию слушает `127.0.0.1:3001`). Скрипт пишет
   compose с образом `ghcr.io/tashfeenahmed/freellmapi:latest` и при
   повторном запуске обновляет контейнер до `:latest`. Для
   воспроизводимости зафиксировать в `docker-compose.yml` протестированный
   пин `v0.16.72` (лучше — дайджест образа) вместо `:latest`.
2. Открыть дашборд `http://localhost:3001` → страница **Keys** → добавить
   upstream-ключи провайдеров (имена — в §2, значения берутся из org secrets).
   Регистрация в FreeLLMAPI не нужна; регистрации нужны у самих провайдеров.
3. При желании упорядочить **Fallback Chain** — порядок, в котором роутер
   пробует модели при лимитах.
4. Порог входа для pilot: **минимум один независимый не-NVIDIA ключ**
   (Groq / Mistral / Z.ai / Cohere / …), лучше 2–3. Если upstream только
   NVIDIA, failover'у некуда переключаться и выгоды почти нет.
5. Перед заведением ключей можно прогнать auth-smoke `work / provider-smoke`
   (см. §4): он проверяет только что провайдер принимает секрет, не чат.

### 3.2 Два режима endpoint: in-job (по умолчанию) или внешний HTTPS

**Режим A — in-job Docker (по умолчанию).** Если `HARNESS_FREELLMAPI_BASE_URL`
пуст или указывает на loopback (`localhost`/`127.0.0.1`/`::1`), `work / agent`
при `llm=freellmapi` сам поднимает роутер внутри job (шаг `Start FreeLLMAPI
router`): пин `ghcr.io/tashfeenahmed/freellmapi:v0.16.72@sha256:98bfe870...`,
upstream-ключи из secrets шага (`*_API_KEY_1` + `NVIDIA_API_KEY_1`), контейнер
и volume привязаны к `run id-attempt`, unified key генерируется на прогон.
Hermes ходит на `http://<docker-gateway>:3001/v1`. Внешний HTTPS и секрет
`FREELLMAPI_KEY` в этом режиме **не нужны**.

**Режим B — внешний HTTPS endpoint.** Если `HARNESS_FREELLMAPI_BASE_URL` задан
и это не-loopback URL, шаг `Start` пропускается, Hermes ходит на этот адрес,
а ключ берётся из секрета `FREELLMAPI_KEY`. Агенты бегут на GitHub-hosted
runners, поэтому `localhost` машины владельца им недоступен — для внешнего
режима нужен публичный HTTPS URL:

- **VPS / Fly.io / Render**: поднять контейнер роутера, слушать
  `HOST_BIND=0.0.0.0`, спереди reverse proxy с TLS (nginx/Caddy/Traefik) и
  `X-Forwarded-Proto`; либо
- **Cloudflare Tunnel** на своей машине: `cloudflared tunnel` →
  `https://<...>` → `localhost:3001` (подойдёт, если нет VPS; для пилота лучше
  стабильный hostname, а не случайный `trycloudflare.com` URL).

Замечания:

- Не публиковать порт в интернет без единого ключа: роутер single-user и
  защищён в основном unified key.
- При первом входе через публичный адрес дашборд попросит одноразовый setup
  code из логов контейнера (`docker compose logs freellmapi`).
- Проверка снаружи: `curl -fsS https://<router-host>/v1/models -H
  "Authorization: Bearer $FREELLMAPI_KEY"` возвращает список model id.
- Если дашборд открывается с другого origin, чем API (например, через
  публичный URL), upstream-переменная `DASHBOARD_ORIGINS` задаёт
  comma-separated список origins без пути (`https://<router-host>`);
  по умолчанию разрешены только localhost-порты Vite-дашборда.

### 3.3 Единый key/base URL в `fah-work`

Settings → Secrets and variables → Actions репозитория `fah-work`:

1. **Variable** `HARNESS_FREELLMAPI_BASE_URL` — опционально. Пусто/loopback =
   in-job режим (§3.2 A); внешний режим — `https://<router-host>/v1`
   (обязательно с `/v1`; хвостовой `/` нормализуется).
2. **Secret** `FREELLMAPI_KEY` — опционально; нужен для внешнего режима
   (unified key со страницы Keys). В in-job режиме ключ генерируется на прогон.
3. Опционально **variable** `HARNESS_FREELLMAPI_CHAIN_FILE`, если нужна своя
   цепочка вместо `scripts/model_chain.freellmapi.json`.

`NVIDIA_API_KEY` и `HARNESS_KEY_SLOTS` не трогать: слоты считаются по
NVIDIA-ключам (`providers.nvidia.queue`/лимиты в `fah.config.yml`), роутер
дополнительного слота не создаёт.

### 3.4 Opt-in pilot: `HERMES_BASE_URL` + provider

1. В теле issue — отдельная строка-маркер `llm: freellmapi` (регистр,
   пробелы и обратные кавычки допустимы). Точный regex dispatch
   (`re.IGNORECASE | re.MULTILINE`):

   ```
   ^\s*`?llm:\s*freellmapi`?\s*$
   ```

2. `core / dispatch` (`issue_llm`) передаёт `llm=freellmapi` во вход
   `work / agent`.
3. `agent.yml` при этом input'е выставляет на шаг агента:
   `HERMES_BASE_URL` = base URL шага роутера или `HARNESS_FREELLMAPI_BASE_URL`
   (при пустом/loopback URL роутер поднимается внутри job; внешний HTTPS не
   обязателен), `FREELLMAPI_KEY` = секрет, `HERMES_CHAIN_FILE`
   = variable или `scripts/model_chain.freellmapi.json`. Пустой
   `HERMES_BASE_URL` при `llm=freellmapi` — fail-closed ошибка. Без маркера все
   три пустые — поведение прежнее, побайтово.
4. Цепочка по умолчанию — одна запись `freellmapi-auto`: `provider:
   freellmapi`, `model: "auto"` (роутер сам выбирает модель), `key_env:
   FREELLMAPI_KEY`, `timeout_seconds: 3300`, preflight `max_tokens: 256`.
   Конкретные id можно взять из `GET /v1/models` и прописать вместо `auto`.
5. В `run_chain.py` провайдер `freellmapi`/`openai` валиден только вместе с
   `HERMES_BASE_URL`; nvidia-маршруты base URL игнорируют. Egress-allowlist
   разрешает ровно `host:port` из base URL (плюс DNS), preflight идёт на
   `POST <base>/chat/completions` с ключом `FREELLMAPI_KEY` (иначе
   `NVIDIA_API_KEY`).
6. Subagent-монитор стартует и в freellmapi-режиме: base URL из
   `HERMES_SUBAGENT_BASE_URL`/`HERMES_BASE_URL`, ключ `FREELLMAPI_KEY`.
7. A/B: `ab_batch.py --llm freellmapi`; workflow-input `llm` в
   `core / ab-batch` есть, также можно задать полем `llm` у пары в
   манифесте.

`HERMES_DISABLED_ROUTES` — переменная, которой раньше smoke-gate `check-models`
(`publish_smoke.py`) управлял списком маршрутов. Сейчас gate намеренно НЕ
отключает маршруты: при зелёном smoke пишет `none`, при ошибке переменную не
трогает. Роутер он не выключает
(имя `freellmapi-auto` там не появляется). Не использовать его как kill switch
для роутера: откат делается маркером и переменными (§6).

## 4. Как проверить (smoke)

По порядку, от дешёвого к дорогому:

1. **Доступность роутера и ключа** (для внешнего режима, снаружи, не с
   localhost): `curl -fsS https://<router-host>/v1/models -H "Authorization:
   Bearer $FREELLMAPI_KEY"` → список model id. В in-job режиме этот шаг не
   нужен — роутер поднимается и проверяется health-loop'ом шага `Start`.
2. **Auth upstream-ключей**: `work / provider-smoke` (Actions → Run workflow,
   `providers` — CSV-подмножество из 14 провайдеров allowlist). Проверяется
   только приём секрета провайдером, без chat и платных операций;
   отсутствующий секрет = failure. Успех не доказывает, что free-чат через
   роутер работает.
3. **Preflight маршрута роутера** — тот же скрипт, что использует
   `check-models` (из корня `fah-work`):
   ```bash
   HERMES_BASE_URL=https://<router-host>/v1 FREELLMAPI_KEY=<unified> \
   python3 scripts/smoke_model.py \
     --chain scripts/model_chain.freellmapi.json \
     --route freellmapi-auto --preflight --timeout 300
   ```
   Ожидается `"exit": 0` и `"error": null` в JSON-результате (непустой ответ
   модели проверяет сам preflight). Это ровно тот preflight, который
   `run_chain.py` делает перед основным вызовом.
4. **`work / check-models`** берёт список маршрутов через `route_names()` из
   всех `scripts/model_chain*.json` (включая `model_chain.freellmapi.json` с
   `freellmapi-auto`), но secrets в workflow — только `NVIDIA_API_KEY` и
   `MISTRAL_API_KEY_1`. Поэтому preflight `freellmapi-auto` там **fail-closed**
   без `FREELLMAPI_KEY`/`HERMES_BASE_URL` (шаг падает, а не тихо пропускает).
   Для роутера используйте п. 3 (там ключ/base URL задаются явно) или
   пилотную issue.
5. **Глубокий smoke через Hermes-образ** (опционально, нужен Docker):
   та же команда без `--preflight`, с `--deep` — реальное чтение файла,
   маленькая правка и независимая проверка маркера на хосте.
6. **Пилотная issue**: создать issue с маркером и смотреть `work / agent`:
   в логе `llm: freellmapi`, `try freellmapi-auto (freellmapi/auto)`,
   preflight с подписью `OpenAI-compatible API`, аргументы Hermes
   `--provider custom --base-url ...`. Заголовок `X-Routed-Via` в ответе
   роутера показывает, какой upstream provider/model реально ответил.
7. **Диагностика сети**: если контейнер не достучался до роутера, в логе
   будет таймаут/connection error, в kernel log — `[EGRESS-DROP]`.
   Проверить, что host из base URL резолвится и порт разрешён allowlist'ом.

## 5. Ограничения

- **Два режима endpoint.** По умолчанию (`HARNESS_FREELLMAPI_BASE_URL` пуст
  или loopback) `work / agent` поднимает FreeLLMAPI в Docker внутри job и
  ходит на `http://<docker-gateway>:3001/v1` — публичный HTTPS не обязателен.
  Внешний HTTPS нужен только если задан не-loopback `HARNESS_FREELLMAPI_BASE_URL`
  (тогда `localhost:3001` машины владельца с hosted runner недостижим).
- **Egress-allowlist точечный**: разрешён ровно `host:port` из
  `HERMES_BASE_URL` (loopback-хосты allow-правила не добавляют); редиректы и
  CDN на другие хосты будут отброшены.
- **Дополнительного parallel slot нет**: слоты (`dispatch_slot_capacity`) считаются по живым
  NVIDIA-ключам и `providers.<p>.limit` в `fah.config.yml` (`HARNESS_KEY_SLOTS` — только
  деградационный коридор); роутер — один маршрут.
- **Subagent-монитор** в freellmapi-режиме работает через роутер
  (`HERMES_SUBAGENT_BASE_URL`/`HERMES_BASE_URL`, ключ `FREELLMAPI_KEY`).
- **Failover только внутри роутера**: в цепочке харнеса один маршрут
  `freellmapi-auto`; переключение между upstream-провайдерами делает
  FreeLLMAPI, а не `run_chain.py`.
- **Таймауты и бюджет**: маршруты и их timeout'ы берутся из
  `model_chain.json`; снимок `fah-work` main 2026-12-28 — 1 активный маршрут
  `nemotron-super-vl-nvidia` (3300 с), отдельно `model_chain.freellmapi.json`
  (`freellmapi-auto`, 3300 с); бюджет цепочки 20400 с (workflow считает
  `(лимит job − 20 минут запаса) × 60`, в `run_chain.py` default 0), лимит job
  360 мин, idle-watchdog 1200 с. Медленный роутер съедает бюджет.
- **Unified key — bearer-токен**: кто его знает, тот ходит через роутер;
  логин в дашборд — отдельная учётка.
- **Upstream-ключи лежат на хосте роутера** (зашифрованы); потереть хост без
  бэкапа encryption key = потерять ключи.
- **Free-tier ограничения upstream**: нет SLA и frontier-моделей, качество и
  latency плавают, дневные квоты заканчиваются; роутер их не создаёт.
- **`check-models` видит `freellmapi-auto` в списке маршрутов, но preflight
  роутера там fail-closed** (нет `FREELLMAPI_KEY`/`HERMES_BASE_URL` в secrets
  workflow, см. §4), а `provider-smoke` не доказывает free-чат.
- **`HERMES_DISABLED_ROUTES` — не выключатель роутера** (см. §3.4).

## 6. Откат

- **Одна issue**: убрать строку-маркер из тела и запустить `/harness retry`
  (или дождаться следующего dispatch) — задача пойдёт прежним NVIDIA-путём.
- **A/B-пара**: убрать поле `llm` из манифеста пары или запустить без
  `--llm` (`--llm ""`).
- **Глобально**: очистить `HARNESS_FREELLMAPI_BASE_URL` (и опциональный
  `HARNESS_FREELLMAPI_CHAIN_FILE`); без маркера `llm: freellmapi` прогон
  вообще не включает новый путь — поведение побайтово прежнее. Учтите:
  пустой/loopback base URL включает in-job роутер, а не отключает его;
  поэтому надёжный откат — убрать маркер/поле `llm` (§6). Файл цепочки можно
  оставить, он не используется без маркера.
- **На роутере**: отозвать unified key, удалить upstream-ключи из дашборда,
  остановить контейнер (`docker compose down`). Данные (зашифрованные
  ключи и учётка дашборда) лежат в named volume `freellmapi-data`; `down`
  его сохраняет, поэтому при деcommission — `docker compose down -v`,
  предварительно сделав бэкап, если что-то нужно.
- **Не** использовать `HERMES_DISABLED_ROUTES` как способ выключить роутер.

## Ссылки

- [operator-runbook §10 — пилот freellmapi](../runbooks/operator-runbook.md)
- [agent-guide-work](agent-guide-work.md)
- [architecture](../architecture/architecture.md)
- FreeLLMAPI upstream: <https://github.com/tashfeenahmed/freellmapi>
