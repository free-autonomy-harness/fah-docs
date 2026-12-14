# fah-docs

Target-репозиторий harness; задачи и надзор — в `fah-core` (target:fah-docs).

Публичная документация Free Autonomy Harness: руководства агентов по репозиториям,
архитектура, ежедневные операции и операторский runbook. Исходные репозитории
(`fah-core`, `fah-work`, `fah-verify`, `fah-manage-settings`) — см. их README.

## Разделы

| Путь | Что внутри |
|---|---|
| [`architecture/`](architecture/) | `architecture.md` — архитектура харнеса |
| [`operations/`](operations/) | `operations.md` — ежедневные операции, инциденты, переменные состояния |
| [`runbooks/`](runbooks/) | `operator-runbook.md` — руководство оператора (ручные шаги, «краны», секреты) |
| [`guides/`](guides/) | `bootstrap.md`, `security.md`, `spec-flow.md`, `CAPABILITIES.md` (append-only реестр возможностей), `agent-guide-<repo>.md` — per-repo справочники агента: `agent-guide-core.md`, `agent-guide-work.md`, `agent-guide-verify.md`, `agent-guide-manage-settings.md` |

## Проверка

```bash
python -m unittest discover -s tests -v
python scripts/check_docs.py
```

`check_docs.py` проверяет относительные ссылки во всех Markdown-файлах
(включая `.github/**`, кроме служебных каталогов VCS/зависимостей/кэшей):
ссылка должна существовать внутри репозитория и не может выходить за его
корень. Скрипт также проверяет, что CVxx в реестре возможностей идут
непрерывно и упорядоченно от `CV01`; строки внутри fenced code игнорируются.
Реестр по умолчанию ищется в `guides/CAPABILITIES.md` (layout fah-docs),
затем в `docs/CAPABILITIES.md` (layout core); путь можно задать явно —
`python scripts/check_docs.py --capabilities-path docs/CAPABILITIES.md`
(относительный путь трактуется от корня репозитория и не может выходить
за его пределы).
Те же команды выполняет native `test` workflow на PR и в `main`; сетевые
вызовы и секреты не нужны.
