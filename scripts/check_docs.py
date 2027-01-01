#!/usr/bin/env python3
"""Док-гигиена fah-docs: относительные ссылки в *.md, нумерация CVxx и обязательные гайды.

Что проверяется (и только это):

1. **Относительные ссылки во всех ``*.md`` репозитория**. Сканируются
   ``guides/``, ``architecture/``, ``operations/``, ``runbooks/``, корневые
   файлы и ``.github/**``; исключаются только служебные каталоги VCS,
   зависимостей и кэшей из ``SKIP_DIRS``. Ссылка резолвится относительно
   файла, в котором она стоит, и не может выходить за пределы репозитория.
   Якоря (``#...``) не проверяются; внешние ссылки (http(s), mailto, любой
   URI со схемой, protocol-relative ``//...``) не скачиваются. Берутся
   только inline-ссылки ``[текст](dest)`` / ``![alt](dest)``, в том числе
   с dest в угловых скобках (``<path with spaces>``) и с необязательным
   title после dest. Reference-style ссылки в репозитории не используются.

2. **Нумерация CVxx в ``guides/CAPABILITIES.md``**: строки таблицы
   (``| CVnn | ...``) вне fenced code должны образовывать непрерывную
   упорядоченную последовательность ``CV01..CVN``. ``CV00`` недопустим;
   пропуски, дубликаты и нарушение порядка сообщаются отдельно.

3. **Обязательные гайды** (``REQUIRED_GUIDES``): каждый из девяти гайдов —
   семь ``agent-guide-<repo>.md`` (core, work, verify, manage-settings,
   console, proxy, chronicle), ``security.md`` и ``spec-flow.md`` —
   обязан существовать как файл. Проверка fail-closed: отсутствие любого
   из них — ошибка, даже если на него не ведёт ни одна относительная
   ссылка (иначе удаление гайда молча проходило бы проверку ссылок).
   Это паритет со старым шагом ``Guides exist`` удалённого ``ci.yml``.

Повод (2026-12-08): в одном внутреннем Markdown-документе было 10 битых
относительных ссылок — они рассчитывались от корня репо, а не от файла-источника
(на GitHub 404). Этот скрипт — регрессия: битая ссылка, дыра в нумерации
или отсутствующий обязательный гайд роняют CI (шаг
``Docs links, CV numbering and required guides`` в
``.github/workflows/test.yml``).

CLI::

    python3 scripts/check_docs.py [--root PATH]

Код возврата: 0 — чисто, 1 — есть проблемы (список в stderr).
"""
from __future__ import annotations

import argparse
import errno
import os
import re
import stat
import sys
from collections import Counter
from pathlib import Path
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parents[1]

# Служебные каталоги, которые не сканируем: VCS, зависимости, кэши и
# виртуальные окружения. ``.github`` намеренно НЕ исключён: Markdown там —
# часть публичного репозитория и проверяется наравне с остальными файлами.
SKIP_DIRS = {
    ".git",
    "node_modules",
    "__pycache__",
    ".pytest_cache",
    ".venv",
    "venv",
    "dist",
    "build",
    "coverage",
}

# Inline-ссылка: опциональный '!' (картинка), [текст](dest).
# dest — либо в <угловых скобках>, либо «голый» токен без пробела; после dest
# допустим необязательный title ("..." / '...'), который отбрасывается.
LINK_RE = re.compile(
    r"!?\[[^\]\n]*\]\(\s*(?:<([^>]+)>|([^)\s]+))(?:\s+[^)]*)?\)"
)

# URI со схемой: scheme:... — внешняя ссылка, не проверяем.
SCHEME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]*:")

# Строка таблицы возможностей: | CV01 | ... |
CV_ROW_RE = re.compile(r"^\|\s*CV(\d+)\s*\|")

# Открывающий/закрывающий fenced code block. Для backtick-маркера info-string
# не может содержать backtick, но для проверки CV-строк это несущественно.
FENCE_RE = re.compile(r"^[ \t]{0,3}(`{3,}|~{3,})(.*)$")

CAPABILITIES_REL = Path("guides") / "CAPABILITIES.md"

