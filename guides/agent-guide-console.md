# Справочник агента: fah-console

Компактный рабочий справочник по веб-консоли `fah-console`.
Первичные источники правды — merged код и тесты репозитория
`free-autonomy-harness/fah-console` (на момент сверки live main —
`1def8d3`, 2027-01-01); README и этот справочник лишь навигация.
Задачи и надзор — в `fah-core` (target: `console`).

## Где что лежит

| Путь | Назначение |
|---|---|
| `src/main.tsx`, `src/App.tsx` | точка входа и корневой роутер вида (`console`/`login`/`callback`/`device`) |
| `src/config.ts` | константы: `CORE_REPO`, `KEY_VAULT_REPO`, `KEY_AUDIT_ISSUE_NUMBER=15`, `KEY_OPERATOR_LOGINS`, `RUNBOOK_REPO`, `EVENT_BUS_*`, `TEST_USER_*`, `SHARED_REPOS`, `API_KEY_TEMPLATES`, `MODEL_TEMPLATES`, `BASE_PATH='/fah-console/'`, `LIVE_URL` |
| `src/access.ts` | capability-модель: `CONSOLE_CAPABILITIES` (`readPrivateData`, `createRepository`, `manageKeys`, `writeRuns`, `editChronicle`), `GUEST_ACCESS`, `accessFor`, `hasCapability`, `requireCapability`; нативные методы захвачены при загрузке, capability-наборы иммутабельны, невалидный `userId` сессии → гость fail-closed |
| `src/permissions.ts` | производные права из серверно подтверждённой сессии (`permissionsFor`, `ownsEntry`, `scopeList`, `hasScope`, `missingScopes`) |
| `src/config.test.ts` | пин констант конфига |
| `src/auth/fetchTimeout.ts` | `DEFAULT_FETCH_TIMEOUT_MS = 20_000`, `fetchSignal` (AbortController + таймаут поверх пользовательского signal), `isTimeoutAbort` |
| `src/auth/webFlow.ts` | основной вход: GitHub Authorization Code Flow; `GITHUB_AUTHORIZE_URL`, одноразовый `state` 16 случайных байт (32 hex) в sessionStorage под фактическим ключом `fah-console:oauth:web-flow-state` (константа `OAUTH_STATE_KEY='oauth:web-flow-state'` через `legacyMigratingPrefixedStore`; legacy-ключ `harness-console:oauth:web-flow-state` мигрирует), обмен `code` на серверном `exchangeUrl` |
| `src/auth/oauth.ts` | `OAUTH_SCOPE='read:user public_repo'`, `OPERATOR_OAUTH_SCOPE` (+ `repo`), Device Flow — только запасной вход; `isDeviceVerificationUrl` — строго `https://github.com/login/device` без userinfo/порта/hash (для complete — ровно параметр `user_code` с непустым значением) |
| `src/auth/loginFlow.ts` | `chooseLoginFlow`: web, если заданы `clientId` и `exchangeUrl`, иначе `device`; `OPERATOR_REAUTH_SCOPE` |
| `src/auth/appConfig.ts`, `src/auth/defaultOAuthConfig.ts` | сохранённые в localStorage настройки OAuth (`client_id` + `exchangeUrl`) и запекаемые на сборке `BAKED_OAUTH_*` (в репозитории пустые) |
| `src/auth/session.ts`, `src/auth/storage.ts`, `src/auth/useSession.ts`, `src/auth/types.ts` | сессия в localStorage с префиксом `fah-console:` (`STORE_PREFIX`), legacy `harness-console:` (`LEGACY_STORE_PREFIX`) с одноразовой миграцией; `Session.userId` — неизменяемый ключ данных |
| `src/keyVault.ts`, `src/keySealing.ts` | операторский блок ключей: `HARNESS_KEY_SLOTS`, слоты 1–12, шифрование `libsodium-wrappers` `crypto_box_seal` перед `PUT secrets` |
| `src/dashboard.ts`, `src/dashboardView.ts`, `src/githubDashboard.ts` | live-дашборд проектов из `fah-core/targets/*.yml` и issues; `CHRONICLE_URL`, `HARNESS_BOT_LOGIN`, `HARNESS_STATE_MARKER`, `parseTargetManifest`, кеш комментариев, isolated error-состояния |
| `src/issueTasks.ts` | создание issue в target-репозитории токеном сессии (capability `createRepository`) |
| `src/repositoryTasks.ts`, `src/createRepoStatus.ts` | заявка «создай репо» через issue в `CORE_REPO` и опрос статуса цепочки (`pending`/`active`/`done`/`failed`/`needs-approval`/`unknown`) |
| `src/runs.ts` | раздел «Прогоны»: история/ручной запуск/отмена/retry и audit-комментарий `<!-- console-audit v1 -->` в issue #15 |
| `src/testUser.ts` | вердикты test-user (`<!-- test-user:verdict -->`, `<!-- harness-test-user v1 -->`) и прогоны `work / test-user` |
| `src/benches.ts` | раздел «Бенчи»: статус шагов `Bench report` из последних прогонов `work / agent` (`fah-work`) |
| `src/eventBus.ts` | чтение публичной шины: `events.jsonl` (`fah-event/v1`, legacy без схемы), `modules.json` |
| `src/runbook.ts`, `src/runbookMarks.ts` | чек-лист «Что остаётся руками» из `fah-docs/runbooks/operator-runbook.md` и локальные отметки |
| `src/consoleNav.ts` | разделы `home`/`issues`/`test-user`/`benches`/`runs`/`keys`/`config`/`operator`; `keys` и `operator` требуют `manageKeys`, остальные публичны на чтение |
| `src/repoSlug.ts` | строгий `REPO_SLUG_PATTERN` (`owner/name`) для путей GitHub API |
| `src/chronicle/chronicle.ts`, `src/chronicle/useChronicle.ts` | личная локальная хроника в localStorage по `userId` (не публичный сайт `fah-chronicle`) |
| `src/components/*` | UI: `ConsolePage`, `SectionMenu`, `DashboardProjects`, `CreateIssueForm`, `CreateRepositoryForm`, `CreateRepoStatus`, `KeyVaultPanel`, `RunsSection`, `TestUserResults`, `BenchesResults`, `RunbookChecklist`, `ConfigSection`, `EventBusPanels`, `LoginPage`, `OAuthCallbackPage`, `DeviceCodePage` |
| `src/*.test.ts`, `src/**/*.test.tsx`, `src/*.fuzz.test.ts`, `src/workflowPins.test.ts` | юнит/компонентные/fuzz-тесты Vitest; `workflowPins.test.ts` — supply-chain guard: все `uses:` в workflows запинены на 40-hex SHA |
| `scripts/wake_train.py`, `tests/test_wake_train.py` | пробуждение `manage / merge-train` (`producer-complete` `repository_dispatch`) после `ci` PR и его stdlib-тесты |
| `tests/test_oauth_exchange_server.py` | stdlib-unittest референсного OAuth-exchange сервера (allowlist `redirect_uri`, 7 тестов) |
| `app.browser.e2e.ts`, `app.runs.browser.e2e.ts`, `playwright.config.ts` | Playwright-smoke против `vite preview` на `http://localhost:4173/fah-console/` |
| `oauth_exchange_server.py` | референсный stdlib-сервер обмена OAuth `code` (`POST /token`, `GET /healthz`, CORS-allowlist `EXCHANGE_ALLOWED_ORIGINS`; allowlist `redirect_uri` `OAUTH_ALLOWED_REDIRECT_URIS`, по умолчанию `<origin>/fah-console/`, чужой — `403 redirect_uri_forbidden`, пустой allowlist fail-closed) |
| `vite.config.ts` | `base: BASE_PATH`, alias `libsodium-wrappers` на CJS-сборку |
| `fah.config.yml` | identity-карта owner + repos (справочно, код использует TS-константы `src/config.ts`) |
| `.github/workflows/ci.yml`, `deploy.yml` | CI и деплой на GitHub Pages |

