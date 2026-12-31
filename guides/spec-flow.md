# Как работает SPEC: от вердикта `done` до надзора от спецификации

> Операторская документация. Всё ниже — по коду на 2026-12-28 (сверено по
> live `origin/main`).
> Источники: `work/scripts/test_user.py`, `work/.github/workflows/test-user.yml`,
> `fah-manage-settings/scripts/spec_merge.py`,
> `fah-manage-settings/.github/workflows/spec-merge.yml`,
> `core/scripts/project_report.py`, `core/scripts/daily.py`,
> `core/scripts/repo_new.py`, `core/.github/workflows/daily.yml`.
> Число строк в скобках — строки в этих файлах на дату сверки; надёжнее искать
> по именам функций/констант.

## Коротко (одним абзацем)

`SPEC.md` — это снимок требований проекта в target-репо. Его создаёт
**тестирующий юзер**, а не агент: когда вердикт `done` получен, скрипт
`work/scripts/test_user.py` собирает требования из изначального (учредительного)
issue, кладёт их в `SPEC.md`, открывает PR в target-репо и (по запросу) сам
просит доверенный workflow слить этот PR. После merge надзор за проектом
идёт от `SPEC.md`, а не от issue. Если PR не слился — надзор продолжает идти от
прежнего `SPEC.md` (или от изначального issue), и issue об этом честно
сообщает.

## Кто за что отвечает

| Актёр | Роль в цикле SPEC |
|---|---|
| `work / test-user` (workflow) | гоняет ревью живого сайта и всю цепочку SPEC-PR |
| `work/scripts/test_user.py` | читает требования, пишет `SPEC.md`, открывает PR, просит merge, комментирует issue |
| `manage / spec-merge` (workflow в `fah-manage-settings`) | доверенный merge SPEC-PR (Admin App, `Administration: write`) |
| `fah-manage-settings/scripts/spec_merge.py` | guard: сливает только PR, меняющие ровно один data-файл `SPEC.md` |
| `core / daily` | каждое утро вызывает `work / test-user` по каждому живому проекту — с `merge_spec=true` |
| `core/scripts/daily.py` + `core/targets/*.yml` | перечень живых проектов, их базовая ветка и номер учредительного issue (`founding_issue`) — оттуда берётся точка отсчёта SPEC |
| `core/scripts/repo_new.py` | при создании нового target-репо заводит учредительное issue в `fah-core` с лейблом `target:<alias>` — это будущее `founding_issue` (для служебных листьев `template=leaf` — не создаётся) |
| `core/scripts/project_report.py` | показывает в дневнике, что слито, к какой задаче относится PR и какой последний вердикт |
| Оператор | смотрит issue/дневник; руками нужен только если merge не прошёл (см. «Если что-то пошло не так») |

## Путь по шагам

### 0. Откуда берутся требования (до вердикта)

Точка отсчёта — **учредительное issue** проекта: `core / daily` берёт его номер
из манифеста `core/targets/<alias>.yml` (поле `founding_issue`;
`enumerate_projects` в `daily.py:1608-1645`, шаг dispatch в `daily.yml:337-395`;
при пустом — проект пропускается, `daily.yml:362-365`).
У нового target-репо это issue создаёт `manage / repo-new`:
`core/scripts/repo_new.py` формирует первое задание агента с лейблом
`target:<alias>` в `fah-core` (`_first_issue`, `repo_new.py:703`;
шаг `first_issue` в `plan_repo_bootstrap`, `repo_new.py:1083`). Служебные
листья (`template=leaf`: хроника, будущие интеграции) — не target'ы: у них
первое issue не создаётся вовсе (`_leaf_plan`, определение `repo_new.py:908`;
вызов/ветка `template=leaf` — `repo_new.py:1013-1019`).

`requirements_source()` (`work/scripts/test_user.py:3180`) выбирает источник
требований для ревью:

1. если передан `--spec-repo` и в нём читается `SPEC.md` (из ветки
   `--spec-branch`, по умолчанию `main`) **и учредительное issue закрыто** —
   **надзор идёт от `SPEC.md`**;
2. иначе — от изначального issue: берётся title + body, из которого вырезан
   служебный блок `harness-summary` (`strip_run_summary` в `work/scripts/issue_summary.py:24`).

В логе прогона это видно строкой:

```
[test-user] requirements source: SPEC.md из <owner>/<repo>@main (надзор после done)
[test-user] requirements source: issue <owner>/fah-core#13
```

