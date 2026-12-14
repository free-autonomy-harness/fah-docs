"""Регрессия check_docs: относительные ссылки в *.md и нумерация CVxx.

Живой баг 2026-12-08: в одном внутреннем Markdown-документе было 10 битых
относительных ссылок — они рассчитывались от корня репо, а не от
файла-источника (на GitHub 404). Этот модуль фиксирует контракт: ссылка
резолвится относительно файла-источника и не может выйти за пределы
репозитория; якоря и внешние http(s) не проверяются; Markdown в ``.github``
сканируется; нумерация CVxx в ``guides/CAPABILITIES.md`` непрерывна,
упорядочена и начинается с CV01.

Все фикстуры — во временных каталогах; реальные файлы репозитория не трогаем.
"""
from __future__ import annotations

import contextlib
import io
import tempfile
import unittest
from pathlib import Path

from scripts.check_docs import check, extract_links, is_external, main, mask_non_prose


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


class MaskingTest(unittest.TestCase):
    """Ссылки в fenced/inline code и HTML-комментариях не считаются прозой."""

    def test_link_in_fenced_code_ignored(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = make_root(
                Path(tmp),
                {
                    "README.md": "```md\n[нет](missing.md)\n```\n[есть](ok.md)\n",
                    "ok.md": "# ok\n",
                },
            )
            self.assertEqual(check(root), [])

    def test_link_in_tilde_fenced_code_ignored(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = make_root(
                Path(tmp),
                {"README.md": "~~~text\n[нет](missing.md)\n~~~\n"},
            )
            self.assertEqual(check(root), [])

    def test_link_in_inline_code_ignored(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = make_root(
                Path(tmp),
                {"README.md": "`[нет](missing.md)` и ``[тоже](missing2.md)``\n"},
            )
            self.assertEqual(check(root), [])

    def test_link_in_html_comment_ignored(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = make_root(
                Path(tmp),
                {
                    "README.md": "<!-- [нет](missing.md) -->\n[есть](ok.md)\n",
                    "ok.md": "# ok\n",
                },
            )
            self.assertEqual(check(root), [])

    def test_link_in_multiline_comment_ignored(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = make_root(
                Path(tmp),
                {"README.md": "<!--\n[нет](missing.md)\n-->\n"},
            )
            self.assertEqual(check(root), [])

    def test_link_after_fence_checked(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = make_root(
                Path(tmp),
                {"README.md": "```\n```\n[битая](missing.md)\n"},
            )
            problems = check(root)
            self.assertEqual(len(problems), 1)
            self.assertIn("README.md:3:", problems[0])
            self.assertIn("missing.md", problems[0])

    def test_fence_in_list_item_ignored(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = make_root(
                Path(tmp),
                {
                    "README.md": (
                        "- пункт\n\n"
                        "  ```md\n"
                        "  [нет](missing.md)\n"
                        "  ```\n\n"
                        "[есть](ok.md)\n"
                    ),
                    "ok.md": "# ok\n",
                },
            )
            self.assertEqual(check(root), [])

    def test_fence_in_blockquote_ignored(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = make_root(
                Path(tmp),
                {
                    "README.md": (
                        "> ```md\n"
                        "> [нет](missing.md)\n"
                        "> ```\n\n"
                        "[есть](ok.md)\n"
                    ),
                    "ok.md": "# ok\n",
                },
            )
            self.assertEqual(check(root), [])


class DestinationTest(unittest.TestCase):
    """#якорь и ?query отбрасываются до %XX-декодирования."""

    def test_query_ignored_for_existing_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = make_root(
                Path(tmp),
                {"README.md": "[ok](b.md?raw=1)\n", "b.md": "# b\n"},
            )
            self.assertEqual(check(root), [])

    def test_query_missing_file_reported(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = make_root(Path(tmp), {"README.md": "[нет](missing.md?raw=1)\n"})
            problems = check(root)
            self.assertEqual(len(problems), 1)
            self.assertIn("missing.md", problems[0])

    def test_percent_encoded_hash_is_part_of_name(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = make_root(
                Path(tmp),
                {"README.md": "[ok](a%23b.md)\n", "a#b.md": "# b\n"},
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


class CapabilitiesMaskingTest(unittest.TestCase):
    """CV-строки в комментариях и BOM не ломают нумерацию."""

    def test_multiline_comment_cv_ignored(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            capabilities = capabilities_table([1, 2]) + (
                "\n<!--\n| CV99 | пример в комментарии |\n-->\n"
            )
            root = make_root(
                Path(tmp),
                {"guides/CAPABILITIES.md": capabilities},
                cv=None,
            )
            self.assertEqual(check(root), [])

    def test_trailing_comment_cv_counted(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            capabilities = capabilities_table([1]) + (
                "| CV02 | x | y | <!-- пояснение -->\n"
            )
            root = make_root(
                Path(tmp),
                {"guides/CAPABILITIES.md": capabilities},
                cv=None,
            )
            self.assertEqual(check(root), [])

    def test_bom_before_table(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = make_root(
                Path(tmp),
                {
                    "guides/CAPABILITIES.md": (
                        "\ufeff| CV01 | a | b | OK |\n| CV02 | c | d | OK |\n"
                    )
                },
                cv=None,
            )
            self.assertEqual(check(root), [])

    def test_bom_before_fence(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = make_root(
                Path(tmp),
                {"README.md": "\ufeff```\n[нет](missing.md)\n```\n"},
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

    def test_mask_non_prose_preserves_length_and_lines(self) -> None:
        text = (
            "```\n[нет](a.md)\n```\n"
            "`[x](b.md)`\n"
            "<!-- [y](c.md) -->\n"
            "[z](d.md)\n"
        )
        masked = mask_non_prose(text)
        self.assertEqual(len(masked), len(text))
        self.assertEqual(masked.count("\n"), text.count("\n"))
        self.assertNotIn("a.md", masked)
        self.assertNotIn("b.md", masked)
        self.assertNotIn("c.md", masked)
        self.assertIn("[z](d.md)", masked)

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

    def test_main_problems_return_one_and_report(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = make_root(Path(tmp), {"README.md": "[нет](missing.md)\n"})
            out, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                code = main(["--root", str(root)])
            self.assertEqual(code, 1)
            self.assertIn("missing.md", err.getvalue())


class RobustnessTest(unittest.TestCase):
    """Ошибки чтения и странные пути не роняют прогон."""

    def test_invalid_utf8_file_reported_not_crash(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = make_root(Path(tmp), {"README.md": "ок\n"})
            (root / "broken.md").write_bytes(b"\xff\xfe\x00[")
            problems = check(root)
            self.assertTrue(any("broken.md" in p for p in problems), problems)

    def test_invalid_utf8_capabilities_reported_not_crash(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = make_root(Path(tmp), {}, cv=None)
            capabilities = root / "guides" / "CAPABILITIES.md"
            capabilities.parent.mkdir(parents=True, exist_ok=True)
            capabilities.write_bytes(b"\xff\xfe\x00")
            problems = check(root)
            self.assertTrue(any("CAPABILITIES.md" in p for p in problems), problems)

    def test_nul_in_link_destination_reported_not_crash(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = make_root(Path(tmp), {"README.md": "[x](bad\x00path.md)\n"})
            problems = check(root)
            self.assertEqual(len(problems), 1)
            self.assertIn("README.md:1:", problems[0])

    def test_nul_in_content_ok(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = make_root(
                Path(tmp),
                {"README.md": "текст\x00[ok](a.md)\n", "a.md": "# a\n"},
            )
            self.assertEqual(check(root), [])


if __name__ == "__main__":
    unittest.main()