# Предел размера Markdown-файла, читаемого проверкой (1 MiB, как max_bytes у
# прочих сканеров семейства: fah-shell extract_lesson.MAX_JSON_FILE_BYTES /
# fah-core gitleaks_scan.MAX_META_BYTES). Файл больше предела не читается
# целиком: читаем limit + 1 байт и сообщаем проблему в общем списке.
MAX_MARKDOWN_BYTES = 1024 * 1024

# Обязательные гайды: паритет со старым шагом ``Guides exist`` удалённого
# ``ci.yml``. Каждый обязан существовать как файл; отсутствие любого —
# fail-closed ошибка в check_required_guides, независимо от ссылок на него.
REQUIRED_GUIDES: tuple[Path, ...] = (
    Path("guides") / "agent-guide-core.md",
    Path("guides") / "agent-guide-work.md",
    Path("guides") / "agent-guide-verify.md",
    Path("guides") / "agent-guide-manage-settings.md",
    Path("guides") / "agent-guide-console.md",
    Path("guides") / "agent-guide-proxy.md",
    Path("guides") / "agent-guide-chronicle.md",
    Path("guides") / "security.md",
    Path("guides") / "spec-flow.md",
)


def iter_markdown_files(root: Path) -> list[Path]:
    """Все *.md под root, кроме явных служебных каталогов.

    Детерминированный порядок. Скрытые каталоги в целом сканируются; в
    частности, Markdown в ``.github`` не пропускается.
    """
    found: list[Path] = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS)
        for name in filenames:
            if name.lower().endswith(".md"):
                found.append(Path(dirpath) / name)
    return sorted(found)


def extract_links(text: str) -> list[tuple[int, str]]:
    """(номер строки, dest) для каждой inline-ссылки в тексте."""
    links: list[tuple[int, str]] = []
    for match in LINK_RE.finditer(text):
        dest = match.group(1) if match.group(1) is not None else match.group(2)
        line = text.count("\n", 0, match.start()) + 1
        links.append((line, dest.strip()))
    return links


def iter_unfenced_lines(text: str) -> list[tuple[int, str]]:
    """Строки вне fenced code blocks как ``(номер строки, текст)``.

    Номер исходной строки сохраняется, чтобы ошибки CV можно было искать в
    исходном файле. Незакрытый fence считается закрытым в конце файла.
    """
    result: list[tuple[int, str]] = []
    fence_char: str | None = None
    fence_length = 0

    for line_number, raw_line in enumerate(text.splitlines(), start=1):
        line = raw_line.rstrip("\r\n")
        match = FENCE_RE.match(line)
        if fence_char is None:
            if match is not None:
                marker = match.group(1)
                fence_char = marker[0]
                fence_length = len(marker)
                continue
            result.append((line_number, line))
            continue

        if (
            match is not None
            and match.group(1)[0] == fence_char
            and len(match.group(1)) >= fence_length
            and not match.group(2).strip()
        ):
            fence_char = None
            fence_length = 0

    return result


def _split_fragment(dest: str) -> str:
    """Отбросить #якорь (якоря не проверяем)."""
    return dest.split("#", 1)[0]


def is_external(dest: str) -> bool:
    """http(s), mailto, любая схема, protocol-relative — внешние, не качаем."""
    return bool(SCHEME_RE.match(dest)) or dest.startswith("//")


def _rel_to_root(root: Path, path: Path) -> Path:
    """Путь для сообщений: относительно root, если это возможно."""
    try:
        return path.relative_to(root)
    except ValueError:
        return path


def _has_symlink_component(root: Path, path: Path) -> bool:
    """True, если path или любой его промежуточный каталог под root — симлинк."""
    try:
        rel = path.relative_to(root)
    except ValueError:
        return path.is_symlink()
    current = root
    for part in rel.parts:
        current = current / part
        if current.is_symlink():
            return True
    return False


def _rel_for_report(raw_root: Path, resolved_root: Path, path: Path) -> Path:
    try:
        return path.relative_to(raw_root)
    except ValueError:
        return _rel_to_root(resolved_root, path)


