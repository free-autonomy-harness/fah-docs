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
    Fenced code, inline code и HTML-комментарии прозой не считаются:
    ссылки в них не проверяются (``mask_non_prose``). Из dest сначала
    отбрасываются ``#якорь`` и ``?query``, затем выполняется %XX-декодирование.

2. **Нумерация CVxx в ``guides/CAPABILITIES.md``**: строки таблицы
   (``| CVnn | ...``) вне fenced code и HTML-комментариев должны
   образовывать непрерывную
   упорядоченную последовательность ``CV01..CVN``. ``CV00`` недопустим;
   пропуски, дубликаты и нарушение порядка сообщаются отдельно.

Повод (2026-12-08): в одном внутреннем Markdown-документе было 10 битых
относительных ссылок — они рассчитывались от корня репо, а не от файла-источника
(на GitHub 404). Этот скрипт — регрессия: битая ссылка или дыра в нумерации
роняют CI (шаг ``Docs links and CV numbering`` в
``.github/workflows/test.yml``).

CLI::

    python3 scripts/check_docs.py [--root PATH]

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

CAPABILITIES_REL = Path("guides") / "CAPABILITIES.md"


def _mask_keep_newlines(segment: str) -> str:
    """Пробелы вместо всех символов сегмента, кроме переводов строк."""
    return "".join(ch if ch in "\r\n" else " " for ch in segment)


def _fence_line(line: str) -> str:
    """Строка для распознавания fence: без blockquote-префикса и отступа.

    Fence может стоять в list-item (``  ``` ``) или в blockquote
    (``> ``` ``, ``> > ``` ``): снимаем все ``>``-префиксы и ведущие
    пробелы, после чего маркер ловится обычным ``FENCE_RE``.
    """
    stripped = line.lstrip()
    while stripped.startswith(">"):
        stripped = stripped[1:].lstrip()
    return stripped


def mask_fenced_code(text: str) -> str:
    """Заменить fenced code blocks (``` / ~~~) пробелами.

    Fence распознаётся и внутри list-item/blockquote (``_fence_line``).
    Длина текста и переводы строк сохраняются; незакрытый fence считается
    закрытым в конце файла.
    """
    parts: list[str] = []
    fence_char: str | None = None
    fence_length = 0
    for raw_line in text.splitlines(keepends=True):
        line = raw_line.rstrip("\r\n")
        newline = raw_line[len(line) :]
        match = FENCE_RE.match(_fence_line(line))
        if fence_char is None:
            if match is not None:
                fence_char = match.group(1)[0]
                fence_length = len(match.group(1))
                parts.append(_mask_keep_newlines(line) + newline)
            else:
                parts.append(raw_line)
            continue
        parts.append(_mask_keep_newlines(line) + newline)
        if (
            match is not None
            and match.group(1)[0] == fence_char
            and len(match.group(1)) >= fence_length
            and not match.group(2).strip()
        ):
            fence_char = None
            fence_length = 0
    return "".join(parts)


def mask_inline_code(text: str) -> str:
    """Заменить inline-code spans (`...`, ``...``, ```...```) пробелами.

    Спан открывается серией из N backtick'ов и закрывается ближайшей
    серией ровно из N; незакрытая серия остаётся как есть. Переводы строк
    внутри спана сохраняются.
    """
    chars = list(text)
    index = 0
    length = len(text)
    while index < length:
        if text[index] != "`":
            index += 1
            continue
        run_end = index
        while run_end < length and text[run_end] == "`":
            run_end += 1
        run_length = run_end - index
        cursor = run_end
        close_end = -1
        while cursor < length:
            if text[cursor] != "`":
                cursor += 1
                continue
            candidate_end = cursor
            while candidate_end < length and text[candidate_end] == "`":
                candidate_end += 1
            if candidate_end - cursor == run_length:
                close_end = candidate_end
                break
            cursor = candidate_end
        if close_end == -1:
            index = run_end
            continue
        chars[index:close_end] = [
            ch if ch in "\r\n" else " " for ch in text[index:close_end]
        ]
        index = close_end
    return "".join(chars)


def mask_html_comments(text: str) -> str:
    """Заменить HTML-комментарии (``<!-- ... -->``) пробелами.

    Многострочный комментарий маскируется целиком, незакрытый — до конца
    текста. Переводы строк сохраняются.
    """
    parts: list[str] = []
    index = 0
    while True:
        start = text.find("<!--", index)
        if start == -1:
            parts.append(text[index:])
            return "".join(parts)
        parts.append(text[index:start])
        end = text.find("-->", start + 4)
        stop = len(text) if end == -1 else end + 3
        parts.append(_mask_keep_newlines(text[start:stop]))
        index = stop


def mask_block(text: str) -> str:
    """Маска block-level non-prose: fenced code + HTML-комментарии."""
    return mask_html_comments(mask_fenced_code(text))


def mask_non_prose(text: str) -> str:
    """Маска non-prose перед поиском ссылок.

    Порядок: fenced code → inline code → HTML-комментарии. Длина текста и
    переводы строк сохраняются, поэтому номера строк в отчётах исходные.
    """
    return mask_html_comments(mask_inline_code(mask_fenced_code(text)))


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
    """Строки вне fenced code и HTML-комментариев как ``(номер строки, текст)``.

    Маскировка (``mask_block``) сохраняет длину строк и переводы строк:
    замаскированные фрагменты заменены пробелами, нумерация исходная.
    """
    return [
        (line_number, line)
        for line_number, line in enumerate(mask_block(text).splitlines(), start=1)
    ]


def _split_fragment(dest: str) -> str:
    """Отбросить #якорь и ?query (не проверяются)."""
    return dest.split("#", 1)[0].split("?", 1)[0]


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
    try:
        text = md_path.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError) as error:
        return [f"{rel}: не удалось прочитать файл: {error}"]
    for line, dest in extract_links(mask_non_prose(text)):
        if is_external(dest):
            continue
        target = _split_fragment(dest).strip()
        if not target:
            continue  # чистая #якорь или ?query
        target = _percent_decode(target)
        try:
            resolved = (md_path.parent / target).resolve()
        except (OSError, ValueError) as error:
            problems.append(
                f"{rel}:{line}: некорректный путь ссылки: {dest!r} ({error})"
            )
            continue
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


def check_capabilities(root: Path) -> list[str]:
    """Нумерация CVxx: непрерывная упорядоченная последовательность с CV01."""
    problems: list[str] = []
    path = root / CAPABILITIES_REL
    if not path.is_file():
        return [f"{CAPABILITIES_REL}: файл не найден"]
    try:
        text = path.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError) as error:
        return [f"{CAPABILITIES_REL}: не удалось прочитать файл: {error}"]
    numbers: list[int] = []
    for _line_number, line in iter_unfenced_lines(text):
        match = CV_ROW_RE.match(line)
        if match is not None:
            numbers.append(int(match.group(1)))

    if not numbers:
        return [
            f"{CAPABILITIES_REL}: не найдено ни одной строки таблицы CVxx "
            "вне fenced code и комментариев"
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
    print(f"docs ok: {md_count} md-файлов, ссылки и нумерация CVxx в порядке")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
