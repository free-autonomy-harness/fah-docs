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
(`fah-core`, `fah-work`, `fah-verify`, `fah-manage-settings`) — см. их README.

## Разделы

| Путь | Что внутри |
|---|---|
| [`architecture/`](architecture/) | `architecture.md` — архитектура харнеса |
| [`operations/`](operations/) | `operations.md` — ежедневные операции, инциденты, переменные состояния |
| [`runbooks/`](runbooks/) | `operator-runbook.md` — руководство оператора (ручные шаги, «краны», секреты) |
| [`guides/`](guides/) | `bootstrap.md`, `security.md`, `spec-flow.md`, `CAPABILITIES.md` (append-only реестр возможностей), `agent-guide-<repo>.md` — per-repo справочники агента: [`agent-guide-core.md`](guides/agent-guide-core.md), [`agent-guide-work.md`](guides/agent-guide-work.md), [`agent-guide-verify.md`](guides/agent-guide-verify.md), [`agent-guide-manage-settings.md`](guides/agent-guide-manage-settings.md) |

## Гайды агентов

- [`guides/agent-guide-verify.md`](guides/agent-guide-verify.md) — рабочий
  справочник по внешнему проверяющему `fah-verify`: режимы проверки
  `site|app|python|bot`, запуск `verify-patch|verify-ref|verify-live`,
  маршрутизация Q2-ключа meta-review через `fah.config.yml` +
  `scripts/nvidia_key.py` и гейты `meta-review`/exact-SHA.

## Проверка

```bash
python -m unittest discover -s tests -v
python scripts/check_docs.py
```

`check_docs.py` проверяет относительные ссылки во всех Markdown-файлах
(включая `.github/**`, кроме служебных каталогов VCS/зависимостей/кэшей):
ссылка должна существовать внутри репозитория и не может выходить за его
корень. Скрипт также проверяет, что CVxx в `guides/CAPABILITIES.md` идут
непрерывно и упорядоченно от `CV01`; строки внутри fenced code игнорируются.
Он fail-closed проверяет существование обязательных гайдов
`guides/agent-guide-core.md`, `guides/agent-guide-work.md`,
`guides/agent-guide-verify.md`, `guides/agent-guide-manage-settings.md`,
`guides/security.md` и `guides/spec-flow.md` — отсутствие любого роняет
проверку, даже без ссылок на него.
Те же команды выполняет native `test` workflow на PR и в `main`; сетевые
вызовы и секреты не нужны.