def _read_bounded_text(path: Path) -> tuple[str | None, str | None]:
    """Прочитать UTF-8-текст обычного файла не больше MAX_MARKDOWN_BYTES.

    Не следует за симлинками (O_NOFOLLOW) и не блокируется на FIFO/устройствах
    (O_NONBLOCK + fstat/S_ISREG). Читает максимум MAX_MARKDOWN_BYTES + 1 байт.
    Возвращает ``(text, None)`` или ``(None, reason)``.
    """
    flags = os.O_RDONLY
    if hasattr(os, "O_NOFOLLOW"):
        flags |= os.O_NOFOLLOW
    if hasattr(os, "O_NONBLOCK"):
        flags |= os.O_NONBLOCK

    try:
        fd = os.open(path, flags)
    except OSError as exc:
        if exc.errno == errno.ELOOP:
            return None, "symlink not followed"
        return None, f"cannot open file: {exc.strerror or exc}"

    try:
        st = os.fstat(fd)
        if stat.S_ISLNK(st.st_mode):
            return None, "symlink not followed"
        if not stat.S_ISREG(st.st_mode):
            return None, "not a regular file"

        chunks: list[bytes] = []
        remaining = MAX_MARKDOWN_BYTES + 1
        while remaining > 0:
            chunk = os.read(fd, remaining)
            if not chunk:
                break
            chunks.append(chunk)
            remaining -= len(chunk)
        data = b"".join(chunks)
    except OSError as exc:
        return None, f"cannot read file: {exc.strerror or exc}"
    finally:
        os.close(fd)

    if len(data) > MAX_MARKDOWN_BYTES:
        return None, f"file too large (> {MAX_MARKDOWN_BYTES} bytes)"

    try:
        return data.decode("utf-8"), None
    except UnicodeDecodeError as exc:
        return None, f"invalid UTF-8: {exc.reason}"


def check_links(root: Path, md_path: Path) -> list[str]:
    """Битые относительные ссылки одного файла. Пути в сообщениях — от root."""
    problems: list[str] = []
    raw_root = root
    root = root.resolve()
    # Симлинк из дерева репозитория не разворачиваем (не читаем цель вне
    # или внутри дерева) — это проблема в общем формате, а не исключение.
    if _has_symlink_component(raw_root, md_path) or md_path.is_symlink():
        rel = _rel_for_report(raw_root, root, md_path)
        return [f"{rel}: symlink not followed"]
    md_path = md_path.resolve()
    rel = _rel_to_root(root, md_path)
    text, error = _read_bounded_text(md_path)
    if error is not None:
        return [f"{rel}: {error}"]
    assert text is not None
    for line, dest in extract_links(text):
        if is_external(dest):
            continue
        target = _split_fragment(dest).strip()
        if not target:
            continue  # чистая #якорь
        target = _percent_decode(target)
        try:
            resolved = (md_path.parent / target).resolve()
        except (OSError, ValueError) as exc:
            problems.append(
                f"{rel}:{line}: некорректный путь ссылки: {dest} ({exc})"
            )
            continue
        try:
            resolved.relative_to(root)
        except ValueError:
            problems.append(
                f"{rel}:{line}: ссылка выходит за пределы репозитория: {dest}"
            )
            continue
        try:
            exists = resolved.exists()
        except OSError as exc:
            problems.append(
                f"{rel}:{line}: ошибка проверки ссылки: {dest} ({exc.strerror or exc})"
            )
            continue
        if not exists:
            problems.append(f"{rel}:{line}: битая ссылка: {dest}")
    return problems


def _percent_decode(target: str) -> str:
    """%XX-декодирование путей (%20 и т.п.) без декодирования %-непоследовательностей."""
    try:
        return unquote(target, errors="strict")
    except Exception:  # noqa: BLE001 — битый escape не должен ронять проверку
        return target