## Ключевые контракты и константы

- `CORE_REPO = free-autonomy-harness/fah-core` — единственное определение repo
  harness в коде (issues/targets, audit, event-bus, runbook).
- `KEY_VAULT_REPO = CORE_REPO` — репозиторий Actions secrets/variables для
  ключей провайдера (`HARNESS_KEY_SLOTS`, слоты `NVIDIA_API_KEY_1..N`);
  `KEY_AUDIT_ISSUE_NUMBER = 15` — issue-дневник для audit-комментариев.
  Оператор — пользователь с admin-доступом к `KEY_VAULT_REPO`
  (`GET /repos/...`), опционально сужается `KEY_OPERATOR_LOGINS` (сейчас
  пуст); окончательный enforcement — на стороне GitHub.
- `RUNBOOK_REPO = free-autonomy-harness/fah-docs` (не key vault);
  `RUNBOOK_PATH_CANDIDATES`: `runbooks/operator-runbook.md`, затем
  `core/docs/operator-runbook.md`.
- Шина: `EVENT_BUS_REPO = KEY_VAULT_REPO`, кандидаты
  `EVENT_BUS_BASE_URL_CANDIDATES` — raw `main` `fah-core`, затем Pages;
  файлы `events.jsonl` и `modules.json`; `EVENT_FEED_LIMIT=20`,
  `EVENT_BUS_REFRESH_INTERVAL_MS=60_000`; схема записи `fah-event/v1`.
