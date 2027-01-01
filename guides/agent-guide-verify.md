# Справочник агента: fah-verify

Компактный рабочий справочник по внешнему проверяющему `fah-verify`.
`fah-verify` живёт отдельным репозиторием и не требует workflow в целевых
проектах: он проверяет присланный патч или коммит в чистом checkout'е и ставит
commit status `external/verify` на head проверяемого PR. Первичные
источники правды — merged код и тесты этого репозитория; план (`docs/plan`)
лишь канон намерений.

## Где что лежит

| Путь | Назначение |
|---|---|
| `checks.yml` | проверки target'ов (свои, не копия target-манифестов ядра) |
| `fah.config.yml` | декларативный конфиг: провайдеры, очереди, лимиты ключей, потоки meta-review |
| `scripts/verify.py` | три фазы: `prepare` → `run-checks` → `post-status` |
| `scripts/profiles.py` | режимы `site|app|python|bot`, исторические алиасы, автодетект |
| `scripts/static_site.py`, `scripts/node_vite.py` | проверки статического сайта и Node/Vite-приложения |
| `scripts/node_vite_smoke.cjs` | доверенный браузерный smoke (Playwright) |
| `scripts/post_verify_status.py` | fallback failure status (никогда не ставит success) |
| `scripts/meta_review.py` | независимый LLM-ревьюер meta-edit / kernel / manual-channel |
| `scripts/review_streams.py` | потоки ревью, выбор потока, lease-схема (единый источник правды) |
| `scripts/stream_lease.py` | CLI захвата и освобождения lease потока |
| `scripts/nvidia_key.py` | выбор ИМЕНИ ключа по `fah.config.yml`: `--queue issue/service` (NVIDIA Q1/Q2) или `--chain review` (явный `REVIEW_API_KEY` → `review.key_chain`) |
| `scripts/harness2_review.py` | движок Harness² meta-review (параллельные кандидаты + assembler) |
| `review/*.md` | промпты ревьюера (meta-edit, kernel, target-register, manual-channel, `strategy_*.md`, `meta_review_assembler_prompt.md`) |
| `.github/workflows/verify.yml` | `verify-patch`, `verify-ref`, `verify-live` |
| `.github/workflows/meta-review.yml` | `verify / meta-review` |
| `.github/workflows/ci.yml` | нативный CI |
| `tests/` | юнит-тесты без сети |

## Режимы проверки: site | app | python | bot

| Режим | Для чего | Проверки |
|---|---|---|
| `site` | статический сайт | структура HTML, локальные ссылки, live-URL |
| `app` | Node/Vite-приложение | `npm ci`, typecheck, unit-тесты, build, браузерный smoke |
| `python` | Python-проект | `py_compile`, unittest, артефакты, секрет-гигиена |
| `bot` | серверный Python-бот | как `python`, плюс bot-маркеры и bot-секреты |

Выбор режима (приоритет сверху вниз):

1. `--mode` в CLI (`site`, `app`, `python`, `bot`);
2. секция `modes:` в `checks.yml`;
3. `--profile` в CLI (исторический профиль);
4. секция `profiles:` в `checks.yml`;
5. автодетект по checkout'у: `bot > python > app > site`.

Алиасы исторических имён профилей: `static-site` → `site`, `node-app` → `app`,
`node-vite` → `app`. Неизвестный режим или профиль — ошибка (fail-closed), а не
«всё зелёное». `checks.yml` целевого репозитория — источник истины о его
объявленных режимах: при подключении target объявляйте режим явно, чтобы не
полагаться на автодетект.

Immunity: `verify.py` импортирует только собственные модули `scripts/` —
никаких импортов из `fah-core`/`fah-work`; политики проверки лежат здесь.

## Режимы запуска: verify-patch | verify-ref | verify-live

