#!/usr/bin/env python3
"""Док-гигиена fah-docs: относительные ссылки в *.md и нумерация CVxx.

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

2. **Нумерация CVxx в реестре возможностей**: строки таблицы
   (``| CVnn | ...``) вне fenced code должны образовывать непрерывную
   упорядоченную последовательность ``CV01..CVN``. ``CV00`` недопустим;
   пропуски, дубликаты и нарушение порядка сообщаются отдельно.
   Реестр ищется по известным layout путям — сначала
   ``guides/CAPABILITIES.md`` (layout fah-docs, обратно совместимо),
   затем ``docs/CAPABILITIES.md`` (layout core) — либо по явному
   ``--capabilities-path``. Явный относительный путь понимается
   относительно ``--root``; в любом случае разрешённый путь обязан
   оставаться внутри репозитория (выход за корень, в том числе через
   ``..`` или симлинк, — ошибка, файл вне корня не читается).

Повод (2026-12-08): в одном внутреннем Markdown-документе было 10 битых
относительных ссылок — они рассчитывались от корня репо, а не от файла-источника
(на GitHub 404). Этот скрипт — регрессия: битая ссылка или дыра в нумерации
роняют CI (шаг ``Docs links and CV numbering`` в
``.github/workflows/test.yml``).

CLI::

    python3 scripts/check_docs.py [--root PATH] [--capabilities-path PATH]

Код возврата: 0 — чисто, 1 — есть проблемы (список в stderr).
"""
from __future__ import annotations

import argparse
import os
import re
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

# Исторический путь fah-docs; сохранён для обратной совместимости.
CAPABILITIES_REL = Path("guides") / "CAPABILITIES.md"

# Известные layout реестра возможностей в порядке приоритета: сначала
# fah-docs (``guides/``), затем core (``docs/``). Именно в этом порядке
# идёт автопоиск, когда явный путь не задан.
CAPABILITIES_CANDIDATES: tuple[Path, ...] = (
    CAPABILITIES_REL,
    Path("docs") / "CAPABILITIES.md",
)
# Алиас: то же множество известных путей под коротким именем.
CAPABILITIES_PATHS = CAPABILITIES_CANDIDATES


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


def check_links(root: Path, md_path: Path) -> list[str]:
    """Битые относительные ссылки одного файла. Пути в сообщениях — от root."""
    problems: list[str] = []
    root = root.resolve()
    md_path = md_path.resolve()
    try:
        rel = md_path.relative_to(root)
    except ValueError:
        rel = md_path
    text = md_path.read_text(encoding="utf-8")
    for line, dest in extract_links(text):
        if is_external(dest):
            continue
        target = _split_fragment(dest).strip()
        if not target:
            continue  # чистая #якорь
        target = _percent_decode(target)
        resolved = (md_path.parent / target).resolve()
        try:
            resolved.relative_to(root)
        except ValueError:
            problems.append(
                f"{rel}:{line}: ссылка выходит за пределы репозитория: {dest}"
            )
            continue
        if not resolved.exists():
            problems.append(f"{rel}:{line}: битая ссылка: {dest}")
    return problems


def _percent_decode(target: str) -> str:
    """%XX-декодирование путей (%20 и т.п.) без декодирования %-непоследовательностей."""
    try:
        return unquote(target, errors="strict")
    except Exception:  # noqa: BLE001 — битый escape не должен ронять проверку
        return target


def _contained_in_root(root: Path, path: Path) -> tuple[Path, Path] | None:
    """(разрешённый путь, путь относительно root) или None при выходе за root.

    ``Path.resolve()`` разворачивает ``..`` и симлинки, поэтому проверка
    ``relative_to(root)`` ловит и «../outside.md», и симлинк наружу.
    """
    resolved_root = root.resolve()
    resolved = path.resolve()
    try:
        rel = resolved.relative_to(resolved_root)
    except ValueError:
        return None
    return resolved, rel