- Ключи: `MIN_KEY_SLOTS=1`, `MAX_KEY_SLOTS=12`, лимиты ввода
  `MAX_SECRET_VALUE_LENGTH=256`, `MAX_SECRET_NAME_LENGTH=100`;
  `ACTIONS_ADMIN_SCOPE='repo'` (без него GitHub отвечает 403 на
  secrets/variables API); имя секрета собирается в рантайме, чтобы
  статический guard `no-client-secrets` не видел полный литерал.
- Issue/репозитории: `MAX_ISSUE_TITLE_LENGTH=256`,
  `MAX_ISSUE_BODY_LENGTH=65_536`, `MAX_ISSUE_LABELS=20`;
  `REPOSITORY_NAME_PATTERN = /^[a-z0-9][a-z0-9-]{1,30}$/`,
  `REPOSITORY_TEMPLATES=['vite']`, описание до 280 символов.
- Прогоны: `WORKFLOW_NAMES` = `core / dispatch`, `core / publish`,
  `work / agent`, `work / test-user`; вручную запускаются только
  `dispatch`, `publish`, `testUser`; история — 15 последних; retry —
  комментарий `/harness retry`; audit — комментарий с маркером
  `<!-- console-audit v1 -->` в `CORE_REPO#15`.
- Test-user: `TEST_USER_VERDICT_LIMIT=10`, `TEST_USER_RUNS_LIMIT=5`,
  сводки из дневника #15, обогащение из учредительного issue проекта.
- Гость: `GUEST_ACCESS` — пустой набор capability; публичные GET идут
  без `Authorization`; мутации отсутствуют в DOM и отсекаются
  `requireCapability`.

## Таймауты, отмена и whitelist URL

- Один сетевой таймаут на все запросы — `DEFAULT_FETCH_TIMEOUT_MS = 20_000`
  (`src/auth/fetchTimeout.ts`): его импортируют и используют OAuth
  (`auth/oauth.ts`, `auth/webFlow.ts`), шина (`eventBus.ts`), дашборд
  (`githubDashboard.ts`), ключи (`keyVault.ts`), issue/репо-задачи
  (`issueTasks.ts`, `repositoryTasks.ts`), статус создания репо
  (`createRepoStatus.ts`), прогоны (`runs.ts`), test-user (`testUser.ts`) и
  runbook (`runbook.ts`).
  `fetchSignal` комбинирует таймаут с пользовательским `AbortSignal`;
  таймаут даёт `DOMException` с именем `TimeoutError`, распознаётся
  `isTimeoutAbort`.
- Каждый асинхронный компонент держит `AbortController` и отменяет
  запрос на unmount/перезапуске (`ConsolePage`, `CreateIssueForm`,
  `CreateRepoStatus`, `DeviceCodePage`, `EventBusPanels`, `KeyVaultPanel`,
  `OAuthCallbackPage`, `RunbookChecklist`, `RunsSection`, `TestUserResults`).
- Опрос статуса создания репо: база 15 с (`POLL_BASE_INTERVAL_MS`),
  экспоненциальный backoff с потолком 120 с (`POLL_MAX_INTERVAL_MS`),
  для `needs-approval` задержка удваивается.
- Пагинация GitHub: `PAGE_SIZE=100`, `MAX_PAGES=10`; комментарии
  дашборда — не более 4 параллельных запросов (`COMMENTS_CONCURRENCY=4`)
  с кешем по `updated_at`.