- `verify-patch` (`repository_dispatch: verify-patch`): скачивает artifact
  `harness-output` агентского прогона, применяет `patch.diff` к `base_sha` из
  `meta.json` (не к head PR), гоняет проверки и ставит `external/verify` на
  head.
- `verify-ref` (`verify-ref`, `--skip-patch`): проверяет уже запушенный коммит
  без патча (используется для авто-revert PR, у которых нет artifact).
- `verify-live` (`verify-live` = `mode=ref` + `live_url`): после деплоя
  проверяет опубликованный URL. Для `site` — HTTP-проверка страницы, для
  `app` — браузерный smoke. `--live-url` требует `--skip-patch` и не
  поддерживается для `python`/`bot`.

Контракт безопасности workflow (код target'а не исполняется вместе с токеном):

- `prepare` (доверенный job, есть `TARGET_TOKEN`) клонирует target на base
  SHA и применяет патч; код target'а здесь только раскладывается по файлам;
- `checks` (job без секретов и без head SHA в argv/env) исполняет проверки;
  head SHA живёт в `metadata.json` (права 0600), а не в окружении проверок;
- `status` (доверенный job) публикует `external/verify`. Адресация статуса —
  только по доверенным координатам: для PR head берётся из живого API по
  номеру PR, а `verify-report.json` из недоверенного job даёт максимум вердикт
  и детали failure. Устаревшее событие (head события не совпал с API) —
  failure;
- агрегирующий job `verify` — обязательный check: зелёный только при реальном
  `external/verify=success`.

Verifier всегда выставляет `external/verify` (success/failure), даже при
падении clone/fetch/apply; fallback-скрипт никогда не ставит success. Пустой
прогон тестов («Ran 0 tests» и аналоги) считается failure, таймаут убивает
всю process group, общий бюджет проверок ограничен.

## Meta-review и exact-SHA гейт

`verify / meta-review` (`scripts/meta_review.py`) — независимый LLM-ревьюер
изменений базового харнеса. Режимы:

- **meta-edit**: PR в `fah-work` с label `harness:meta-edit`; ровно один файл
  из allow-list плюс урок из `memory/published.json`;
- **kernel**: PR в `fah-core` с ветки `harness/issue-*`; контекст задачи из
  issue; immune-пути `manage-settings/` и `verify/`: при `immune_review.enabled=false`
  отклоняются до LLM (hard ban), при `enabled=true` (default) обязательна
  Harness²-панель и строка `Immune verdict: approve|reject` в summary
  `meta-review` на exact head (fah-verify#96);
- **manual-channel**: только явный payload `mode=manual-channel` с
  `channel_id` и exact 40-символьным head SHA;
- **target-register** — отдельный промпт для реестра target'ов.

Гейт: check run `meta-review` на **exact head SHA** должен быть `success`.
Вердикт публикуется обычным комментарием PR, а не GitHub review
(`APPROVE`/`REQUEST_CHANGES`); новый коммит = новый head, старые вердикты не
переиспользуются.

Fail-closed: нет ключа → failure; непарсимый ответ всех моделей цепочки →
failure; все модели недоступны → failure (никогда не approve). Усечённый diff
(`MAX_DIFF_CHARS`) запрещает approve: промпт требует reject «diff truncated»,
а код понижает approve модели; файл без patch в files API при усечении даёт
детерминированный reject до LLM.

Бюджеты: workflow ставит `REVIEW_BUDGET_SECONDS=1800`,
`REVIEW_LLM_TIMEOUT=600`, `REVIEW_PUBLISH_RESERVE_SECONDS=60` при job timeout
40 минут; дефолты самого скрипта при прямом запуске без workflow env —
1500/600/60. `REVIEW_MAX_ATTEMPTS=2`; цепочка deadline-aware и останавливается
fail-closed, если остаток бюджета меньше резерва публикации.

Триггеры: только `repository_dispatch` (`meta-review`) и `workflow_dispatch`
(ручной прогон). `pull_request` удалён намеренно: для этого события GitHub
исполняет workflow-файл и checkout из PR (merge ref), то есть код PR получал
reviewer App-токен и `REVIEW_API_KEY`; к тому же meta-edit PR живут в
`fah-work`, где snapshot `memory/published.json` из base `fah-verify` не
существует, и триггер был мёртв. События `opened`/`synchronize`/`reopened`
тоже не используются: вердикт запрашивается явным dispatch, а не каждым
обновлением PR.

### Reviewer App: токен и identity-check

Токен независимого reviewer App выпускается только парой `REVIEWER_APP_ID`
(repo-секрет) + организационный `APP_PRIVATE_KEY` (ключ именно reviewer App;
отдельный секрет не нужен). Fallback id на `APP_ID` запрещён: от подмены
защищает pin по id, а merger аутентифицирует вердикт по App id.

Preflight до выпуска токена (fail-closed) требует непустые `REVIEWER_APP_ID`,
`EXPECTED_REVIEWER_APP_ID` (repository variable) и `APP_PRIVATE_KEY`, а также
совпадение selected id с ожидаемым; значения в лог не печатаются. После
выпуска токена identity-check (`scripts/reviewer_app_identity.py`) минтит
RS256 JWT из `APP_PRIVATE_KEY` (openssl subprocess, без новых зависимостей),
делает `GET /app` этим JWT и сверяет `id` ответа с `EXPECTED_REVIEWER_APP_ID`:
mismatch или ошибка → fail; в лог попадает только match/mismatch, без id,
ключа, JWT и payload.

Права токена узкие: `Contents: read`, `Checks: write`, `Issues: read`,
`Pull requests: write` (запись в pull requests нужна для комментария с
вердиктом; запись в issues не нужна).

### Harness² meta-review (review.harness2)

Схема «N кандидатов параллельно + assembler» для meta-review (план
fah-verify#77), декларативная, с opt-out через `enabled: false`:

- `fah.config.yml` → `review.harness2` (fah-verify#79, merged 2026-12-27):
  `enabled: true` (включено владельцем в fah-verify#89, merged 2026-12-29;
  opt-out — `enabled: false` в файле или `REVIEW_HARNESS2_ENABLED=0`),
  `candidates: 2`, `min_candidates: 1`, `candidate_streams: [1, 2]`,
  `assembler_stream: 3` (отдельный поток, не входит в кандидаты),
  `strategies: [focused, adversarial]`, `memory_modes: [retrieved, baseline]`,
  `assembler_reserve_seconds: 300`, `merge_policy: synthesis`,
  `fallback_policy: consensus_or_reject`, `scope: [single_call]`.
- Валидация fail-closed в `scripts/review_streams.py` (`validate_harness2`,
  `harness2_config`): при наличии секции каждый ключ обязателен, типы/enum по
  канону; env-оверрайды `REVIEW_HARNESS2_*` (закрытый список 7 имён:
  `ENABLED`, `CANDIDATES`, `MIN_CANDIDATES`, `CANDIDATE_STREAMS`,
  `ASSEMBLER_STREAM`, `MERGE_POLICY`, `FALLBACK_POLICY`) перекрывают файл,
  неизвестное имя/мусор → `StreamConfigError`. При `enabled: false` секция
  валидируется, но движок не включается.
- Движок (параллельные кандидаты + assembler, `meta-review-result.json`)
  смержен: fah-verify#81 (`0a3869d`, merged 2026-12-28), код —
  `scripts/harness2_review.py` (`run_harness2_review`, `enabled_config`,
  `harness2_enabled`), стратегии/промпт assembler'а — `review/strategy_*.md`
  и `review/meta_review_assembler_prompt.md`; вызывает его `scripts/meta_review.py`.
- Отчётность — fah-shell#81 (merged `d277115`): `fah-shell/scripts/meta_review_report.py`
  читает `meta-review-result.json` (схема `harness2-review-report/v1`,
  `harness2: null` → `disabled/absent`, битый/противоречивый блок → fail-closed
  exit 2); `fah-shell/scripts/ab_report.py` добавляет колонку `agreement`
  (`unanimous|majority|split|assembler_overrides` — значение движка).

## Потоки ревью и Q2-ключ

Список потоков декларативен: `review.streams` в `fah.config.yml` (env
`REVIEW_STREAMS` — явный override). Число потоков не хардкодится. У каждого
потока свои модели (primary → fallback) и явный `key_env`; отсутствующий ключ
никогда не подменяется чужим (`KeyUnavailableError`), при 401 цепочка
переходит на следующий живой ключ. Смешанный поток (NVIDIA + SubQ модели) или
чужой `key_env` отклоняется fail-closed.

Выбор потока: свободный поток с наименьшим номером (SubQ-потоков сейчас нет);
все заняты → явная ошибка `StreamCapacityError` (shared-потока нет). Занятость считается по
активным lease-check-run'ам `meta-review-stream-lease` на закреплённом
anchor-коммите с TTL; гонка разрешается детерминированно по id check run.
Ёмкость ключа — сумма декларативных лимитов `providers.<p>.limit` живых ключей
(`HARNESS_KEY_LIMIT_<PROVIDER>` может перекрыть), а не магическая константа.

### Q2: откуда meta-review берёт NVIDIA-ключ

Очереди NVIDIA: **Q1 / issue** — base `NVIDIA_API_KEY` и нечётные
`NVIDIA_API_KEY_1/3/5…`; **Q2 / service** — чётные `NVIDIA_API_KEY_2/4/6…`.
Meta-review относится к Q2 (service). Провайдер `subq` спящий: активных
SubQ-маршрутов/ключей нет (убраны 2026-12-21), workflow секреты `SUBQ_*` не
прокидывает.

Маршрутизация уже существующая, новый селектор не нужен:

1. `fah.config.yml` объявляет `providers.nvidia.secret:
   VERIFY_NVIDIA_API_KEY`, `queue: service`, `limit: 5` (решение владельца
   2026-12-24: 5 задач на NVIDIA-ключ; env-override
   `HARNESS_KEY_LIMIT_NVIDIA`; актуальное значение — источник истины
   `fah-verify/fah.config.yml`, `providers.nvidia.limit`).
2. Шаг workflow «Select reviewer key (declarative chain)» передаёт
   `scripts/nvidia_key.py` декларативную цепочку review:
   `python scripts/nvidia_key.py --chain review --config fah.config.yml --discriminator "$PR_NUMBER"`.
3. Selector: сперва явный `REVIEW_API_KEY` (первый override в
   `select_review_key_name`), затем `review.key_chain`; для записи `nvidia`
   явный алиас `VERIFY_NVIDIA_API_KEY` приоритетен, если задан; иначе
   динамическая ротация чётных `NVIDIA_API_KEY_2/4/6…` (стабильно по
   `PR_NUMBER`: `index = discriminator % len(candidates)`).
4. Fallback Q2 → Q1 запрещён: service-очередь никогда не берёт
   `NVIDIA_API_KEY` или нечётный ключ; нет подходящего ключа — явная ошибка.
5. Наружу отдаётся только ИМЯ ключа (`GITHUB_OUTPUT`); значение берётся в шаге
   Review PR через `secrets[<имя>]` и не печатается. Полный дамп секретов в
   env запрещён; selector читает bounded allowlist имён.

Диапазон `1..16` — allowlist ИМЁН, а не ёмкость: добавление
`NVIDIA_API_KEY_4` без правок кода или переменных включает его в Q2 на
следующем прогоне. Ёмкость считается по живым ключам и декларативным лимитам.

## Локальная проверка

```bash
pip install -r requirements.txt
python -m unittest discover -s tests -v
python -m py_compile scripts/*.py
```
