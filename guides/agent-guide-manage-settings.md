# Справочник агента: fah-manage-settings

Компактный рабочий справочник для агента/субагента, работающего с настройками
GitHub `fah-manage-settings` (декларативная настройка организации:
защита веток, Pages, создание репозиториев, самопроверка прав Admin App).
Это **не writer кода** — только настройки GitHub через API.

## Где что лежит

| Путь | Назначение |
|---|---|
| `settings.yml` | источник истины для `manage / settings`: защита веток, discovery, targets, Pages |
| `bootstrap/app-manifest.yml` | файл-источник прав Admin App `free-autonomy-harness-settings` |
| `bootstrap/manifest_url.py` | одноразовая ссылка создания App по манифесту |
| `scripts/apply.py` | применяет `settings.yml`: защита веток, ветки задач, Pages |
| `scripts/app_permissions.py` | самопроверка фактических прав App по манифесту |
| `scripts/repo_bootstrap.py` | CLI создания/удаления репозиториев (`manage / repo-new`) |
| `scripts/spec_merge.py` | доверенный merge SPEC PR (data-файл) |
| `scripts/harness_edit_merge.py` | доверенный merge meta-edit PR (правка базового харнеса) |
| `scripts/gh.py` | минимальный REST-клиент GitHub (только stdlib) |
| `.github/workflows/manage.yml` | `manage / settings`: cron `*/30 * * * *` + `workflow_dispatch` |
| `.github/workflows/app-permissions.yml` | `manage / app-permissions`: cron `17 5 * * *` + ручной |
| `.github/workflows/repo-new.yml` | `manage / repo-new`: только `workflow_dispatch` |
| `.github/workflows/spec-merge.yml` | `manage / spec-merge`: только `workflow_dispatch` |
| `.github/workflows/harness-edit-merge.yml` | `manage / harness-edit-merge`: только `workflow_dispatch` |
| `.github/workflows/manual-dev-merge.yml` | `manage / manual-dev-merge`: доверенный merge каналов из `manual-dev-channels.yml` (`workflow_dispatch` с `channel_id`, `expected_head_sha`, `lane`) |
| `.github/workflows/merge-train.yml` | `manage / merge-train`: очередь по полосам (lane); триггеры `workflow_run` (`manual-dev-merge`/`ci`), `repository_dispatch` `producer-complete`, `schedule` `*/15`, ручной запуск (`dry_run=true` по умолчанию) |
| `.github/workflows/auto-channel.yml` | `manage / auto-channel`: по завершении `merge-train` применяет policy-драфты (`HARNESS_AUTO_CHANNELS=1`, default off): `channel_gen add` → strict gate → policy-PR → `channel_gen self`; lifecycle открытых auto-channel PR |
| `.github/workflows/channel-cleanup.yml` | `manage / channel-cleanup`: cleanup мёртвых каналов (schedule `43 3 * * *` + ручной `dry_run=true` по умолчанию) → policy-PR |
| `.github/workflows/config-sync.yml` | `manage / config-sync`: разнос канонической identity-карты (A-39) из `fah.config.yml` в остальные репо (push в `fah.config.yml` + ручной `dry_run=true`) |
| `scripts/merge_train.py` | планировщик `manage / merge-train` (полосы, `HARNESS_MERGER_LANE_CONCURRENCY`, retries, auto-channel proposals) |
| `scripts/auto_channel.py` | `extract` / `apply` / `apply-all` / `lifecycle` policy-драфтов auto-channel |
| `scripts/channel_gen.py` | генератор/аудитор manual-dev каналов: `scan`, `check`, `add`, `cleanup`, `self` (по умолчанию dry-run, `--write` применяет) |
| `scripts/channel_cleanup.py` | cleanup каналов (policy-PR, без merge/dispatch) |
| `scripts/config_sync.py` | `apply-all` / `check-all` identity-карты + `REPO_ANCHOR`-пины |
| `scripts/decision_model.py`, `scripts/snap_priority.py`, `scripts/review_stream_dispatch.py`, `scripts/fah_config.py` | decision-слой (NVIDIA Nemotron), Snap-приоритет merge-train (`HARNESS_SNAP_DECISIONS` kill switch), выбор потока meta-review по lease, identity-лоадер `canonical_repo()` |
| `manual-dev-channels.yml`, `fah.config.yml` | policy-файлы: frozen manual-dev каналы и identity/лимиты; **правятся только A/policy-PR, не агентом** |
| `tests/` | юнит-тесты без сети |

## Роли

- `fah-work` — единственный, кто пишет код (модель в контейнере, патч артефактом).
- `fah-core` — выбирает задачу, запускает `fah-work`, проверяет патч, создаёт и
  мержит PR.
- `fah-manage-settings` — меняет только настройки GitHub через API. Код не пишет.