То есть «надзор от спецификации» включается только **после** того, как
`SPEC.md` попал в базовую ветку target-репо (merged PR). До этого источник —
issue.

### 1. Вердикт `done`

Ревьюер (`VERDICTS`, `work/scripts/test_user.py:74`) возвращает `done |
continue | new_tasks`. Полный вердикт публикуется комментарием в issue с
маркером `<!-- harness-test-user v1 -->` (`VERDICT_COMMENT_MARKER`,
`test_user.py:1719`); повтор того же текста не дублируется
(`verdict_comment_exists`, `test_user.py:1877`).

### 2. Снимок требований (`SPEC.md`)

`render_spec()` (`test_user.py:2124`) собирает файл:

- заголовок `# SPEC: требования проекта` + преамбула («автоснимок из
  изначального ишью на момент вердикта done; расхождение = новое ишью;
  требования здесь не редактируются руками агента»);
- секция `## Изначальное требование (<title issue>)` — body issue без
  `harness-summary`, обрезанный до 20000 символов;
- секция `## Подтверждённо работает (на момент done)` — список `good` из
  вердикта (если непустой).

### 3. PR в target-репо

`create_spec_pr()` (`test_user.py:2149`) — самая тонкая часть:

| Правило | Зачем (живой опыт) |
|---|---|
| ветка стабильная `harness/spec-<исходное issue>` | повторный вердикт обновляет ту же ветку, а не плодит PR |
| если `SPEC.md` на base уже совпадает — PR не создаётся (`skipped`) | дубль PR на каждый `done` |
| при 422 (ветка есть) ветка **пересобирается от актуального base** (force-update ref) | иначе PR конфликтует с main и снимок теряется (живой случай `harness-sandbox#15`) |
| обновление файла идёт с `sha` текущего блоба | без `sha` GitHub отвечает 422 «sha can't be empty» |
| если для ветки уже есть открытый PR — второй не создаётся (`updated`) | одна ветка — один PR |

Итог возвращается как dict: `branch`, `commit`, `pr`, `updated`, `skipped`
(и `reason` только у `skipped`).

**Токен для этого шага — `TARGET_TOKEN`** (`test-user.yml:133-143`, шаг
`Target token (SPEC PR при done)` с условием `if: spec_repo != ''`): App-токен с
`contents: write` + `pull_requests: write` **только на target-репо**. Он нужен
при **заданном `spec_repo`** (не только «при done»). Если `TARGET_TOKEN` пуст,
скрипт пишет в stderr
`warning: done verdict but TARGET_TOKEN missing, spec skipped` и снимок не
делает (`test_user.py:4117`).

### 4. Merge

Авто-merge включается флагом `--merge-spec` (`test-user.yml:37-41`; в
`core / daily` передаётся **всегда** `"true"`, `core/.github/workflows/daily.yml:337-395`).

Цепочка:

1. `dispatch_spec_merge()` (`test_user.py:3020`) шлёт
   `POST /repos/<owner>/fah-manage-settings/actions/workflows/spec-merge.yml/dispatches`
   с `repo`, `pr` и обязательным `head_sha` (exact head PR, 40 lowercase hex:
   `spec-merge` сверяет его до и после rebase; fah-work#195). Ответ
   асинхронный: «запрос принят», не «слито».
   Токен — `MANAGE_TOKEN`: App-токен с `actions: write` **только на
   `fah-manage-settings`** (`test-user.yml:148-157`, шаг `Manage token (merge
   SPEC PR)`). Без него в issue уходит
   «merge не выполнен — нет MANAGE_TOKEN (actions:write на fah-manage-settings)»
   (`test_user.py:4086-4087`).
2. `manage / spec-merge` запускает `fah-manage-settings/scripts/spec_merge.py`:
   - **guard**: PR должен менять ровно один файл из `allowed_files` (по
     умолчанию `SPEC.md`); пустой PR или лишний файл → merge запрещён
     (`spec_merge.py:49-62`);
   - merge делает Admin App (`Administration: write`, обход branch protection
     разрешён только для data-файла);
   - при конфликте с main — **один** rebase-retry (`update-branch`), guard
     перепроверяется после rebase (`spec_merge.py:171-199`);
   - если конфликт остался и автор PR — бот, PR закрывается как устаревший и
     получает комментарий (`spec_merge.py:267-281`).
3. `wait_pr_merged()` (`test_user.py:3050`) опрашивает состояние PR каждые 10 с
   максимум 240 с: ждёт `merged` или `closed`; при таймауте возвращает
   `timeout: True`, PR остаётся открытым — мержит человек.

### 5. Комментарий в issue (что именно «надзор идёт от SPEC»)

`render_spec_merge_note()` (`test_user.py:3125`) публикует в issue честный
статус:

| Ситуация | Заголовок комментария | Итоговая строка |
|---|---|---|
| PR слит | `## SPEC: снимок требований передан в проект` | «Дальше надзор живого проекта идёт от этого SPEC.md (расхождение с ним = новое ишью)» |
| `SPEC.md` уже совпадал, PR не создавался | то же «передан в проект» + строка «SPEC уже совпадает — PR не нужен» | то же |
| PR закрыт без merge / ошибка merge / merge не подтверждён | `## SPEC: снимок требований в проект не попал» | «Новый снимок в проекте пока не появился: надзор продолжает идти от прежнего SPEC.md (или изначального ишью)» |

Состояния в теле: «слит автоматически ✅», «merge не выполнен — <причина>»,
«PR закрыт без merge ❌», «запрос на merge отправлен (Admin App), результат не
подтверждён», «merge не запрашивался».

### 6. Что дальше: надзор от спецификации

Следующий прогон `work / test-user` по этому проекту читает `SPEC.md` из
base-ветки target-репо (`requirements_source`, шаг 0) **только после закрытия
учредительного issue** (`done`) — merge SPEC-PR сам по себе надзор не
переключает.

Если расхождение найдено, тест-юзер создаёт **новую** задачу
(`harness:backlog` + `target:<alias>` + саб-ишью родителя,
`queued_task_labels`, `test_user.py:2297`; создание задачи —
`create_task_issue`, `test_user.py:3798`), а не правит `SPEC.md`. Родитель
при этом переоткрывается, если он был закрыт (`reopen_parent_for_child`,
`test_user.py:3080`).

## Что видно человеку

**В issue (учредительном, например `fah-core#13`):**

- комментарий с полным вердиктом тест-юзера (маркер
  `<!-- harness-test-user v1 -->`);
- комментарий «## SPEC: снимок требований передан в проект» / «…в проект не
  попал» с номером PR, состоянием и веткой `harness/spec-N`;
- комментарий «## Родитель переоткрыт» — если появилась доработка;
- в самом target-репо — PR `spec: requirements snapshot (issue #N)` и файл
  `SPEC.md` на base.

**В дневнике `fah-core#15`:**

- секция «Тестирующий юзер» дневного дайджеста (`render_digest`,
  `core/scripts/daily.py:1575-1595`) — читается по маркеру
  `<!-- test-user:verdict -->` (`TEST_USER_MARKER`, `daily.py:119`; разбор —
  `parse_test_user_fields`, `daily.py:394`; сбор — `collect_test_user_verdicts`,
  `daily.py:422`); в ней видно проект, вердикт, число расхождений, число новых
  задач и дату. **Состояния SPEC-PR в дайджесте нет** — оно видно только в issue;
- проектный отчёт P2.9 (`core/scripts/project_report.py`): «Итог:» по проекту,
  таблица слитых PR (PR → задача → merge sha) и цитата последнего вердикта.
  Номер задачи берётся из имени ветки PR: `harness/issue-N…` — кодовый PR,
  `harness/spec-N` — снимок SPEC (`BRANCH_ISSUE_RE`, `project_report.py:148`,
  регекс `core/tests/test_project_report.py`);
- отчёт публикуется в дневник, только если текст изменился
  (`--comment-if-changed`).

**В target-репо:** `SPEC.md` на базовой ветке + коммит
`spec: snapshot requirements from issue #N` + ветка `harness/spec-N`.

## Как проверить руками (5 минут)

1. Открыть issue проекта в `fah-core` → найти комментарий
   «## SPEC: снимок требований…». Запомнить номер PR и состояние.
2. Открыть target-репо → вкладка Pull requests → тот же PR: в diff только
   `SPEC.md` (иначе guard не дал бы его слить).
3. Проверить `SPEC.md` на base-ветке: есть заголовок
   `# SPEC: требования проекта`, секция «Изначальное требование», нет
   `harness-summary`.
4. Проверить лог последнего `work / test-user`: строка
   `[test-user] requirements source: SPEC.md из …` — надзор уже от спецификации.
5. Открыть `fah-core#15` → дневной дайджест → секция «Тестирующий юзер»:
   вердикт виден; рядом в проектном отчёте — PR `harness/spec-N` с merge sha.

## Если что-то пошло не так

| Симптом | Что произошло | Что делать |
|---|---|---|
| `warning: done verdict but TARGET_TOKEN missing, spec skipped` | у workflow не было прав на target-репо | проверить установку App на target-репо и права `contents/pull_requests: write` |
| «merge не выполнен — нет MANAGE_TOKEN (actions:write на fah-manage-settings)» | не задан доступ к workflow `manage / spec-merge` | тот же токен нужен App на `fah-manage-settings` с `actions: write` |
| Комментарий «PR закрыт без merge ❌» | конфликт с main, rebase-retry не помог | дождаться следующего вердикта `done`: снимок будет пересоздан (ветка пересобирается от base) |
| Комментарий «запрос на merge отправлен (Admin App), результат не подтверждён» | `wait_pr_merged` не дождался (таймаут 240 с) | открыть PR и проверить его состояние; если открыт — merge вручную (data-файл) |
| Комментарий «снимок требований в проект не попал» | снимок в проекте отсутствует | надзор идёт от прежнего `SPEC.md`/issue; нужен новый вердикт `done` |
| В логе `requirements source: issue …` вместо `SPEC.md из …` | `SPEC.md` не в base-ветке или учредительное issue ещё открыто | слейте SPEC-PR; надзор переключится после закрытия учредительного issue (`done`) |

Ручной merge SPEC-PR допустим: это data-файл (`SPEC.md`), не код.

## Расхождения план↔код (не чинить здесь — зафиксировать)

1. ~~**Живая проверка после аудита CV118 не выполнена.**~~ **Снято:**
   `CAPABILITIES.md` уже фиксирует CV118 как OK (живой прогон `work /
   lessons-extract` run `47855353663`, PR `harness-work#6` merged,
   `EXPERIENCE.md` в том же PR); CV129 и CV145 — тоже OK живыми прогонами.
2. **«Ишью закрывается» — не один шаг.** Комментарий в коде
   (`test_user.py:4070`, ныне «ишью закрывается оператором/пайплайном»):
   сам тест-юзер issue не закрывает, закрытие делает `core/publish` после
   merge (`core/publish/run.py:1175-1199`, лейбл `harness:done` и
   `close_issue`). Плановые формулировки «вердикт done → ишью закрыт»
   читаются как один переход.
3. **Ручной `work / test-user` без `merge_spec=true` оставит SPEC-PR
   висящим.** У workflow input `merge_spec` по умолчанию `false`
   (`test-user.yml:37-41`); `true` передаёт только `core / daily`. В планах
   это не отражено: «авто-merge SPEC PR — ручной шаг убран» звучит как
   безусловное свойство цикла.
4. **Переключение надзора на `SPEC.md` требует merge.** `requirements_source`
   читает `SPEC.md` из base-ветки, а не из ветки PR: «надзор от спецификации»
   формально включается только после merge. В плане это описано слитно
   («после `done` требования переезжают в `SPEC.md`»).
5. **Базовая ветка SPEC едет из манифеста.** `core / daily` передаёт
   `spec_branch` из `core/targets/<alias>.yml` (`branch:`), а не всегда
   `main`; ручной запуск без `--spec-branch` возьмёт `main`
   (`test-user.yml:27-31`). Для проекта на не-`main` это расхождение
   источников.
6. **Третий App (ревьюер).** `fah-manage-settings` использует `MANAGE_APP_ID`
   (Admin App, merger) и `REVIEWER_APP_ID` (App ревьюера; `REVIEWER_APP_ID !=
   MANAGE_APP_ID`); `fah-verify` выпускает токен по `REVIEWER_APP_ID` и
   сверяет его id с `EXPECTED_REVIEWER_APP_ID` (vars). Это отдельный App от
   `free-autonomy-harness-bot` — при выдаче прав легко перепутать.
7. ~~**Мелочь в коде:** `create_spec_pr()` принимает `token`, но не использует его.~~
   **Снято:** сигнатура больше не содержит `token`
   (`create_spec_pr(gh, *, target_repo, base_branch, spec_content, source_issue)`),
   аутентификация идёт через клиент `gh`.
8. **Дневник не показывает SPEC.** План P2.8/док-стек формулирует «ишью,
   дневник, SPEC.md» как три равных места чтения; фактически состояние
   SPEC-PR видно только в issue (в дневнике — только вердикт).
