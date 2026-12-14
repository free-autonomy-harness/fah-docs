"""Регрессия check_docs: относительные ссылки в *.md и нумерация CVxx.

Живой баг 2026-12-08: в одном внутреннем Markdown-документе было 10 битых
относительных ссылок — они рассчитывались от корня репо, а не от
файла-источника (на GitHub 404). Этот модуль фиксирует контракт: ссылка
резолвится относительно файла-источника и не может выйти за пределы
репозитория; якоря и внешние http(s) не проверяются; Markdown в ``.github``
сканируется; нумерация CVxx в ``guides/CAPABILITIES.md`` непрерывна,
упорядочена и начинается с CV01. Реестр также находится в layout core
(``docs/CAPABILITIES.md``) и по явному пути; отсутствующий файл и путь
за пределы репозитория сообщаются как проблемы, а не молча пропускаются.

Все фикстуры — во временных каталогах; реальные файлы репозитория не трогаем.
"""
from __future__ import annotations

import contextlib
import io
import tempfile
import unittest
from pathlib import Path

from scripts.check_docs import (
    check,
    check_capabilities,
    extract_links,
    is_external,
    main,
    resolve_capabilities_path,
)


def capabilities_table(numbers: list[int]) -> str:
    rows = ["# Реестр возможностей", "", "| ID | Что | Где | Статус |", "|---|---|---|---|"]
    for n in numbers:
        rows.append(f"| CV{n:02d} | возможность {n} | файл | OK |")
    return "\n".join(rows) + "\n"


class Fixture:
    """Временный «репозиторий»: guides/CAPABILITIES.md + произвольные файлы."""

    def __init__(self, tmp: Path, files: dict[str, str], cv: list[int] | None = (1, 2)) -> None:
        self.root = tmp
        all_files = dict(files)
        if cv is not None:
            all_files.setdefault("guides/CAPABILITIES.md", capabilities_table(cv))
        for rel, content in all_files.items():
            path = tmp / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8")


def make_root(tmp: Path, files: dict[str, str], cv: list[int] | None = (1, 2)) -> Path:
    return Fixture(tmp, files, cv).root


