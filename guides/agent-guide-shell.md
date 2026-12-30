# Справочник агента: fah-shell

Компактный рабочий справочник для агента и субагента, который работает в
`fah-shell` — Python/bash-оболочке рекурсии Harness², A/B-анализа и памяти
уроков. Это **не** веб-приложение и не копия `fah-core`: dispatch, publish,
guard и очередь задач остаются в core; задачи и надзор — в `fah-core`
(`target:fah-shell`). Факты сверены с live `main` `e0920dc` (2026-12-29).

## Где что лежит

| Путь | Назначение |
|---|---|
| `fah.config.yml` | identity репозиториев (A-39) + декларативный конфиг провайдеров: `providers.nvidia` (`secret: NVIDIA_API_KEY_2`, `queue: service`, `limit: 5`) и `providers.subq` (`secret: SUBQ_API_KEY`, `queue: subq`, `limit: 5`) |
| `scripts/key_select.py` | единый выбор ИМЕНИ ключа провайдера по очереди (Q1/Q2 NVIDIA, пул SubQ), слоты и декларативные лимиты |
| `scripts/harness2_lab.sh` | воспроизводимый Harness² JobBench lab: режимы `setup|check|path|run|demo`, durable `.harness-state/harness2-lab` |
| `scripts/harness2_install_check.py` | install-only preflight для `check`: тот же pinned upstream с `judge=False`, без judge credentials |
| `scripts/harness2_report.py` | machine-readable отчёт прогона lab (`harness2-lab-report/v2`, чтение v1 через `--read`, redaction секретов) |
| `scripts/ab_report.py` | агрегаты A/B по режимам памяти, парам, baseline-проверке и sidecar-отчётам |
| `scripts/ab_support.py` | общие redaction-хелперы и fail-closed чтение GitHub variable (без зависимости от core) |
| `scripts/ab_compare.py` | offline-сравнение `retrieved` vs `baseline` по `ab_batch_report.json` (`--min-pairs`, по умолчанию 50) |
| `scripts/ab_quality.py` | чистые stdlib-хелперы quality-метрик (трёхзначная логика: значение или `None`/unknown) |
| `scripts/ab_benchmark.py` + `benchmarks/ab_subset.json` | benchmark-контур A/B: `check|plan|run-lab|run`, пины model/seed/base SHA |
| `benchmarks/` | `ab_subset.json` (пины model/seed/base SHA и задачи), `ab_fixture_results.example.json`, `jobbench-v1/tasks.json` |
| `scripts/probe_budget.py` | бюджет probe-прогонов пакета A/B (гейт отчётности) |
| `scripts/harness_bench.py` | JobBench adapter slice 1: манифест → две ноги (`baseline`, `retrieved`) → `bench_report.json/.md` |
| `scripts/candidate_report.py` | pure-reader отчёт по двум кандидатам A/B и assembler (`harness2-candidate-report/v1`) |
| `scripts/meta_review_report.py` | pure-reader отчёт по `meta-review-result.json` (`harness2-review-report/v1`) |
| `scripts/usage.py` | агрегация `usage*.json` прогонов по маршрутам и стоимости |
| `scripts/structured_memory.py` | схема и read-only retrieval опубликованных уроков (максимум 3 урока) |
| `scripts/extract_lesson.py` | facts-only выжимка прогона; модель (NVIDIA NIM) — только по явному `--model` |
| `scripts/publish_lessons.py` | доверенный offline-публикатор: валидация → карантин → дедуп/конфликты → GC → snapshot + `EXPERIENCE.md` |
| `scripts/shell_support.py` | redaction/GitHub/zip-хелперы для memory-инструментов (реэкспорт из `ab_support`) |
| `memory/draft.json` | черновик уроков этого репозитория (2 урока без `evidence_contrast` → при publish уходят в карантин) |
| `.github/workflows/harness2-lab.yml` | ручной `fah-shell / harness2-lab`: `check|setup|demo|run|bench` |
| `.github/workflows/memory-facts.yml` | ручной stage B: facts-only выжимка прогона по `run_id`/`work_repo` |
| `.github/workflows/memory-publish.yml` | stage C: публикация черновика в snapshot `fah-work` через PR (без auto-merge) |
| `.github/workflows/test.yml` | native CI: unit-тесты, `bash -n`, `harness2_lab.sh path` и parity-пин схемы с `fah-work` |

## Q2-селектор ключей (`scripts/key_select.py`)

