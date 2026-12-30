# Security

## Модель прав

- GitHub App `free-autonomy-harness-bot`, не PAT. Токены downscope по job через
  `actions/create-github-app-token`.
- Второй App — Admin App `free-autonomy-harness-settings` (branch
  protection/Pages/создание репо и доверенные merge'и `manage / *`), третий —
  отдельный App ревьюера (`REVIEWER_APP_ID` в `fah-verify`, сверяется с
  `EXPECTED_REVIEWER_APP_ID`; `REVIEWER_APP_ID != MANAGE_APP_ID`, fallback на
  `APP_ID` запрещён). Файл-источник прав Admin App —
  `fah-manage-settings/bootstrap/app-manifest.yml`.
- `work/agent`: `contents:read`; контейнер не получает GitHub-токен.
- `work/notify`: dispatch `core/publish` + kick `core/dispatch` + `harness-event` в `fah-connection`.
- `core/publish`: единственный write/merge (обычный publish), доверенные
  kernel/manual-dev merge'и — через `manage / *` (Admin App).
- Branch protection: PR + `harness/verify` + `external/verify` + родной CI + squash,
  direct push запрещён. Внешний проверяющий живёт в отдельном `fah-verify`.
- App permissions:
  - `free-autonomy-harness-bot`: Contents RW, PR RW, Issues RW, Statuses RW,
    Checks RW, Actions RW, Secrets RW, Variables RW (переменные Actions
    `HARNESS_*` идут под отдельным правом `Variables`, не под `Actions` и не
    под `Secrets`), Workflows RW (для kernel PR), Metadata R.
  - Admin App `free-autonomy-harness-settings` (`bootstrap/app-manifest.yml`):
    `administration`, `contents`, `issues`, `pages`, `variables`, `workflows` —
    write; `pull_requests` — write; `actions` — write; `checks: read`,
    `statuses: read`, `metadata: read`; секреты в манифесте отсутствуют
    (значения — только в GitHub Secrets/UI).

## Кто может запускать агента

`core / dispatch` и `manage / settings` берут в работу только issue в
`fah-core` с лейблом `harness:task`, созданные `OWNER`, `MEMBER`,
`COLLABORATOR` или `CONTRIBUTOR` (то есть у кого уже были принятые коммиты).
Отдельно допускаются только явно перечисленные боты harness
(`TRUSTED_BOT_AUTHORS` + `HARNESS_TRUSTED_BOTS`): тест-юзер и Manage App
создают задачи со своими installation-токенами и имеют `author_association=NONE`.
Чужие issue с этим лейблом отклоняются: queue-label снимается,
ставится `harness:failed` и пишется комментарий. Шаблон issue не вешает
`harness:task` автоматически; доверенному автору стартовый `harness:task`
(доверенному боту — `harness:backlog`) выдаёт intake в `core / dispatch`
(`scripts/intake_untriaged.py` / `intake_targeted_issues`), чужим — отказ.
Команды `/harness …` в issue_comment дополнительно требуют ту же доверенную
`author_association` комментария и не выполняются для PR. Bot/Bot-login (включая
собственные progress/state comments) игнорируются на уровне workflow и parser,
поэтому автоматический комментарий не запускает новый dispatch. Retry через task
или `/harness retry` снимает failed, но не обходит active/blocked/done.

## Патч

- Одноразовый clone target на base SHA.
- Рабочее дерево копируется без `.git`; hooks/external diff не участвуют.
- `git add -A; git diff --cached --binary`.
- Guard:
  - deny `.env`, `.env.*`, `*.pem`, `*.key`, `id_*`; шаблоны
    `.env.example`/`.env.sample`/`.env.template` разрешены (без реальных
    значений — их всё равно проверяют pattern-ы и gitleaks);
  - deny `.github/workflows/**` в target (в core — kernel approval);
  - deny сгенерированных каталогов: `node_modules/`, `dist/`, `build/`,
    `coverage/`, `.next/`, `.turbo/`, `*.map`; они же исключаются из патча
    на стороне worker (rsync);
  - deny клиентских секретов в добавленных строках: `import.meta.env.*KEY`,
    `VITE_*_KEY/TOKEN/SECRET`, `process.env.*KEY` и т.п.;
  - tests/deps только с `allow-tests`/`allow-deps` (tests в core разрешены);
    для target'ов `allow-deps`/`allow-tests`/`allow-assets` приходят из
    `auto_labels` манифеста (например `fain` — `allow-assets`/`allow-tests`,
    `console` — `allow-deps`/`allow-tests`) и не требуют ручного лейбла
    (лимиты и скан секретов сохраняются).
    Отказ только из-за нехватки этих лейблов — мягкий: issue получает
    `harness:needs-labels` и комментарий с `run_id` для повтора publish,
    счётчик ошибок и `HARNESS_PAUSED` не трогаются;
  - symlinks, submodules, binary, файлы > 1 МБ; исключение — `assets/*.png/jpg/jpeg/webp/gif`
    с лейблом `allow-assets` и лимитом 1 МБ;
  - max 300 файлов / 2 МБ патча / 20k строк;
  - gitleaks только по добавленным строкам staged diff (`--pipe`, v8.30.1 в publish/verify-pr workflows);
- gitleaks в `work/agent` (скан патча агента относительно base: добавленные строки через `gitleaks stdin` и изменённые бинарные файлы через `gitleaks dir`, до upload артефакта);
  - kernel paths core -> `requires_approval`: publish dispatch'ит независимый AI-review
    (`meta-review` в fah-verify) и `manage / kernel-merge` (`fah-manage-settings`) —
    merge только при зелёных гейтах (вердикт App ревьюера, `harness/verify` +
    `external/verify` + нативный `test`, kill switches
    `HARNESS_META_EDIT_PAUSE`/`HARNESS_PAUSED` выключены); immune-пути
    `manage-settings/`/`verify/` при `immune_review.enabled=true` (default) не
    отклоняются по пути, а требуют обязательной Harness²-панели и строки
    `Immune verdict: approve` в summary `meta-review` на exact head
    (fah-verify#96, fah-manage-settings#676); `immune_review.enabled=false`
    возвращает прежний hard ban. При недоступности контура — fallback на
    `harness:needs-approval`. Выключатель: `HARNESS_KERNEL_AUTO_MERGE=false`.

## Ключи моделей

- Ключи лежат в GitHub Secrets (org-level, selected: `fah-work`, `fah-verify`, `fah-core`).
- Wrapper передаёт в контейнер только ключ текущего маршрута через env-file
  mode 0600; файл удаляется после запуска.
- В логах ключи редактируются.
- **Egress allowlist**: контейнер запускается с `--cap-add=NET_ADMIN,NET_RAW`
  и кастомным entrypoint (`work/scripts/egress-allowlist.sh`), который
  настраивает iptables/ip6tables: default DROP OUTPUT (IPv4 и IPv6), разрешены
  только ESTABLISHED/RELATED, loopback, DNS (UDP/TCP 53), HTTP (80) и HTTPS (443)
  к API провайдеров и источникам легальных ассетов:
  - NVIDIA NIM: `integrate.api.nvidia.com` (nvidia-маршруты идут сюда);
  - `ALWAYS_ALLOWED`: `models.dev` (метаданные провайдеров),
    `registry.npmjs.org`, `pypi.org`, `files.pythonhosted.org`,
    `raw.githubusercontent.com`, `upload.wikimedia.org`,
    `images.unsplash.com` (легальные ассеты с лицензией, `allow-assets`);
  - при заданном `HERMES_BASE_URL` (freellmapi/прямой провайдер) разрешён
    ровно `host:port` из него (loopback-хосты allow-правила не добавляют;
    DNS уже разрешён).
- Ключи моделей: `agent.yml`/`run_chain.py` читают также `MISTRAL_API_KEY_1`
  (прямой провайдер `mistral`, endpoint `api.mistral.ai`) и `SUBQ_API_KEY`
  (прямой провайдер `subq`); ключ по-прежнему передаётся только в контейнер
  своего маршрута.

## Проверки

- Verify запускается в отдельной копии дерева, чтобы тесты не попали в патч.
- Команды verify берутся из `core/targets/<alias>.yml`; они же передаются агенту
  в prompt как «реальные проверки». Текстовый self-report агента ничего не
  подтверждает — харнес верит только exit code этих команд.
- Внешний `external / verify` применяет патч к `base_sha` из артефакта (не к head,
  где патч уже закоммичен), гонит `checks.yml` (корень `fah-verify`) и ставит статус на head PR.
- Post-merge verify идёт на main; ошибка -> revert PR.
- Per-issue failures: 2 ошибки в одной issue -> `harness:blocked` только у неё;
  глобальная pause — на 3-й ошибке той же issue. Ошибка одной задачи не
  блокирует соседнюю.
- Kernel PR по умолчанию проходят независимый AI-review и доверенный merger.
  Ручной approve/merge — только fallback, когда contour недоступен или
  выключен `HARNESS_KERNEL_AUTO_MERGE=false`; тогда issue получает
  `harness:needs-approval`.

## Итерации

- Последний state-комментарий `<!-- harness-state v1 -->` — единственный источник
  плана для следующего прогона. Publish публикует его и при `finished=true`.
- `finished: true` при незавершённом `next` — противоречие, которое больше не
  должно попадать в патч незамеченным: промпт явно запрещает так писать.
- Жёсткого лимита «7 итераций» больше нет: продолжение — `harness:continue`,
  декомпозиция — саб-ишью. Запасной технический предохранитель
  `HARNESS_MAX_CONTINUES_PER_ISSUE` не является продуктовым лимитом задачи.

## TODO

- [x] gitleaks в `work/agent` (скан патча агента относительно base).
- [x] egress allowlist для контейнера (iptables в entrypoint).
- [ ] phase 3: подпись/аттестация артефактов, если понадобится.