class LinksTest(unittest.TestCase):
    def test_relative_links_ok(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = make_root(
                Path(tmp),
                {
                    "README.md": "[plan](notes/nested/example.md)\n",
                    "notes/nested/example.md": "[верх](../../README.md)\n",
                    "notes/nested/sibling.md": "sibling content\n",
                },
            )
            self.assertEqual(check(root), [])

    def test_directory_link_is_valid(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = make_root(
                Path(tmp),
                {"README.md": "[каталог](guides/)\n"},
            )
            self.assertEqual(check(root), [])

    def test_link_resolves_relative_to_source_file(self) -> None:
        # Регрессия example.md: ссылка из notes/nested/ на notes/bootstrap.md.
        with tempfile.TemporaryDirectory() as tmp:
            root = make_root(
                Path(tmp),
                {
                    "notes/nested/example.md": "[boot](../bootstrap.md)\n",
                    "notes/bootstrap.md": "# Bootstrap\n",
                },
            )
            self.assertEqual(check(root), [])

    def test_broken_link_reported_with_line(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = make_root(
                Path(tmp),
                {"notes/nested/example.md": "строка 1\n[boot](../bootstrap.md)\n"},
            )
            problems = check(root)
            self.assertEqual(len(problems), 1)
            self.assertIn("notes/nested/example.md:2:", problems[0])
            self.assertIn("../bootstrap.md", problems[0])

    def test_root_markdown_is_scanned(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = make_root(Path(tmp), {"README.md": "[нет](missing.md)\n"})
            self.assertEqual(len(check(root)), 1)

    def test_link_cannot_escape_repository(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            parent = Path(tmp)
            root = make_root(parent / "repo", {"README.md": "[вне](../outside.md)\n"})
            (parent / "outside.md").write_text("# outside\n", encoding="utf-8")
            problems = check(root)
            self.assertEqual(len(problems), 1)
            self.assertIn("выходит за пределы репозитория", problems[0])

    def test_anchor_only_link_ignored(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = make_root(Path(tmp), {"README.md": "[якорь](#раздел)\n"})
            self.assertEqual(check(root), [])

    def test_fragment_checked_against_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = make_root(
                Path(tmp),
                {
                    "a.md": "[ok](b.md#секция)\n[bad](missing.md#секция)\n",
                    "b.md": "# b\n",
                },
            )
            problems = check(root)
            self.assertEqual(len(problems), 1)
            self.assertIn("missing.md#секция", problems[0])

    def test_external_links_ignored(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = make_root(
                Path(tmp),
                {
                    "README.md": (
                        "[https](https://example.com/no/such/file.md)\n"
                        "[http](http://example.com/x)\n"
                        "[mailto](mailto:a@b.c)\n"
                        "[protocol-relative](//example.com/x.md)\n"
                        "[ftp](ftp://example.com/x.md)\n"
                    )
                },
            )
            self.assertEqual(check(root), [])

    def test_angle_bracket_destination_with_spaces(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = make_root(
                Path(tmp),
                {
                    "README.md": "[doc](<my file.md>)\n",
                    "my file.md": "# spaced\n",
                },
            )
            self.assertEqual(check(root), [])

    def test_image_link_checked(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = make_root(Path(tmp), {"README.md": "![img](img/missing.png)\n![ok](img/ok.png)\n", "img/ok.png": "png"})
            problems = check(root)
            self.assertEqual(len(problems), 1)
            self.assertIn("img/missing.png", problems[0])

    def test_github_markdown_is_scanned(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = make_root(
                Path(tmp),
                {".github/guide.md": "[нет](missing.md)\n", "README.md": "ок\n"},
            )
            problems = check(root)
            self.assertEqual(len(problems), 1)
            self.assertIn(".github/guide.md", problems[0])

    def test_git_directory_is_skipped(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = make_root(
                Path(tmp),
                {".git/hooks/notes.md": "[нет](nope.md)\n", "README.md": "ок\n"},
            )
            self.assertEqual(check(root), [])


class CapabilitiesTest(unittest.TestCase):
    def test_continuous_numbering_ok(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = make_root(Path(tmp), {"README.md": "ок\n"}, cv=list(range(1, 6)))
            self.assertEqual(check(root), [])

    def test_gap_reported(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = make_root(Path(tmp), {"README.md": "ок\n"}, cv=[1, 2, 4])
            problems = check(root)
            self.assertTrue(any("CV03" in p for p in problems), problems)

    def test_must_start_at_cv01(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = make_root(Path(tmp), {"README.md": "ок\n"}, cv=[2, 3])
            problems = check(root)
            self.assertTrue(any("CV01" in p for p in problems), problems)

    def test_cv00_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = make_root(Path(tmp), {"README.md": "ок\n"}, cv=[0, 1, 2])
            problems = check(root)
            self.assertTrue(any("CV00" in p for p in problems), problems)

    def test_out_of_order_reported(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = make_root(Path(tmp), {"README.md": "ок\n"}, cv=[1, 3, 2])
            problems = check(root)
            self.assertTrue(any("порядок" in p for p in problems), problems)

    def test_duplicate_reported(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = make_root(Path(tmp), {"README.md": "ок\n"}, cv=[1, 2, 2])
            problems = check(root)
            self.assertTrue(any("CV02" in p and "дубликат" in p for p in problems), problems)
            self.assertTrue(any("порядок" in p for p in problems), problems)

    def test_missing_capabilities_file_reported(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = make_root(Path(tmp), {"README.md": "ок\n"}, cv=None)
            problems = check(root)
            self.assertTrue(any("CAPABILITIES.md" in p for p in problems), problems)

    def test_docs_layout_capabilities_ok(self) -> None:
        # Layout core: реестр в docs/CAPABILITIES.md, guides/ нет.
        with tempfile.TemporaryDirectory() as tmp:
            root = make_root(
                Path(tmp),
                {
                    "README.md": "ок\n",
                    "docs/CAPABILITIES.md": capabilities_table([1, 2, 3]),
                },
                cv=None,
            )
            self.assertEqual(check(root), [])
            self.assertEqual(
                resolve_capabilities_path(root),
                (root / "docs" / "CAPABILITIES.md").resolve(),
            )

    def test_docs_layout_numbering_still_strict(self) -> None:
        # Смена layout не ослабляет проверку: порядок/непрерывность те же,
        # а путь в сообщениях — фактический (docs/...).
        with tempfile.TemporaryDirectory() as tmp:
            root = make_root(
                Path(tmp),
                {
                    "README.md": "ок\n",
                    "docs/CAPABILITIES.md": capabilities_table([1, 3, 2]),
                },
                cv=None,
            )
            problems = check(root)
            self.assertTrue(
                any("docs/CAPABILITIES.md" in p and "порядок" in p for p in problems),
                problems,
            )

    def test_guides_layout_preferred_when_both_present(self) -> None:
        # Обратная совместимость: при обоих файлах первым проверяется
        # исторический guides/CAPABILITIES.md; docs-реестр с дырой
        # автопоиск не подхватывает (нужен явный --capabilities-path).
        with tempfile.TemporaryDirectory() as tmp:
            root = make_root(
                Path(tmp),
                {
                    "README.md": "ок\n",
                    "docs/CAPABILITIES.md": capabilities_table([1, 3]),
                },
                cv=[1, 2],
            )
            self.assertEqual(check(root), [])
            self.assertEqual(
                resolve_capabilities_path(root),
                (root / "guides" / "CAPABILITIES.md").resolve(),
            )

    def test_missing_capabilities_mentions_both_layouts(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = make_root(Path(tmp), {"README.md": "ок\n"}, cv=None)
            problems = check_capabilities(root)
            self.assertEqual(len(problems), 1)
            self.assertIn("guides/CAPABILITIES.md", problems[0])
            self.assertIn("docs/CAPABILITIES.md", problems[0])
            self.assertIsNone(resolve_capabilities_path(root))

    def test_explicit_capabilities_path_relative_to_root(self) -> None:
        # Явный путь от root и в обход автопоиска: битый guides-реестр
        # не мешает, если явно указан валидный нестандартный путь.
        with tempfile.TemporaryDirectory() as tmp:
            root = make_root(
                Path(tmp),
                {
                    "README.md": "ок\n",
                    "custom/CAPS.md": capabilities_table([1, 2]),
                },
                cv=[1, 3],
            )
            self.assertNotEqual(check(root), [])
            self.assertEqual(
                check(root, capabilities_path=Path("custom/CAPS.md")), []
            )
            self.assertEqual(
                check_capabilities(root, Path("custom/CAPS.md")), []
            )

    def test_explicit_capabilities_path_absolute_inside_root(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = make_root(
                Path(tmp),
                {
                    "README.md": "ок\n",
                    "docs/CAPABILITIES.md": capabilities_table([1, 2]),
                },
                cv=None,
            )
            absolute = root / "docs" / "CAPABILITIES.md"
            self.assertEqual(check(root, capabilities_path=absolute), [])

    def test_explicit_capabilities_path_missing_does_not_fall_back(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = make_root(Path(tmp), {"README.md": "ок\n"}, cv=[1, 2])
            problems = check(root, capabilities_path=Path("docs/NOPE.md"))
            self.assertTrue(
                any("docs/NOPE.md" in p and "файл не найден" in p for p in problems),
                problems,
            )

    def test_explicit_capabilities_path_cannot_escape_root(self) -> None:
        # Ни относительный ../, ни абсолютный путь наружу не читаются,
        # даже если файл вне root валиден как реестр.
        with tempfile.TemporaryDirectory() as tmp:
            parent = Path(tmp)
            outside = parent / "outside.md"
            outside.write_text(capabilities_table([1, 2]), encoding="utf-8")
            root = make_root(parent / "repo", {"README.md": "ок\n"}, cv=None)
            for explicit in (Path("../outside.md"), outside):
                with self.subTest(explicit=str(explicit)):
                    problems = check(root, capabilities_path=explicit)
                    self.assertTrue(
                        any("выходит за пределы репозитория" in p for p in problems),
                        problems,
                    )
                    self.assertIsNone(
                        resolve_capabilities_path(root, explicit)
                    )

    def test_capabilities_symlink_cannot_escape_root(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            parent = Path(tmp)
            outside = parent / "outside.md"
            outside.write_text(capabilities_table([1, 2]), encoding="utf-8")
            root = make_root(parent / "repo", {"README.md": "ок\n"}, cv=None)
            link = root / "docs" / "CAPABILITIES.md"
            link.parent.mkdir(parents=True, exist_ok=True)
            link.symlink_to(outside)
            problems = check(root)
            self.assertTrue(
                any("выходит за пределы репозитория" in p for p in problems),
                problems,
            )

    def test_prose_cv_mentions_are_not_table_rows(self) -> None:
        # «добавлены CV01–CV03» вне таблицы не считается за строки реестра.
        with tempfile.TemporaryDirectory() as tmp:
            root = make_root(
                Path(tmp),
                {"guides/CAPABILITIES.md": "В тексте CV01–CV03 упоминаются.\n"},
                cv=None,
            )
            problems = check(root)
            self.assertTrue(any("не найдено ни одной строки" in p for p in problems), problems)

    def test_cv_rows_in_fenced_code_are_ignored(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            capabilities = capabilities_table([1, 2]) + (
                "\n```text\n| CV99 | пример в fenced code |\n```\n"
            )
            root = make_root(
                Path(tmp),
                {"guides/CAPABILITIES.md": capabilities},
                cv=None,
            )
            self.assertEqual(check(root), [])


class HelpersTest(unittest.TestCase):
    def test_extract_links(self) -> None:
        text = "см. [док](a/b.md \"Заголовок\") и ![img](c.png)\nвторой [якорь](#x)\n"
        links = extract_links(text)
        self.assertEqual(
            links,
            [(1, "a/b.md"), (1, "c.png"), (2, "#x")],
        )

    def test_is_external(self) -> None:
        self.assertTrue(is_external("https://example.com"))
        self.assertTrue(is_external("HTTPS://example.com"))
        self.assertTrue(is_external("mailto:a@b.c"))
        self.assertTrue(is_external("//cdn.example.com/x"))
        self.assertFalse(is_external("docs/x.md"))
        self.assertFalse(is_external("../x.md"))


class MainTest(unittest.TestCase):
    def test_main_ok_returns_zero(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = make_root(Path(tmp), {"README.md": "[ok](a.md)\n", "a.md": "x\n"})
            out, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                code = main(["--root", str(root)])
            self.assertEqual(code, 0)
            self.assertIn("docs ok", out.getvalue())

    def test_main_capabilities_path_argument(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = make_root(
                Path(tmp),
                {
                    "README.md": "ок\n",
                    "docs/CAPABILITIES.md": capabilities_table([1, 2]),
                },
                cv=None,
            )
            out, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                code = main(
                    [
                        "--root",
                        str(root),
                        "--capabilities-path",
                        "docs/CAPABILITIES.md",
                    ]
                )
            self.assertEqual(code, 0, err.getvalue())
            self.assertIn("docs ok", out.getvalue())

    def test_main_problems_return_one_and_report(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = make_root(Path(tmp), {"README.md": "[нет](missing.md)\n"})
            out, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                code = main(["--root", str(root)])
            self.assertEqual(code, 1)
            self.assertIn("missing.md", err.getvalue())


if __name__ == "__main__":
    unittest.main()