Декларативный конфиг — `fah.config.yml` (только имена секретов, очереди и
лимиты; значений там нет). Карта `owner`/`repos` сверяется с пином
`REPO_ANCHOR` + `REPO_MAP_SHA256` в `key_select.py` (fail-closed
`RepoConfigError` при дрейфе).

Очереди NVIDIA: **Q1 / `issue`** — base `NVIDIA_API_KEY` и нечётные
`NVIDIA_API_KEY_1/3/5…`; **Q2 / `service`** — чётные `NVIDIA_API_KEY_2/4/6…`
(lessons/assembler/bench этого репозитория работают в Q2/service). SubQ:
`SUBQ_API_KEY` = ключ 1 (Q4), `SUBQ_API_KEY_2` = ключ 2 (Q5), …; пул выбора —
`subq`; имя `SUBQ_API_KEY_1` не существует и трактуется как мусорное.

Правила выбора:

- обнаружение динамическое по живым каноническим именам, число ключей нигде
  не захардкожено; мусорные имена (`NVIDIA_API_KEY_X`, `_02`, …) игнорируются;
- alias из `fah.config.yml` (`secret`/`alias`) приоритетен, если он живой, и
  обязан принадлежать запрошенной очереди;
- выбор стабилен по discriminator (issue/run): `index = discriminator % len(candidates)`;
- fallback между очередями запрещён: при наличии нумерованных ключей пустая Q2
  не берёт Q1; исключение обратной совместимости — исторический одиночный
  legacy `NVIDIA_API_KEY` без нумерованных ключей (прежнее поведение);
- наружу отдаётся только ИМЯ ключа (значения не читаются/не печатаются);
- лимит на ключ декларативен: `providers.<provider>.limit` или env-override
  `HARNESS_KEY_LIMIT_<PROVIDER>`; слоты = лимит × число живых ключей очереди.

CLI:

```bash
python3 scripts/key_select.py select --provider nvidia --queue service \
  --discriminator "$RUN_ID" --config fah.config.yml
python3 scripts/key_select.py slots --provider nvidia --queue service --config fah.config.yml
```

Workflow `harness2-lab.yml` передаёт в шаг выбора только allowlist чётных
`NVIDIA_API_KEY_2/4/6/8/10/12/14/16` и при пустой очереди падает fail-closed
(«no live NVIDIA Q2 key», без подмены Q1). Значение берётся в model-step через
`secrets[steps.nvidia-key.outputs.name]`; полный дамп secrets запрещён.

## Harness² lab (`harness2_lab.sh`)

Lab — воспроизводимый JobBench-прогон на pinned upstream
`google-research/harness2@6868817518876de8fd170c6a8354daca273b6191`.
Durable-корень по умолчанию — `.harness-state/harness2-lab` внутри репозитория
(переопределение `HARNESS2_LAB_DIR`): кэшируется только `upstream`
(source, `.venv`, зависимости), результаты — отдельно в
`runs/<run-id>/**`, исторические runs не удаляются.

Режимы скрипта: `setup`, `check`, `path`, `run`, `demo`; неизвестный режим —
rc 2. Переменные:

- `HARNESS2_OFFLINE` — строго `0|1` (иначе rc 2, включая `path`); в `1`
  запрещены `git clone/fetch`, `pip install`, `npm`, `uv`, `harness2-setup`:
  проверяется готовый снапшот, холодный/неполный → rc 5;
- `HARNESS2_MEMORY_MODE` — строго `baseline|retrieved` или пусто (иначе rc 2);
  пишется в `lab-manifest.json` и пробрасывается дочерним командам; честное
  ограничение — pinned upstream уроков в solver не инжектит;
- `HARNESS2_SEED` — целое (передаётся одинаково solver/judge/report);
- `HARNESS2_MAX_TASKS` — строго целое 1..3;
- `HARNESS2_RUN_ID` — безопасный плоский id (`[A-Za-z0-9][A-Za-z0-9._-]{0,127}`,
  без `..`), иначе rc 2;
- `HARNESS2_EXPECTED_DATASET_REVISION` — сверка revision до модельных вызовов
  (несовпадение → rc 6).

`run` требует `NVIDIA_API_KEY`, k=1, один домен, 1..3 задачи и для не-Gemini
судьи также judge key/base; машинный результат —
`runs/<run-id>/jb/sanitized/harness2-report.json`. Raw stdout solver/judge не
печатается: сначала приватный временный каталог, затем sanitized `solver.log`,
`judge.log`, `report.txt`, JSON; ошибка sanitization — fail-closed. `status=success`
требует нулевой rc solver/judge/report и хотя бы одну graded row текущего run.
`demo` (`harness2-demo --k 2`) моделей и JobBench setup не требует.