def _select_capabilities(
    root: Path, capabilities_path: Path | str | None = None
) -> tuple[Path | None, Path | None, str | None]:
    """Выбрать файл реестра: ``(путь, rel_от_root, проблема)``.

    Ровно один из ``path``/``problem`` задан. Явный путь (относительный —
    от root, абсолютный — как есть) обязателен и не откатывается к
    автопоиску при отсутствии/выходе за root. Без явного пути первым
    существующим выбирается кандидат из ``CAPABILITIES_CANDIDATES``.
    """
    root = root.resolve()
    if capabilities_path is not None:
        explicit = Path(capabilities_path)
        candidate = explicit if explicit.is_absolute() else root / explicit
        contained = _contained_in_root(root, candidate)
        if contained is None:
            return None, None, (
                f"{explicit}: capabilities path выходит за пределы "
                "репозитория"
            )
        resolved, rel = contained
        if not resolved.is_file():
            return None, rel, f"{rel}: файл не найден"
        return resolved, rel, None

    for rel_candidate in CAPABILITIES_CANDIDATES:
        candidate = root / rel_candidate
        # exists() следует за симлинком; битый симлинк тоже считаем
        # заданным кандидатом, чтобы не маскировать его тихим fallback.
        if candidate.is_symlink() or candidate.exists():
            contained = _contained_in_root(root, candidate)
            if contained is None:
                return None, None, (
                    f"{rel_candidate}: capabilities path выходит за "
                    "пределы репозитория"
                )
            resolved, rel = contained
            if not resolved.is_file():
                return None, rel, f"{rel}: файл не найден"
            return resolved, rel, None

    tried = ", ".join(str(candidate) for candidate in CAPABILITIES_CANDIDATES)
    return None, None, f"CAPABILITIES.md: файл не найден (ожидался: {tried})"


def resolve_capabilities_path(
    root: Path, capabilities_path: Path | str | None = None
) -> Path | None:
    """Разрешённый абсолютный путь к реестру внутри root или None.

    None — файла нет либо выбранный путь выходит за пределы root
    (причину сообщает ``check_capabilities``).
    """
    path, _rel, _problem = _select_capabilities(root, capabilities_path)
    return path


# Алиас под более разговорным именем того же поиска.
find_capabilities_path = resolve_capabilities_path


def check_capabilities(
    root: Path, capabilities_path: Path | str | None = None
) -> list[str]:
    """Нумерация CVxx: непрерывная упорядоченная последовательность с CV01."""
    problems: list[str] = []
    path, capabilities_rel, problem = _select_capabilities(
        root.resolve(), capabilities_path
    )
    if problem is not None or path is None or capabilities_rel is None:
        assert problem is not None  # _select_capabilities задаёт ровно одно
        return [problem]
    text = path.read_text(encoding="utf-8")
    numbers: list[int] = []
    for _line_number, line in iter_unfenced_lines(text):
        match = CV_ROW_RE.match(line)
        if match is not None:
            numbers.append(int(match.group(1)))

    if not numbers:
        return [
            f"{capabilities_rel}: не найдено ни одной строки таблицы CVxx "
            "вне fenced code"
        ]

    for invalid in sorted(n for n in set(numbers) if n == 0):
        problems.append(
            f"{capabilities_rel}: недопустимый CV{invalid:02d} "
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
                    f"{capabilities_rel}: отсутствует CV{number:02d} "
                    "(нумерация должна быть непрерывной с CV01)"
                )
        duplicates = sorted(number for number, count in counts.items() if count > 1)
        for number in duplicates:
            problems.append(
                f"{capabilities_rel}: дубликат CV{number:02d} "
                f"({counts[number]} шт.)"
            )
        if valid_numbers != list(range(1, top + 1)):
            problems.append(
                f"{capabilities_rel}: нарушен порядок CVxx "
                f"(ожидается CV01..CV{top:02d} без пропусков)"
            )

    return problems


def check(root: Path, capabilities_path: Path | str | None = None) -> list[str]:
    """Все проверки. Список проблем; пустой — значит чисто."""
    root = root.resolve()
    problems: list[str] = []
    md_files = iter_markdown_files(root)
    for md_path in md_files:
        problems.extend(check_links(root, md_path))
    problems.extend(check_capabilities(root, capabilities_path))
    return problems


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--root",
        type=Path,
        default=ROOT,
        help="корень репозитория (по умолчанию — репозиторий этого скрипта)",
    )
    parser.add_argument(
        "--capabilities-path",
        "--capabilities_path",
        type=Path,
        default=None,
        help=(
            "явный путь к CAPABILITIES.md внутри --root (относительный — "
            "от корня репозитория); без него ищутся guides/CAPABILITIES.md, "
            "затем docs/CAPABILITIES.md"
        ),
    )
    args = parser.parse_args(argv)
    root = args.root.resolve()
    if not root.is_dir():
        parser.error(f"--root не каталог: {root}")
    problems = check(root, args.capabilities_path)
    if problems:
        for problem in problems:
            print(f"error: {problem}", file=sys.stderr)
        print(f"docs check failed: {len(problems)} проблем(а)", file=sys.stderr)
        return 1
    md_count = len(iter_markdown_files(root))
    print(f"docs ok: {md_count} md-файлов, ссылки и нумерация CVxx в порядке")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
