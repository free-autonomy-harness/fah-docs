# fah-docs

Target-репозиторий harness; задачи и надзор — в `fah-core` (target:fah-docs).

> Имена инфраструктуры — `fah-*` (CV156): `harness-console` → `fah-console`
> (старое `harness-console` редиректит на новое); для
> `fah-core`/`fah-work` rename в `fah-*` был выполнен 2026-12-14, но на окно
> восстановления trusted merger имена core/work были временно возвращены в
> `harness-core`/`harness-work`; после завершения окна выполнен обратный
> rename в `fah-core`/`fah-work`. Сейчас канонические имена — `fah-*`,
> старые имена редиректят на новые. Pages консоли живёт по новому
> URL `…/fah-console/` (старый `…/harness-console/` даёт 404 — Pages сам не
> редиректит). Старые имена в исторических записях (например, в
> `guides/CAPABILITIES.md`) не переписываются.

Публичная документация Free Autonomy Harness: руководства агентов по репозиториям,
архитектура, ежедневные операции и операторский runbook. Исходные репозитории
(`fah-core`, `fah-work`, `fah-verify`, `fah-manage-settings`, `fah-shell`,
`fah-connection`, `fah-console`, `fah-proxy`, `fah-chronicle`, `dev-oauth`) —
см. их README.

## Репозитории харнеса

| Репозиторий | Роль |
|---|---|
| `fah-core` | ядро и диспетчер: issues/очередь, dispatch, guard/verify, publish/merge/revert, дневной цикл |
| `fah-work` | воркер: модель-цепочка, запуск в Docker, патч артефактом, notify, test-user |
| `fah-verify` | внешний проверяющий `external / verify` и независимый ревьюер `verify / meta-review` |
| `fah-manage-settings` | настройка GitHub-организации (защита веток, Pages, repo-new, права App) и доверенные merge-workflow |
| `fah-shell` | Harness² lab, A/B-инструменты и analysis-отчёты, память уроков (`extract_lesson`/`publish_lessons`) |
| `fah-connection` | шина модулей: event-store `fah-event/v1`, реестр `modules.json`/`module.yml`, коннекторы и модули |
| `fah-console` | веб-консоль на GitHub Pages (Vite/React/TS): дашборд, прогоны, ключи, гость-режим |
| `fah-proxy` | Cloudflare Worker `PROXY_V1`: owner-only прокси org-level GitHub Actions variables/secrets для консоли |
| `fah-chronicle` | публичная хроника: дневные отчёты `YYYY-MM/YYYY-MM-DD.md` и статический сайт; пишется доверенным sync, не руками |
| `dev-oauth` | Cloudflare Worker OAuth-сервера (code-exchange `/exchange`, алиас `/token`, `/health`); бывш. `oauth-worker-tool`, deploy/секреты — owner-only |
| `fah-docs` | эта документация: `guides/`, `runbooks/`, канон `guides/CAPABILITIES.md` |
| `fain` | пользовательский (target) проект; не переименовывается и руками не правится |

## Разделы

| Путь | Что внутри |
|---|---|
| [`architecture/`](architecture/) | `architecture.md` — архитектура харнеса |
| [`operations/`](operations/) | `operations.md` — ежедневные операции, инциденты, переменные состояния |
| [`runbooks/`](runbooks/) | `operator-runbook.md` — руководство оператора (ручные шаги, «краны», секреты) |
| [`guides/`](guides/) | гайды агентов по репозиториям и тематические руководства — полный список ниже |
| [`scripts/`](scripts/) | `check_docs.py` — док-гигиена (ссылки, нумерация CVxx, обязательные гайды) |
| [`tests/`](tests/) | `test_check_docs.py` — юнит-тесты `check_docs.py` |
| [`fah.config.yml`](fah.config.yml) | identity-карта и shared-секции конфига (A-39: `owner`, `repos`, `api_keys`, `model_templates`) |

## Гайды

Справочники агента по репозиториям:

- [`agent-guide-core.md`](guides/agent-guide-core.md) — `fah-core`: диспетчер,
  проверки и publish.
- [`agent-guide-work.md`](guides/agent-guide-work.md) — `fah-work`: воркер,
  модель-цепочка, запуск в Docker, патч артефактом.
- [`agent-guide-verify.md`](guides/agent-guide-verify.md) — внешний проверяющий
  `fah-verify`: режимы проверки `site|app|python|bot`, запуск
  `verify-patch|verify-ref|verify-live`, маршрутизация Q2-ключа meta-review
  через `fah.config.yml` + `scripts/nvidia_key.py` и гейты
  `meta-review`/exact-SHA.