## Workflow `fah-shell / harness2-lab`

Только `workflow_dispatch`, `if: github.ref == 'refs/heads/main'`, timeout 240
минут, concurrency `fah-shell-harness2-lab` (`cancel-in-progress: false`).

Inputs: `mode` (`check|setup|demo|run|bench`, по умолчанию `check`), `offline`
(`0|1`), `seed`, `solver_model`/`judge_model` (по умолчанию
`nvidia/nemotron-3.5-super-vl-120b-a12b`), `domain`
(`bookkeeping_accounting_and_auditing_clerks`), `max_tasks` (`1`), `confirm`.

- Confirm-гейты: `mode=run` требует `confirm=run-harness2`, `mode=bench` —
  `confirm=bench-ab`;
- `setup/check/demo` идут отдельным шагом без model credentials;
- `run` и `bench` сначала выбирают Q2-ключ (см. выше), затем model-step;
- `mode=bench` запускает `ab_benchmark.py run-lab --subset benchmarks/ab_subset.json
  --report .../ab-benchmark-report.json --markdown .../ab-benchmark-report.md --strict`
  (при `offline=0` добавляется `--online`);
- artifacts: sanitized lab-файлы для `run`, `ab-benchmark-report` (JSON+MD,
  `always()`), sanitized demo-файлы для `demo`; всё остальное (raw `.raw` и
  всё дерево `runs/`) не публикуется.

## A/B-анализ и отчёты

`ab_report.py` читает каталог артефактов (`--artifacts`), `--pairs`,
`--outcomes`, `--batch-report` (из core), `--arms` (приоритетнее
батч-отчёта), пишет `--report`/`--markdown`; строки проходят redaction.
`candidate_report.json` подхватывается как sidecar-роль `candidate-report`.

`ab_compare.py` принимает один или несколько `ab_batch_report.json` (файлы или
каталоги рекурсивно), сравнивает `retrieved` и `baseline` только по сравнимым
парам (обе ноги `success`), вердикт — при не меньшем `--min-pairs` (default 50)
числе сравнимых пар, иначе `insufficient_data`. `--format json|md`, `--out`;
exit `0` — успешно, `2` — вход не найден или непригоден.

`ab_benchmark.py` — контур `fah-core#195`: фиксированный subset
(`benchmarks/ab_subset.json`, схема `fah-shell-ab-benchmark-subset/v1`) с
пинами model/seed/base SHA и задачами. Подкоманды: `check`, `plan`, `run-lab`
(живое исполнение плана через `harness2_lab.sh run`, по умолчанию offline,
`--online` — явный opt-in, `--strict`), `run` (офлайн FixtureRunner по
локальным фикстурам). Режимы памяти различаются `HARNESS2_MEMORY_MODE`; отчёт
честно несёт `comparison.memory_injection` и `effect_comparable`
(= `comparable` и `memory_injection is True`): `JobBenchLabRunner` объявляет
`false`, поэтому per-leg метрики валидны, но дельту нельзя атрибутировать
памяти. Отчёт `fah-shell-ab-benchmark-report/v1`: `manifest`, `rows`,
`by_mode`, `by_pair`, `comparison`, `baseline_check` (`by_features` —
ключ `ab_report.py`, не benchmark-отчёта); неизвестная стоимость — `None`,
не `0.0`.

`probe_budget.py`: пробами считаются только режимы `playbook`, `retrieved` и
`full` (`baseline`/`shadow` не входят). Бюджет — `--budget N` (токен не
нужен) или repo variable `HARNESS_PROBE_BUDGET` в `--repo` (по умолчанию
`free-autonomy-harness/fah-core`; только этот путь читает variable и требует
`GH_TOKEN`/`GITHUB_TOKEN`). Коды
возврата: `0` — в пределах бюджета, `1` — превышен, `2` — ошибка
аргументов/входа/конфигурации (fail-closed, «бесконечного бюджета» нет).

`harness_bench.py` (JobBench adapter slice 1): манифест
`benchmarks/jobbench-v1/tasks.json` (`{id, issue_body, base_sha, model_pin,
seed}`, дубли id запрещены), каждая задача гоняется двумя ногами
`baseline`→`retrieved` последовательно; схема отчёта
`fah-shell-jobbench-bench-report/v1`, файлы `bench_report.json` и
`bench_report.md`. CLI: `check --manifest PATH` (валидация и сводка), `run
--manifest PATH --fixtures PATH --out-dir DIR [--strict]` (офлайн-фикстуры).
`run` с `--strict` возвращает exit 1 при нарушении пинов (`pinning_ok=false`).