- Whitelist ссылок: `optionalHttpsUrl`/`safeHttpsUrl` — только `https:`
  без userinfo; `parseTargetManifest` — `deployment.url`/`chronicle_url`
  только https; `html_url` из GitHub — только `https://github.com` без
  userinfo и нестандартного порта; `isDeviceVerificationUrl` — строго
  `https://github.com/login/device` без userinfo/порта/hash (для
  `verification_uri` query пуст, для complete — ровно `?user_code=<непустое>`);
  `REPO_SLUG_PATTERN` — только `owner/name` без dot-сегментов.

## Команды и проверки

```bash
npm ci                  # строго по package-lock.json
npm run typecheck       # tsc --noEmit
npm test                # vitest run (однократный прогон, без e2e)
npm run test:coverage   # vitest run --coverage (@vitest/coverage-v8)
npm run build           # vite build -> dist/
npm run preview         # vite preview с base /fah-console/
npm run test:e2e        # Playwright smoke (нужен браузер/PLAYWRIGHT_CHROMIUM_EXECUTABLE)
```

Живая сверка на `origin/main` (`1223ca7`, 2026-12-29): `npx vitest run`
(с symlinked `node_modules`) → **38 test files, 852 tests passed**;
`python3 -m unittest discover -s tests` → **7 tests OK**.
`npm run test:e2e` в этой проверке не запускался (нужен Chromium).
Число тестов меняется с PR — сверяйте `npm test` на live main, а не
копируйте из гайда.

## Workflow

- `.github/workflows/ci.yml` — `CI`: `pull_request` и
  `workflow_dispatch`; `permissions: contents: read`; concurrency с
  cancel-in-progress; Node 22; job `test` (шаги `npm ci --no-audit --no-fund`,
  `npm test`, `npm run typecheck`, `npm run build`, `Wake script tests` для
  `tests/test_wake_train.py`, timeout 20 мин) и fail-soft job `wake-train`
  (на `pull_request` того же репо, берёт `scripts/wake_train.py` и
  `fah.config.yml` из доверенного `main` и шлёт `producer-complete` в
  `fah-manage-settings`). `uses:` в `ci.yml` и
  `deploy.yml` запинены на полные 40-hex SHA (guard `src/workflowPins.test.ts`).
- `.github/workflows/deploy.yml` — `Deploy to GitHub Pages`
  (harness-managed `pages-deploy v1`, шаблон живёт в `fah-core`):
  `push: branches [main]` и `workflow_dispatch` (job'ы выполняются
  только для main); build: `typecheck`, `test:coverage`, `build`, проверка
  `dist/index.html` (не `/src/main.tsx`, содержит `/fah-console/`),
  `upload-pages-artifact` (`v3.0.1`, 40-hex SHA); deploy: `configure-pages`
  (`v5.0.0`, `enablement: true`) и `deploy-pages` (`v4.0.5`, 40-hex SHA). Переключение
  `build_type=workflow` для нового target — разовый шаг оператора (PAT),
  далее его держит `manage / settings`.

## Устаревшее / не путать

- README в разделе «Стартовый экран» упоминает
  `src/components/StartNavigation.tsx` — на live main такого файла нет;
  навигация по разделам идёт через `src/components/SectionMenu.tsx`
  (один раздел за раз, `src/consoleNav.ts`, hash-ссылки `#issues`,
  `#config`, …).
- Проверка `no-client-secrets` — это guard внешнего `fah-verify`
  (`checks.yml`), а не шаг `ci.yml` этого репозитория; локальный
  `ci.yml` содержит только test/typecheck/build.
- «Хроника» в консоли — это две разные вещи: личная локальная хроника в
  localStorage (`src/chronicle/`, по `userId`) и публичный статический
  сайт `fah-chronicle` (ссылка `CHRONICLE_URL` на дашборде; генерируется
  в `fah-core/scripts/chronicle.py`, см. `agent-guide-chronicle.md`).
- Device Flow (`src/auth/oauth.ts`, `DeviceCodePage`) — только запасной
  вход: браузерные запросы к `github.com/login/device/code` падают на
  CORS; основной путь — web flow через серверный обменный endpoint.
- Старое имя `harness-console` (префикс localStorage
  `harness-console:`, URL Pages) — только legacy-миграция; актуальное имя
  `fah-console`.
