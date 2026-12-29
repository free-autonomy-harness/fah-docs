# Справочник агента: fah-chronicle

`fah-chronicle` — **публичный репозиторий-приёмник сгенерированных
данных** хроники harness (`free-autonomy-harness/fah-chronicle`, default
branch `main`, GitHub Pages: https://free-autonomy-harness.github.io/fah-chronicle/).
Руками его содержимое не правится: источник генерации —
`fah-core/scripts/chronicle.py` и workflow `core / chronicle`
(`fah-core/.github/workflows/chronicle.yml`), публикация — только
доверенным `sync` через ветку + PR. На момент сверки (2026-12-29, live
main `fah-chronicle` — `4851878`, `fah-core` — `f820451`).

## Что лежит в fah-chronicle

| Путь | Что это |
|---|---|
| `YYYY-MM/YYYY-MM-DD.md` | дневной отчёт: markdown для людей + машинный блок `<!-- chronicle-day v2 -->` с JSON-фактами; по месяцу на каталог |
| `index.html` | единый статический сайт по дереву месячных md (CSS/JS встроены, поиск по тексту, внешних зависимостей нет) |
| `README.md` | README владельца (sync его не трогает; в тексте осталось старое имя `harness-chronicle`) |

Состояние live на сверке: 9 дней `2026-12/2026-12-08.md` …
`2026-12-16.md` (первый день `2026-12-08` — ещё с маркером v1,
остальные — v2), `index.html` ~136 КБ, ветка `harness/chronicle` —
рабочая ветка sync-PR. В репозитории нет CI и issues выключены
(`has_issues=false`); Pages — legacy-режим из `main` (`/`), статус
`built`. App харнеса установлен на репозиторий (нужен для записи).

## Где источник: fah-core

| Путь в `fah-core` | Роль |
|---|---|
| `scripts/chronicle.py` | генератор: команды `day`, `site`, `sync` (и внутренний merge через premerge gate) |
| `.github/workflows/chronicle.yml` | workflow `core / chronicle` |
| `scripts/premerge_gate.py` | общий premerge gate для `sync --merge` |
| `scripts/audit_autonomy.py` | лёгкий аудит автономии для блока «Аудит автономии» |
| `scripts/common.py` | GitHub-клиент, `redact_secrets`/`redact_secret_values`, `TARGET_ALIAS_DRIFT`, `load_target`, `contains_secret_value` |
| `scripts/daily.py` | `TEST_USER_MARKER`, `parse_test_user_fields` (вердикты test-user) |
| `scripts/repo_new.py` | `_validate_full_name` для `--repo` |
| `tests/test_chronicle.py`, `tests/test_chronicle_workflow.py` | юнит-тесты генератора и workflow-контракта |

### Workflow `core / chronicle`

- Триггеры: `schedule` cron `17 * * * *` (раз в час), `workflow_dispatch`
  с inputs `date`, `issue_repo`, `diary_issue` = 15, `chronicle_repo`,
  `base_branch` = `main`, `publish` = true, `force_merge` = false, и
  `workflow_run` после завершения `core / daily` и `core / publish`. Блок
  `inputs:` принадлежит `workflow_dispatch` (баг вложенности исправлен в
  `fah-core` PR #480, `7b2f88a`, 2026-12-29); workflow передаёт их через
  `github.event.inputs.*`. Concurrency `core-chronicle`, без отмены; job
  timeout 15 мин; `permissions: contents: read` на workflow-уровне.
- Токены (GitHub App, `APP_ID`/`APP_PRIVATE_KEY`): core-token — issues
  read на `fah-core`; chronicle-token — contents/pull-requests/checks/
  statuses на репозиторий хроники; verify-token — dispatch meta-review,
  если задана variable `HARNESS_VERIFY_REPO`.
- Шаги: restore уже опубликованного дерева из `fah-chronicle` (месячные
  каталоги + `index.html`; шаг необязательный) → `day` → `site` →
  `sync --merge` (если publish != false и токен хроники получен) →
  artifact `chronicle-tree` (90 дней). `--prune` намеренно не
  передаётся: sync аддитивен и не стирает историю.
- Переменные окружения генератора: `HARNESS_CHRONICLE_REPO` (default
  `fah-chronicle`), `HARNESS_ISSUE_REPO`, `HARNESS_DIARY_ISSUE`,
  `HARNESS_BOT_LOGIN`.

### CLI `scripts/chronicle.py`

```bash
python scripts/chronicle.py day  --issue-repo o/fah-core --diary-issue 15 \
    --date 2026-12-07 --out chronicle [--json]
python scripts/chronicle.py site --out chronicle [--index PATH]
python scripts/chronicle.py sync --out chronicle --repo o/fah-chronicle \
    [--base main] [--branch harness/chronicle] [--title ...] \
    [--prune] [--dry-run] [--merge]
```

Команда `day` собирает факты из `fah-core`: target-манифесты
(`targets/*.yml`) + секция `core`; issue по лейблам `target:<alias>`
(включая legacy-алиасы через `TARGET_ALIAS_DRIFT`), `harness:done`,
`harness:failed`, `harness:task`, `harness:active`, `harness:backlog`,
`harness:continue`;
для `harness:failed` — первая строка code-блока из `## Harness: ошибка`;
для закрытых — финальный блок «Сделано/Проверено/Осталось» из
комментария `core/publish/run.py`; вердикты test-user с маркером
`<!-- test-user:verdict -->`. Фоновый шум (прогоны Actions, дневной
дайджест, dispatch, health) в хронику не попадает; пустые секции
репозиториев в день не пишутся. Файл дня детерминирован и
перезаписывается целиком. Все тексты из GitHub проходят redact
секретов.

## Формат файла дня и машинный блок

- `DAY_MARKER = "<!-- chronicle-day v2 -->"`, исторический
  `LEGACY_DAY_MARKER = "<!-- chronicle-day v1 -->"`, `FACTS_VERSION = 2`.
- Маркер валиден только отдельной строкой (`DAY_MARKER_RE`), после него —
  fence длиннее любого run обратных кавычек в payload (минимум ```` ``` ````)
  с `json` и объектом фактов (`version`, `date`, `issue_repo`,
  `diary_issue`, `repos[]` по alias с `tasks`, `failures`, `verdicts`,
  `audit`). Свободные тексты в markdown дня html-экранируются (`_md_esc`,
  `_md_cell`, `_md_url`); JSON-блок сырой, `parse_day_file` принимает fence
  длиной не меньше открывающего.
- `parse_day_file(path)` → `(дата, факты | None, сырой текст)`: берёт
  последний валидный маркер, читает ровно один JSON-объект
  (`JSONDecoder.raw_decode`), принимает и v1 (старые дни не
  переписываются), и v2; файл без валидного блока остаётся с `None`
  фактов.
- `render_day_markdown(facts)` пишет заголовок «Хроника YYYY-MM-DD»,
  пометку «файл генерируется автоматически … руками не правится»,
  секции репозиториев и «Аудит автономии» с бейджем
  `_audit_badge`: `PASS` / `FAIL` / `ОШИБКА` (ошибка аудита не
  маскируется под PASS; `audit_facts` зовёт `audit_autonomy.audit` за 7
  дней — `cap_violations`, `kernel_pushes`, ошибка redacted ≤ 200
  символов).

## Сайт `index.html`

`site` (`collect_days` → `render_site`) читает только пути вида
`YYYY-MM/YYYY-MM-DD.md` (symlink'и и выход за корень дерева
пропускаются), группирует по репозиториям (alias), внутри — дни по
убыванию; аудит дня показывается один раз (в первой карточке дня).
Контракт якорей: `#r-<alias>` — секция репозитория,
`#d-<alias>-<YYYY-MM-DD>` — карточка дня. Роутинг поиска и фильтрация —
встроенный JS, без внешних CDN.

## Публикация: `sync` и premerge gate

- `sync_tree` публикует только управляемые пути (`YYYY-MM/YYYY-MM-DD.md`
  и `index.html`); README и прочие файлы репозитория не трогает и не
  удаляет. По умолчанию sync **аддитивен**: отсутствующие локально
  управляемые файлы в репозитории сохраняются; удаление — только явным
  `--prune`. Содержимое с secret-like строкой (`contains_secret_value`)
  отклоняется fail-closed ещё до публикации.
- Механика: blob'ы → tree на base → commit → ветка
  `harness/chronicle` (существующая ветка обновляется force, т.к. после
  squash-merge её head не предок) → PR (существующий PR обновляется;
  заголовок по умолчанию `chronicle: обновление хроники`, живой пример —
  PR #127). `sync` сам по себе PR не мержит.
- `sync --merge` (`_cmd_sync` → `merge_chronicle_pr`): squash-merge
  **своего** PR только по exact head SHA sync-коммита и только после
  `premerge_gate`: свежий meta-review в `manual-channel` с
  `channel_id="chronicle"` (dispatch в `VERIFY_REPO` с `VERIFY_TOKEN`,
  `META_REVIEW_WAIT_SECONDS=600`) и evidence. `require_native_ci=False`
  (в `fah-chronicle` нет CI) и `require_external=False`
  (`external/verify` хронику не покрывает); при отсутствии
  `VERIFY_REPO`/`VERIFY_TOKEN`/мета-ревью merge запрещён fail-closed —
  PR остаётся открытым, а следующий прогон обновит ветку и повторит
  gate. Единственный явный bypass — input `force_merge` (`FORCE_MERGE`),
  как в publish. Ошибки gate редактируются redact'ом и в stdout, и в
  stderr.

## Что руками не делать

- Не править `fah-chronicle` напрямую (ни UI, ни PR'ом, ни force-push):
  репозиторий — только приёмник доверенного sync; ручная правка будет
  перезаписана следующим прогоном `day`/`site`.
- Не переписывать старые дни и их маркеры v1 — история остаётся как
  есть, сайт читает оба формата.
- Не менять `index.html` вручную — он детерминированно собирается
  `site` из дерева md.
- Не передавать `--prune` без осознанного решения оператора: без него
  sync сохраняет опубликованную историю.
- Локальный прогон генератора требует `GH_TOKEN` с доступом к issues
  `fah-core` (для `day`); для `sync` — токен с contents/pull-requests
  write на репозиторий хроники. URL сайта в консоли задаётся
  `CHRONICLE_URL` в `fah-console/src/dashboard.ts` и может
  переопределяться полем `chronicle_url` в target-манифесте.