`candidate_report.py`: вход — каталог прогона с `A/` и `B/` (`patch.diff`,
`meta.json` с `verify.verdict` `pass|fail`) и опциональным `assembler/`
(`meta.json` с моделью, отличной от обеих кандидатных, `decision.md` с
`DECISION: own_version`, `patch.diff`). Пишет `candidate_report.json` (схема
`harness2-candidate-report/v1`) и `candidate_report.md`: контрактный
`DECISIONS = ("own_version",)`, при отсутствии/конфликте/неподдерживаемом
`DECISION` — детерминированный fallback (`verify pass > fail`, attempts,
размер патча, имя кандидата) с полями `decision_source = "fallback"` и
`fallback_decision`; аддитивный блок `comparison` (A/B/assembler) при
неизменной схеме. Патчи только измеряются/хешируются, не исполняются, сети
нет. CLI: `--run-dir DIR --out DIR`.

`meta_review_report.py`: pure-reader по `meta-review-result.json` (схема
`harness2-review-report/v1`, `--result` по умолчанию `-` — stdin, `--out
DIR`); пишет `meta_review_report.json/.md`, считает agreement кандидатов и
assembler (`unanimous|majority|split|assembler_overrides`), `degraded`;
битый/противоречивый вход — fail-closed.

`usage.py`: `python3 scripts/usage.py --dir PATH [--json]` агрегирует
`usage*.json` (вложенные каталоги тоже) по маршрутам и стоимости; `--json`
пишет с `allow_nan=False`, неизвестная/нечисловая стоимость показывается
`unknown` и не выдаётся за ноль.

## Память уроков (`extract_lesson` / `publish_lessons`)

Пайплайн самодостаточен, работает с локальными файлами/артефактами и **сам
ничего не публикует**; публикация снапшота — доверенный операторский workflow.

`extract_lesson.py`:

- по умолчанию facts-only: детерминированная выжимка из артефакта прогона
  (`meta.json`, verify, usage, summary) в `facts.json`, без модели и
  `NVIDIA_API_KEY`;
- модель (NVIDIA NIM) вызывается только по явному `--model [NAME]` (без
  значения — `DEFAULT_MODEL`); ответ — строгий JSON `{"lessons": [...]}`,
  каждый урок проходит `structured_memory.validate_lesson(strict=True)`,
  невалидные уходят в карантин и не попадают в draft;
- флаги: `--run-id`/`--work-repo` (скачивание артефакта, нужен `GH_TOKEN`)
  или `--artifact-dir`, `--facts-out`, `--out`, `--quarantine`, `--force`,
  `--timeout` (default 300). Секреты/URL в тексте урока запрещены схемой.

`structured_memory.py`: read-only retrieval из versioned JSON snapshot, без
записи, online learning и embeddings; `MAX_LESSONS = 3`; поля
`REQUIRED`/`ALLOWED`, `evidence_contrast` (P-H2.4) обязателен только на
publish-пути, `provenance` в схеме опционален (только для retrieval старых
уроков), но на publish-пути `publish_lessons.py` (и `extract_lesson.py`)
вызывает `require_provenance()`: нужны `provenance.run` и ссылка `issue`
или `pr`, иначе урок уходит в карантин; `FORBIDDEN`/`STRICT_FORBIDDEN`
режут URL/секреты/CoT.

`publish_lessons.py publish --draft FILE --snapshot FILE --quarantine DIR
[--report FILE] [--last-lesson-floor/--no-last-lesson-floor]`:
валидация → карантин невалидных → канонический дедуп по id и content-key →
конфликты (`conflicts`, `supersedes_hints`, без перезаписи) → GC по retention
(кандидаты — схемно-валидные записи вне `eligible_lessons`: TTL-истёкшие,
`superseded`, `outcome-blocked`; схемно-битые не трогаются; удаляются только
те, у кого не сработало ни одно keep-правило: `retention` (возраст ≤
`RETENTION = 180 дней`), `duplicate_id`, `outcome_blocked`,
`invalid_created_at`, `future_created_at`, `superseded_by_removed`,
`last_lesson_floor`, `gc_error`, `no_valid_lessons`; floor «последний урок»
по умолчанию выключен, включается `--last-lesson-floor` или env
`HARNESS_LAST_LESSON_FLOOR=1`) → versioned snapshot + `EXPERIENCE.md`.
Подкоманда `facts --run-id N --work-repo OWNER/REPO --out FILE` требует
`GH_TOKEN`.

