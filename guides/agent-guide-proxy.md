# Справочник агента: fah-proxy

Компактный рабочий справочник по Cloudflare Worker `fah-proxy`
(лист `PROXY_V1` в `free-autonomy-harness/fah-proxy`). Первичные
источники правды — merged код и тесты репозитория (на момент сверки live
main — `703bb75`, 2026-12-23); README содержит историю PR1–PR3c, этот
справочник фиксирует текущее состояние. Owner-only: прокси org-level
GitHub Actions variables/secrets для `fah-console`; секреты никогда не
видит в открытом виде (в браузере sealed box).

## Маршруты (`src/router.ts`)

| Метод | Путь | Auth | Что делает |
|---|---|---|---|
| GET | `/health` | нет | `200 {"status":"ok"}`; без конфига, CORS, rate-limit и GitHub |
| GET | `/v1/whoami` | owner | `{id, login, org_admin: true}` |
| GET | `/v1/actions/variables` | owner | allowlisted переменные без значений |
| GET | `/v1/actions/variables/{name}` | owner | одна переменная со значением, `Cache-Control: no-store` |
| GET | `/v1/actions/secrets` | owner | allowlisted имена секретов и метаданные, без значений |
| GET | `/v1/actions/secrets/public-key` | owner | `{key_id, key}` для sealed box |
| PUT | `/v1/actions/secrets/{name}` | owner | только ciphertext; требует `PROXY_READ_ONLY=false` |
| DELETE | `/v1/actions/secrets/{name}` | owner | требует `PROXY_READ_ONLY=false`; pre-GET для идемпотентности |

Роутинг точный (метод+путь, шаблоны — целые сегменты, никакого
префикс-матчинга и trailing-slash); всё остальное — `404 not_found`.
`/health` полностью изолирован: любой другой метод на нём — 404. Пока
конфиг неполный/невалидный, все маршруты кроме `/health` отвечают
`503 config_invalid` (fail-closed). Variables-write маршрутов в v1 нет;
`organization_actions_variables: write` никогда не запрашивается.

## Аутентификация и авторизация (`src/auth.ts`)

- Только `Authorization: Bearer <token>`. Запрос с query-параметрами
  `access_token`, `token`, `auth`, `authorization`, `code` или с любым
  `Cookie` — `400 invalid_request` (без чтения значения).
- Несколько слитых `Authorization` (Workers склеивает через `, `) —
  `400`; `Basic`/`token`/`Bot`, токены `ghs_`/`ghr_` (installation и
  refresh), управляющие символы — `401 unauthorized`.
- `GET /user` с пользовательским токеном: тип `User` (иначе `401
  unauthorized`), числовой `id` строго равен `OWNER_USER_ID` (numeric
  GitHub user id, не логин) — иначе `401 not_owner`.
- Scope-политика: если GitHub прислал `X-OAuth-Scopes`, допустим только
  `read:org`; любой другой scope → `403 insufficient_scopes`.
  Fine-grained токены могут не присылать заголовок — решает org-check.
- Org-membership: `GET /orgs/{org}/members/{login}` ровно `204`, затем
  `GET /orgs/{org}/memberships/{login}` 200 с `state=active` и
  `role=admin`; иначе `403 not_org_admin`. Редиректы не следуются
  (`redirect: "manual"`). Токены не кешируются и не хранятся.

## Конфиг (`src/config.ts`, `wrangler.toml`)

`wrangler.toml` несёт только несекретные плейсхолдеры (намеренно
невалидные: `OWNER_USER_ID="0"`, `GITHUB_APP_ID="0"`,
`ALLOWED_ORIGIN="https://console.example.invalid"`,
`ALLOWED_SECRET_NAMES="[]"`). Секреты — только Cloudflare secret
bindings.

| Переменная | Правило |
|---|---|
| `GITHUB_ORG` | GitHub login организации (`free-autonomy-harness`) |
| `OWNER_USER_ID` | numeric GitHub user id, `1..16` цифр, > 0 |
| `ALLOWED_ORIGIN` | точный https-origin без пути/слэша/`*` |
| `GITHUB_APP_ID` | положительный integer |
| `GITHUB_APP_PRIVATE_KEY` | PEM PKCS#8 (PKCS#1 принимается и оборачивается) |
| `DEPLOYMENT_SALT` | secret binding, ≥ 32 байт |
| `ALLOWED_SECRET_NAMES` | JSON-массив канонических UPPERCASE-имён, ≤ 256; пустой = запрет всех имён, wildcard запрещён |
| `SECRET_VISIBILITY` | `all` \| `private` \| `selected` |
| `SELECTED_REPOSITORY_IDS` | обязателен и непуст только при `selected`; иначе должен отсутствовать |
| `PROXY_READ_ONLY` | запись включает только точно строка `"false"` |
| `PUBLIC_KEY_CACHE_SECONDS` | `0..120`, по умолчанию 120 |
| `RATE_LIMIT_{AUTH,READ,WRITE,COMMON}_PER_MIN` | положительные целые; дефолты 30/60/10/100 |