- [`agent-guide-manage-settings.md`](guides/agent-guide-manage-settings.md) —
  `fah-manage-settings`: декларативная настройка GitHub (защита веток, Pages,
  создание репозиториев), без записи кода.
- [`agent-guide-shell.md`](guides/agent-guide-shell.md) — `fah-shell`: Q2-селектор
  ключей `scripts/key_select.py` + `fah.config.yml`, Harness² lab
  (`harness2_lab.sh`, workflow `harness2-lab`), A/B-отчёты и benchmark
  (`ab_report`/`ab_compare`/`ab_benchmark`/`probe_budget`/`harness_bench`),
  память уроков (`extract_lesson`/`publish_lessons`, workflow
  `memory-facts`/`memory-publish`) и parity-пин в `test.yml`.
- [`agent-guide-connection.md`](guides/agent-guide-connection.md) —
  `fah-connection`: store-first шина модулей, event-store `fah-event/v1` и
  карантин, durable event-store в ветке `event-store` (`telegram.yml`),
  реестр `modules.json`/`module.yml` с внешними pinned-модулями
  `repo@sha`, изолированное исполнение и коннекторы/модули
  (`telegram`, `webhook-notify`, `github-issue-sync`, `hello-export`,
  `telegram-digest`, `console`).
- [`agent-guide-console.md`](guides/agent-guide-console.md) — `fah-console`:
  веб-консоль на GitHub Pages, capability-модель и гость, OAuth web flow,
  live-дашборд, key vault (`crypto_box_seal`), прогоны/audit, test-user, шина,
  таймауты 20 с и отмена запросов, команды `npm test`/`typecheck`/`build`.
- [`agent-guide-proxy.md`](guides/agent-guide-proxy.md) — `fah-proxy`:
  Cloudflare Worker `PROXY_V1`, owner-only маршруты variables/secrets,
  owner+org-admin auth, sealed box, `DEPLOYMENT_SALT`, Durable Object
  rate-limit, audit и ошибки, `npm test`, `wrangler dev/deploy`.
- [`agent-guide-chronicle.md`](guides/agent-guide-chronicle.md) —
  `fah-chronicle`: сгенерированные данные хроники (`YYYY-MM/*.md`,
  `index.html`) и источник в `fah-core/scripts/chronicle.py` (`day`/`site`/
  `sync`, `DAY_MARKER` v2, audit badge, premerge gate); руками не правится.

Тематические гайды:

- [`bootstrap.md`](guides/bootstrap.md) — пошаговая установка харнеса.
- [`security.md`](guides/security.md) — модель прав, App-токены, branch
  protection.
- [`spec-flow.md`](guides/spec-flow.md) — как работает SPEC: от вердикта `done`
  до надзора от спецификации.
- [`module-author-guide.md`](guides/module-author-guide.md) — как создать модуль
  для FAH в своём репозитории, не меняя ядро.
- [`freellmapi-runbook.md`](guides/freellmapi-runbook.md) — runbook
  FreeLLMAPI-роутера как opt-in LLM-endpoint.
- [`CAPABILITIES.md`](guides/CAPABILITIES.md) — append-only реестр возможностей
  харнеса (CVxx).

## Проверка

```bash
python -m unittest discover -s tests -v
python scripts/check_docs.py
```

`check_docs.py` проверяет относительные ссылки во всех Markdown-файлах
(включая `.github/**`, кроме служебных каталогов VCS/зависимостей/кэшей):
ссылка должна существовать внутри репозитория и не может выходить за его
корень. Чтение ограничено: файл больше 1 MiB (`MAX_MARKDOWN_BYTES`) и
Markdown-симлинк — ошибка (симлинк не разворачивается, файл читается
ограниченно; fah-docs#72). Скрипт также проверяет, что CVxx в `guides/CAPABILITIES.md` идут
непрерывно и упорядоченно от `CV01`; строки внутри fenced code игнорируются.
Он fail-closed проверяет существование девяти обязательных гайдов —
семи `guides/agent-guide-<repo>.md` (`core`, `work`, `verify`,
`manage-settings`, `console`, `proxy`, `chronicle`), а также
`guides/security.md` и `guides/spec-flow.md` — отсутствие любого роняет
проверку, даже без ссылок на него.
Те же команды выполняет native `test` workflow на PR и в `main`; сетевые
вызовы и секреты не нужны.