Workflow stage B `.github/workflows/memory-facts.yml` (только
`workflow_dispatch`, `if: refs/heads/main`, timeout 30): inputs `run_id`
(обязательный, число), `work_repo` (по умолчанию `<owner>/fah-work`),
`use_model=false`, `model`. Read-only App-токен с `permission-actions: read`
(нужны `APP_ID`/`APP_PRIVATE_KEY`, fail-closed); обычный путь — facts-only без
модели; `use_model=true` — отдельный шаг с allowlist Q2-ключей
`NVIDIA_API_KEY_2..16` и проверкой `key_select.py` до CLI. Артефакты
(`memory-facts-<github.run_id>-<github.run_attempt>`, 30 дней): только
redacted `facts.json`, `report.json`, `model-report.json` из
`memory-stage-out/`.

Workflow stage C `.github/workflows/memory-publish.yml` — триггеры
`repository_dispatch` типа `lessons-extract-ready` и `workflow_dispatch`;
inputs: `work_repo` (allowlist ровно `<owner>/fah-work`, иначе fail-closed),
`draft_source` (`local|artifact`, default `local`), `artifact_run_id`,
`artifact_name`, `source_repo`. В `repository_dispatch` режим `artifact`:
из `client_payload` читаются `artifact_run_id`, `artifact_name`, `work_repo`;
скачивается `draft.json` из artifact с именем `artifact_name` (напр.
`lessons-extract-<agent_run_id>`) в `source_repo` (allowlist
`<owner>/fah-work`). Job `publish` — только
`github.ref == 'refs/heads/main'`, `environment: memory-publish`, timeout 15,
`permissions: contents: read`; пишущий App-токен ограничен
`permission-contents: write` + `permission-pull-requests: write` (в artifact-
режиме ещё `permission-actions: read`). Итог — только PR в `fah-work` (ветка
`harness/memory-publish-<UTC>`), авто-merge и прямой записи в main нет;
artifacts — redacted `report.json` и `quarantine/` (30 дней). Guard по
`refs/heads/main` — defense-in-depth; реальная граница — настройки
environment `memory-publish` и branch protection/CODEOWNERS, их настраивает
владелец.

## Native CI и parity-пин

`.github/workflows/test.yml` (`pull_request`, `push` в `main`,
`workflow_dispatch`): job `unit` — `pip install -r requirements.txt`,
`python -m unittest discover -s tests -v`, `bash -n scripts/harness2_lab.sh`,
`bash scripts/harness2_lab.sh path`; job `parity` — checkout `fah-work` на
пине `9d53f716f1dbb699cbb8422e024ad13e63f3d2ed`, проверка
`git merge-base --is-ancestor HEAD origin/main`, затем
`tests.test_publish_lessons.SchemaParityTest` с `HARNESS_WORK_CHECKOUT`.
Пин адресуется контентом: `WORK_PARITY_SHA256` в тесте
(`49a732a5…`) сверяет sha256 `scripts/structured_memory.py`; бамп — одним
коммитом с `ref` в workflow.

## Устаревшее (не использовать)

- Старые имена `harness-*` заменены на `fah-*` (CV156); `harness-core` →
  `fah-core`, `harness-work` → `fah-work` и т.д.
- `harness2_lab.sh` в `fah-core` больше нет: реализация и workflow
  `harness2-lab.yml` живут в `fah-shell`; регрессионный тест
  `fah-core/tests/test_harness2_lab_removed.py` запрещает их возврат в core.
- Пакетные A/B-запуски, dispatch и очередь в `fah-shell` не переносятся;
  `ab_report`/`ab_compare`/`probe_budget` — только чтение и отчётность.
- Модули, реестр и event-store — в `fah-connection`, не здесь.
- `SUBQ_API_KEY_1` не существует (ключ 1 — `SUBQ_API_KEY`); мусорные имена
  ключей (`NVIDIA_API_KEY_X`, `_02`) не использовать.
- `fah.config.yml` хранит только имена секретов/очереди/лимиты; значения
  секретов в репозиторий не писать.

## Команды тестов (fah-shell)

```bash
python3 -m pip install -r requirements.txt
python3 -m unittest discover -s tests -v
bash -n scripts/harness2_lab.sh
bash scripts/harness2_lab.sh path
```

На live `main` `e0920dc` (2026-12-29): `Ran 1171 tests`, `OK (skipped=2)` —
пропущены `SchemaParityTest` без `HARNESS_WORK_CHECKOUT` и тест живого
снапшота (`memory/` не входит в репозиторий). `requirements.txt` пинит
`PyYAML==6.0.5`.