## Sealed box и запись секретов

- Браузер шифрует значение `crypto_box_seal` (libsodium) публичным
  ключом Actions-репозитория; Worker **никогда не расшифровывает**.
- `PUT` принимает JSON `{encrypted_value, key_id}`: `Content-Type:
  application/json` (иначе 415), тело ≤ 16 КиБ, дублирующиеся ключи JSON
  и глубина > 2 отвергаются, `encrypted_value` — строгий standard base64
  (URL-safe отвергается, канонический round-trip), `key_id` —
  алфавитно-цифровой ≤ 64, `key_id` сверяется со свежим (`fresh`)
  публичным ключом GitHub (не из кеша): расхождение → `409 key_mismatch`
  с текущим `key_id`.
- Политика (`src/policy.ts`): до записи Worker читает текущую
  visibility/`selected_repository_ids` секрета и при отличии от
  конфигурации отвечает `409 policy_mismatch`; в upstream `PUT`
  отправляется именно сконфигурированная политика (`visibility`, для
  `selected` — `selected_repository_ids`), а не клиентская. Для
  `selected` при `total_count > 1000` репозиториев — `409 policy_mismatch`
  (политику нельзя проверить полностью); неполное/несогласованное чтение
  списка при `selected` — `502 upstream_error` (fail-closed).
- `GET public-key` кеширует ключ в памяти изолята ≤ `PUBLIC_KEY_CACHE_SECONDS`
  (жёсткий потолок 120 с); кеш тестируемый (`PublicKeyCache`).
- `DELETE`: pre-GET, 404-гонка → `502 upstream_error`, а не ложный 204;
  `resource_existed` попадает в audit.

## App-токены (`src/github-app.ts`, `src/permissions.ts`)

- RS256 App JWT без `aud`, `exp - iat <= 600` с (реально 600, `iat` со
  skew 60 с), переиспользование в памяти ≤ 8 минут.
- Installation id ищется серверно с проверкой аккаунта (organizations),
  кешируется на ≤ 1 час и сбрасывается на 401/404.
- На каждый запрос минтится downscoped installation token ровно по
  маршруту: `variables:read` → `{metadata: read, organization_actions_variables: read}`;
  `secrets:read` → `{metadata: read, organization_secrets: read}`;
  `secrets:write` → `{metadata: read, organization_secrets: write}`.
  Максимум App — `metadata: read`, `organization_actions_variables: read`,
  `organization_secrets: write`. Токен переиспользуется только внутри
  одного запроса, пока осталось > 60 с, и отзывается в `finally`;
  неудачный отзыв не меняет ответ и эмитит отдельное audit-событие
  `token_revoke_failed`.

## Upstream, имена, ошибки, CORS (`src/upstream.ts`, `src/names.ts`, `src/errors.ts`, `src/cors.ts`)

- Единственный upstream-origin — `https://api.github.com`; путь строится
  серверно. `redirect: "manual"` (3xx — ошибка), таймаут 10 с на весь
  обмен, лимит ответа 1 МиБ, проверяемый потоково (плюс бюджет пустых
  чанков), список читается страницами по 100 до 1000 элементов
  (`per_page=100`, >1000 → `502 upstream_error`, reason `list_truncated`);
  `Retry-After` capped 60 с.
- Имена (`src/names.ts`): decode один раз → отклонение остаточного `%` и
  символов вне `[A-Za-z0-9_]` → UPPERCASE → `^[A-Z][A-Z0-9_]{0,63}$` →
  точное членство в allowlist; сырое имя никогда не возвращается и не
  аудитируется (только каноническое).
- Ошибки: единая таблица `src/errors.ts` (§10.3 статус + §13.2 reason):
  `invalid_request` 400, `unauthorized` 401, `forbidden` 403,
  `not_found` 404, `read_only` 403, `name_not_allowed` 403,
  `policy_mismatch`/`key_mismatch` 409, `payload_too_large` 413,
  `unsupported_media_type` 415, `rate_limited` 429,
  `config_invalid` 503, `upstream_error` 502,
  `upstream_rate_limited` 503, `internal_error` 500. Upstream 3xx/401/403/5xx
  → 502, 429 или 403 secondary rate limit → 503 + `Retry-After`,
  422 → 400.