## Что делает `manage / settings`

1. Применяет branch protection из `settings.yml` (идемпотентно). 403 на чтение
   защиты в приватном репо бесплатной org не роняет прогон — репозиторий
   пропускается с записью `protection skipped`.
2. Для каждой открытой `harness:task` создаёт в целевом репо ветку
   `harness/issue-<номер>` от default branch, если её нет.
3. Для закрытых задач с `harness:done` удаляет такую ветку.
4. При отсутствии открытых задач — `no harness:task issues in <task_repo>; nothing to do`, exit 0.
5. Синхронизирует Pages `build_type: workflow` для репозиториев с `pages.enabled`.

Запуск: `workflow_dispatch` или по cron каждые 30 минут. Перед применением
прогоняются юнит-тесты.

## Права App — один файл

`bootstrap/app-manifest.yml` — файл-источник прав Admin App. Ожидаемые права:
`administration`, `contents`, `issues`, `pull_requests`, `actions`, `pages`,
`variables`, `workflows` — `write`; `checks`, `statuses`, `metadata` — `read`. Права
проверяются через `GET /app/installations` и практические пробы
(`app_permissions.py`). Права App меняются только в UI GitHub.

## Авто-каналы и policy (live main)

- `manage / merge-train` сам не мержит: находит готовые каналы и
  `workflow_dispatch`-ит `manual-dev-merge` (channel_id + exact
  `expected_head_sha` + lane). Все гейты (fresh meta-review, native checks,
  paths, pause, TOCTOU) остаются в `manual-dev-merge`.
- `HARNESS_AUTO_CHANNELS=1` (repo variable; отсутствие/мусор = off) включает
  proposal-режим: `merge-train` кладёт policy-драфт в artifact, `auto-channel`
  применяет его (`scripts/auto_channel.py` + `scripts/channel_gen.py`) и
  открывает policy-PR с self-каналом; PR идёт обычным гейтом (native CI +
  meta-review + trusted merger), без auto-merge.
- `manage / channel-cleanup` раз в сутки (и вручную) выключает каналы на
  merged/closed PR отдельным policy-PR; `manage / config-sync` разносит
  identity-карту (`owner`/`repos`/`repo_aliases`) из `fah.config.yml` в
  остальные репо PR-ами. Ни один из них не мержит и не диспатчит merger.
- Policy-файлы (`manual-dev-channels.yml`, `fah.config.yml`, guard-тест) —
  зона trusted merger/владельца; агент их не трогает.

## Доверенные merge

- `manage / spec-merge` — сливает только PR, меняющие ровно один data-файл
  `SPEC.md` (перепроверка после rebase). Konflikты — один rebase-retry.
- `manage / harness-edit-merge` — сливает PR мета-редактора в `fah-work` только
  при kill switch off + label `harness:meta-edit` + ровно один файл allow-list
  + `meta-review` = success на том же head SHA. Kill switch
  `HARNESS_META_EDIT_PAUSE=true` (в `fah-manage-settings` или целевом репо) —
  fail-closed.
- `manage / kernel-merge` — сливает kernel PR в `fah-core` при ВСЕХ гейтах:
  `meta-review` = success, `harness/verify` + `external/verify` +
  нативный `test` = success, kill switches выключены; immune-пути
  `manage-settings/`/`verify/` при `immune_review.enabled=true` (default) —
  только с `Immune verdict: approve` Harness²-панели на exact head (иначе
  deferral), при `enabled=false` — hard ban (fah-manage-settings#676,
  fah-verify#96).
  Actor-гейт: автоматический `repository_dispatch` — только от бота
  `free-autonomy-harness-bot`; ручной запуск — только от `HARNESS_OPERATOR`.

## Imмунитет

Пути `manage-settings/` и `verify/` — агент (`work / agent`) не может трогать.
Мутационные проверки подтверждают, что агент не получает доступа к
`fah-verify`/`fah-manage-settings`.

## Устаревшее (не использовать)

- Старые имена `harness-*` заменены на `fah-*` (CV156, применено 2026-12-14:
  в т.ч. `harness-core` → `fah-core`, `harness-work` → `fah-work`,
  `harness-console` → `fah-console`; старые имена редиректят); на GitHub уже
  `fah-manage-settings`.
- sandbox/lab удалены 2026-12-09 (манифесты архивные, `enabled: false`).
- Gemini заменён на одну `NVIDIA_API_KEY` (CV148).
- Ручной merge не norma: авто-merge контуром AI-review + trusted merger.

## Команды тестов (fah-manage-settings)

```bash
python3 -m py_compile scripts/gh.py scripts/apply.py scripts/app_permissions.py scripts/repo_bootstrap.py scripts/spec_merge.py scripts/harness_edit_merge.py bootstrap/manifest_url.py
python3 -m unittest discover -s tests
```