def check_required_guides(root: Path) -> list[str]:
    """Fail-closed: каждый обязательный гайд существует как обычный файл.

    Отсутствие, удаление, симлинк или подмена каталогом/FIFO вместо обычного
    файла — ошибка с путём гайда в сообщении, независимо от того, есть ли
    на него ссылки.
    """
    problems: list[str] = []
    for rel in REQUIRED_GUIDES:
        path = root / rel
        if _has_symlink_component(root, path):
            problems.append(f"{rel.as_posix()}: symlink not followed")
            continue
        try:
            st = path.lstat()
        except OSError:
            problems.append(f"{rel.as_posix()}: обязательный гайд не найден")
            continue
        if not stat.S_ISREG(st.st_mode):
            problems.append(f"{rel.as_posix()}: обязательный гайд не найден")
    return problems


def check_capabilities(root: Path) -> list[str]:
    """Нумерация CVxx: непрерывная упорядоченная последовательность с CV01."""
    problems: list[str] = []
    path = root / CAPABILITIES_REL
    if _has_symlink_component(root, path):
        return [f"{CAPABILITIES_REL}: symlink not followed"]
    try:
        st = path.lstat()
    except FileNotFoundError:
        return [f"{CAPABILITIES_REL}: файл не найден"]
    except OSError as exc:
        return [f"{CAPABILITIES_REL}: cannot stat file: {exc.strerror or exc}"]
    if not stat.S_ISREG(st.st_mode):
        if stat.S_ISDIR(st.st_mode):
            return [f"{CAPABILITIES_REL}: файл не найден"]
        return [f"{CAPABILITIES_REL}: not a regular file"]
    text, error = _read_bounded_text(path)
    if error is not None:
        return [f"{CAPABILITIES_REL}: {error}"]
    assert text is not None
    numbers: list[int] = []
    for _line_number, line in iter_unfenced_lines(text):
        match = CV_ROW_RE.match(line)
        if match is not None:
            numbers.append(int(match.group(1)))

    if not numbers:
        return [
            f"{CAPABILITIES_REL}: не найдено ни одной строки таблицы CVxx "
            "вне fenced code"
        ]

    for invalid in sorted(n for n in set(numbers) if n == 0):
        problems.append(
            f"{CAPABILITIES_REL}: недопустимый CV{invalid:02d} "
            "(нумерация начинается с CV01)"
        )

    valid_numbers = [number for number in numbers if number > 0]
    if valid_numbers:
        counts = Counter(valid_numbers)
        top = max(valid_numbers)
        present = set(valid_numbers)
        for number in range(1, top + 1):
            if number not in present:
                problems.append(
                    f"{CAPABILITIES_REL}: отсутствует CV{number:02d} "
                    "(нумерация должна быть непрерывной с CV01)"
                )
        duplicates = sorted(number for number, count in counts.items() if count > 1)
        for number in duplicates:
            problems.append(
                f"{CAPABILITIES_REL}: дубликат CV{number:02d} "
                f"({counts[number]} шт.)"
            )
        if valid_numbers != list(range(1, top + 1)):
            problems.append(
                f"{CAPABILITIES_REL}: нарушен порядок CVxx "
                f"(ожидается CV01..CV{top:02d} без пропусков)"
            )

    return problems


def check(root: Path) -> list[str]:
    """Все проверки. Список проблем; пустой — значит чисто."""
    root = root.resolve()
    problems: list[str] = []
    md_files = iter_markdown_files(root)
    for md_path in md_files:
        problems.extend(check_links(root, md_path))
    problems.extend(check_capabilities(root))
    problems.extend(check_required_guides(root))
    return problems


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--root",
        type=Path,
        default=ROOT,
        help="корень репозитория (по умолчанию — репозиторий этого скрипта)",
    )
    args = parser.parse_args(argv)
    root = args.root.resolve()
    if not root.is_dir():
        parser.error(f"--root не каталог: {root}")
    problems = check(root)
    if problems:
        for problem in problems:
            print(f"error: {problem}", file=sys.stderr)
        print(f"docs check failed: {len(problems)} проблем(а)", file=sys.stderr)
        return 1
    md_count = len(iter_markdown_files(root))
    print(
        f"docs ok: {md_count} md-файлов, ссылки, нумерация CVxx "
        "и обязательные гайды в порядке"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