- CORS: только точный `ALLOWED_ORIGIN`, без credentials и `*`,
  `Vary: Origin` на каждом ответе; preflight OPTIONS — 204/403/404;
  допустимые request-заголовки только `authorization` и `content-type`;
  `/health` не получает `Access-Control-*` и OPTIONS на него — 404.
- Заголовки ответов: `Cache-Control: no-store`,
  `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer`,
  `X-Request-Id`, `Content-Security-Policy: default-src 'none'`.

## Rate-limit Durable Object (`src/rate-limit.ts`)

- Durable Object `RateLimiter` (binding `RATE_LIMITER`, миграция `v1`,
  `new_sqlite_classes`), фиксированное окно 60 с.
- Ключ объекта — `HMAC-SHA-256(DEPLOYMENT_SALT, CF-Connecting-IP)`;
  `X-Forwarded-For` не читается; без `CF-Connecting-IP` — бакет
  `unknown`; сырой IP до DO не доходит. Ротация `DEPLOYMENT_SALT`
  сбрасывает окна.
- Двухфазный протокол: pre-auth инкрементит `common` и проверяет `auth`
  (не тратя его); после исхода — ровно один класс: неуспех auth/OPTIONS
  → `auth`, GET → `read`, PUT/DELETE → `write`. `/health` DO не трогает.

## Audit (`src/audit.ts`)

Одно структурированное событие на запрос через `console.log` (Workers
Logs — единственный сток), ровно 20 разрешённых полей: `ts`,
`request_id`, `route`, `method`, `org`, `actor_id`, `actor_login`,
`resource_type`, `resource_name`, `action`, `outcome`, `http_status`,
`upstream_status`, `reason`, `key_id`, `policy_hash`, `resource_existed`,
`result_count`, `duration_ms`, `cf_ray`. `route` — всегда шаблон;
`policy_hash` — первые 16 hex SHA-256 от
`visibility\nsorted(ids)` с числовой сортировкой; ids учитываются только
при `visibility == "selected"` (для `all`/`private` список пуст), и
заполняется он только для `PUT` (факт конфигурации, не клиента). В лог никогда не
попадают токен, JWT, ключ, тело, значение переменной, ciphertext,
upstream-сообщение, IP или сырое имя.

## Локальная разработка, тесты, деплой

Требуется Node >= 20.

```bash
npm ci
npm test           # vitest run
npm run typecheck  # tsc --noEmit
npm run dev        # wrangler dev (или npx wrangler dev), http://127.0.0.1:8787
npm run deploy     # wrangler deploy (owner-only)
```

Живая сверка на `origin/main` (`703bb75`, чистый worktree, 2026-12-28):
`npm ci && npm test` → **16 test files, 520 tests passed**;
`npm run typecheck` — без ошибок. Секретов для тестов и локального
запуска не нужно: с плейсхолдерами `/health` даёт 200, остальные
маршруты — `503 config_invalid`. Для локального auth `.dev.vars`
(gitignored): `GITHUB_APP_PRIVATE_KEY`, `DEPLOYMENT_SALT`, а также
`--var OWNER_USER_ID:<id> --var ALLOWED_ORIGIN:<console-origin> --var
GITHUB_APP_ID:<id>`.

CI (`.github/workflows/ci.yml`): `push` в `main` и `pull_request`,
`permissions: contents: read`, Node 22, шаги `npm ci`,
`npm run typecheck`, `npm test`, timeout 10 мин. Deploy-workflow в
репозитории нет — деплой только owner вручную.

Owner-only шаги деплоя (README, «Owner-only steps»):

1. Отдельный минимальный GitHub App (не главный admin App) с org
   permissions: Variables read, Secrets read/write, metadata read;
   установить его на организацию.
2. Приватный ключ в secret binding:
   `npx wrangler secret put GITHUB_APP_PRIVATE_KEY`.
3. `npx wrangler secret put DEPLOYMENT_SALT` (≥ 32 случайных байт).
4. Заполнить `[vars]` в `wrangler.toml` реальными значениями
   (`OWNER_USER_ID` — числовой id, `ALLOWED_ORIGIN` — точный origin
   консоли, allowlist — явный JSON-массив).
5. `npx wrangler deploy` — первый деплой создаёт namespace
   `RateLimiter` миграцией `v1`.

## Не путать / устаревшее

- README описывает PR1…PR3c как исторические этапы; на main все они
  слиты, актуальная таблица маршрутов — `src/router.ts`.
- Variables в v1 только на чтение; `PUT/DELETE` есть только у секретов.
- `/v1/whoami` не ходит в GitHub за App-токеном и отвечает после
  user/org auth.
- Секреты (`GITHUB_APP_PRIVATE_KEY`, `DEPLOYMENT_SALT`) никогда не
  коммитятся; `wrangler.toml` содержит только плейсхолдеры.
