"""Регрессия check_docs: ссылки в *.md, нумерация CVxx, обязательные гайды.

Живой баг 2026-12-08: в одном внутреннем Markdown-документе было 10 битых
относительных ссылок — они рассчитывались от корня репо, а не от
файла-источника (на GitHub 404). Этот модуль фиксирует контракт: ссылка
резолвится относительно файла-источника и не может выйти за пределы
репозитория; якоря и внешние http(s) не проверяются; Markdown в ``.github``
сканируется, а ``.pytest_cache`` — нет; нумерация CVxx в
``guides/CAPABILITIES.md`` непрерывна, упорядочена и начинается с CV01;
каждый из девяти обязательных гайдов (``REQUIRED_GUIDES``) обязан
существовать как файл — отсутствие любого fail-closed роняет проверку
даже без ссылок на него (паритет со старым ``Guides exist`` в ``ci.yml``).

Все фикстуры — во временных каталогах; реальные файлы репозитория не трогаем.
"""
from __future__ import annotations

import contextlib
import io
import os
import tempfile
import unittest
from pathlib import Path

from scripts.check_docs import (
    MAX_MARKDOWN_BYTES,
    REQUIRED_GUIDES,
    check,
    extract_links,
    is_external,
    main,
)

# Хардкод контракта (неизменно, независимо от константы в check_docs):
# если кто-то выбросит гайд из REQUIRED_GUIDES, тест на совпадение упадёт.
EXPECTED_REQUIRED_GUIDES: tuple[str, ...] = (
    "guides/agent-guide-core.md",
    "guides/agent-guide-work.md",
    "guides/agent-guide-verify.md",
    "guides/agent-guide-manage-settings.md",
    "guides/agent-guide-console.md",
    "guides/agent-guide-proxy.md",
    "guides/agent-guide-chronicle.md",
    "guides/security.md",
    "guides/spec-flow.md",
)


def capabilities_table(numbers: list[int]) -> str:
    rows = ["# Реестр возможностей", "", "| ID | Что | Где | Статус |", "|---|---|---|---|"]
    for n in numbers:
        rows.append(f"| CV{n:02d} | возможность {n} | файл | OK |")
    return "\n".join(rows) + "\n"


class Fixture:
    """Временный «репозиторий»: CAPABILITIES.md + обязательные гайды + файлы.

    ``guides=None`` (по умолчанию) — все девять обязательных гайдов
    присутствуют; передайте список — только эти (``[]`` — ни одного),
    чтобы тесты отсутствия собирали свой набор.
    """

    def __init__(
        self,
        tmp: Path,
        files: dict[str, str],
        cv: list[int] | None = (1, 2),
        guides: list[str] | tuple[str, ...] | None = None,
    ) -> None:
        self.root = tmp
        all_files = dict(files)
        if cv is not None:
            all_files.setdefault("guides/CAPABILITIES.md", capabilities_table(cv))
        for rel in EXPECTED_REQUIRED_GUIDES if guides is None else guides:
            all_files.setdefault(rel, f"# {Path(rel).stem}\n")
        for rel, content in all_files.items():
            path = tmp / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8")


def make_root(
    tmp: Path,
    files: dict[str, str],
    cv: list[int] | None = (1, 2),
    guides: list[str] | tuple[str, ...] | None = None,
) -> Path:
    return Fixture(tmp, files, cv, guides).root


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

    def test_pytest_cache_directory_is_skipped(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = make_root(
                Path(tmp),
                {".pytest_cache/README.md": "[нет](nope.md)\n", "README.md": "ок\n"},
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


class RequiredGuidesTest(unittest.TestCase):
    def test_required_guides_constant_matches_contract(self) -> None:
        self.assertEqual(
            tuple(path.as_posix() for path in REQUIRED_GUIDES),
            EXPECTED_REQUIRED_GUIDES,
        )

    def test_all_required_guides_present_ok(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            # Фикстура по умолчанию создаёт все девять гайдов.
            root = make_root(Path(tmp), {"README.md": "ок\n"})
            self.assertEqual(check(root), [])

    def test_missing_each_required_guide_reported(self) -> None:
        for missing in EXPECTED_REQUIRED_GUIDES:
            with self.subTest(missing=missing):
                with tempfile.TemporaryDirectory() as tmp:
                    present = [g for g in EXPECTED_REQUIRED_GUIDES if g != missing]
                    root = make_root(Path(tmp), {"README.md": "ок\n"}, guides=present)
                    problems = check(root)
                    self.assertEqual(len(problems), 1, problems)
                    self.assertIn(missing, problems[0])
                    self.assertIn("обязательный гайд не найден", problems[0])

    def test_missing_multiple_required_guides_reported(self) -> None:
        # Группа из ревью (security + spec-flow) и все девять сразу.
        groups = [
            ("guides/security.md", "guides/spec-flow.md"),
            EXPECTED_REQUIRED_GUIDES,
        ]
        for missing_group in groups:
            with self.subTest(missing=missing_group):
                with tempfile.TemporaryDirectory() as tmp:
                    present = [g for g in EXPECTED_REQUIRED_GUIDES if g not in missing_group]
                    root = make_root(Path(tmp), {"README.md": "ок\n"}, guides=present)
                    problems = check(root)
                    self.assertEqual(len(problems), len(missing_group), problems)
                    for missing in missing_group:
                        self.assertTrue(
                            any(missing in p for p in problems),
                            (missing, problems),
                        )

    def test_required_guide_directory_is_not_a_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            present = [g for g in EXPECTED_REQUIRED_GUIDES if g != "guides/security.md"]
            root = make_root(Path(tmp), {"README.md": "ок\n"}, guides=present)
            (root / "guides" / "security.md").mkdir(parents=True)
            problems = check(root)
            self.assertTrue(
                any("guides/security.md" in p for p in problems), problems
            )

    def test_main_missing_required_guide_returns_one(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            present = [g for g in EXPECTED_REQUIRED_GUIDES if g != "guides/spec-flow.md"]
            root = make_root(Path(tmp), {"README.md": "ок\n"}, guides=present)
            out, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                code = main(["--root", str(root)])
            self.assertEqual(code, 1)
            self.assertIn("guides/spec-flow.md", err.getvalue())
            self.assertNotIn("docs ok", out.getvalue())


class BoundedReadTest(unittest.TestCase):
    """Чтение Markdown ограничено MAX_MARKDOWN_BYTES; симлинки не разворачиваются."""

    def test_oversized_markdown_reported(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = make_root(Path(tmp), {"README.md": "ок\n"})
            big = root / "big.md"
            big.write_bytes(b"# big\n" + b"a" * MAX_MARKDOWN_BYTES)
            problems = check(root)
            self.assertEqual(
                problems,
                [f"big.md: file too large (> {MAX_MARKDOWN_BYTES} bytes)"],
            )

    def test_at_limit_markdown_checked_normally(self) -> None:
        # Ровно MAX_MARKDOWN_BYTES байт — валидный файл, ссылки проверяются.
        prefix = b"[ok](target.md)\n"
        padding = b"x" * (MAX_MARKDOWN_BYTES - len(prefix))
        content = prefix + padding
        self.assertEqual(len(content), MAX_MARKDOWN_BYTES)
        with tempfile.TemporaryDirectory() as tmp:
            root = make_root(
                Path(tmp),
                {"README.md": "ок\n", "target.md": "# target\n"},
            )
            (root / "limit.md").write_bytes(content)
            self.assertEqual(check(root), [])
            # Битые ссылки в файле на пределе всё ещё ловятся.
            bad_prefix = b"[bad](missing.md)\n"
            bad = bad_prefix + b"x" * (MAX_MARKDOWN_BYTES - len(bad_prefix))
            self.assertEqual(len(bad), MAX_MARKDOWN_BYTES)
            (root / "limit.md").write_bytes(bad)
            problems = check(root)
            self.assertEqual(len(problems), 1)
            self.assertIn("limit.md:1:", problems[0])
            self.assertIn("missing.md", problems[0])

    def test_symlink_markdown_not_followed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            parent = Path(tmp)
            root = make_root(parent / "repo", {"README.md": "ок\n"})
            outside = parent / "outside.md"
            outside.write_text("[нет](missing.md)\n", encoding="utf-8")
            try:
                (root / "linked.md").symlink_to(outside)
            except OSError as exc:  # pragma: no cover — платформа без symlink
                self.skipTest(f"symlink unsupported: {exc}")
            problems = check(root)
            self.assertEqual(problems, ["linked.md: symlink not followed"])

    def test_symlink_capabilities_not_followed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            parent = Path(tmp)
            root = make_root(parent / "repo", {"README.md": "ок\n"}, cv=None)
            (root / "guides").mkdir(parents=True, exist_ok=True)
            outside = parent / "outside-capabilities.md"
            outside.write_text(capabilities_table([1, 2]), encoding="utf-8")
            try:
                (root / "guides" / "CAPABILITIES.md").symlink_to(outside)
            except OSError as exc:  # pragma: no cover
                self.skipTest(f"symlink unsupported: {exc}")
            problems = check(root)
            self.assertTrue(problems, "symlink must be reported")
            self.assertEqual(
                set(problems), {"guides/CAPABILITIES.md: symlink not followed"}
            )

    def test_oversized_capabilities_reported(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = make_root(Path(tmp), {"README.md": "ок\n"}, cv=None)
            (root / "guides" / "CAPABILITIES.md").write_bytes(
                b"# big\n" + b"a" * MAX_MARKDOWN_BYTES
            )
            problems = check(root)
            self.assertTrue(problems, "oversized file must be reported")
            self.assertEqual(
                set(problems),
                {
                    f"guides/CAPABILITIES.md: file too large "
                    f"(> {MAX_MARKDOWN_BYTES} bytes)"
                },
            )

    def test_fifo_markdown_not_followed_and_does_not_hang(self) -> None:
        if not hasattr(os, "mkfifo"):  # pragma: no cover
            self.skipTest("mkfifo unsupported")
        with tempfile.TemporaryDirectory() as tmp:
            root = make_root(Path(tmp), {"README.md": "ок\n"})
            os.mkfifo(root / "pipe.md")
            problems = check(root)
            self.assertEqual(problems, ["pipe.md: not a regular file"])

    def test_fifo_capabilities_not_followed(self) -> None:
        if not hasattr(os, "mkfifo"):  # pragma: no cover
            self.skipTest("mkfifo unsupported")
        with tempfile.TemporaryDirectory() as tmp:
            root = make_root(Path(tmp), {"README.md": "ок\n"}, cv=None)
            (root / "guides").mkdir(parents=True, exist_ok=True)
            os.mkfifo(root / "guides" / "CAPABILITIES.md")
            problems = check(root)
            self.assertEqual(
                set(problems), {"guides/CAPABILITIES.md: not a regular file"}
            )

    def test_invalid_utf8_markdown_fail_closed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = make_root(Path(tmp), {"README.md": "ок\n"})
            (root / "bad.md").write_bytes(b"# bad\n\xff\xfe\xfd\n")
            problems = check(root)
            self.assertEqual(len(problems), 1)
            self.assertTrue(problems[0].startswith("bad.md: invalid UTF-8:"), problems)
            out, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                code = main(["--root", str(root)])
            self.assertEqual(code, 1)
            self.assertIn("bad.md: invalid UTF-8:", err.getvalue())

    def test_invalid_utf8_capabilities_fail_closed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = make_root(Path(tmp), {"README.md": "ок\n"}, cv=None)
            (root / "guides" / "CAPABILITIES.md").write_bytes(b"\xff\xfe\xfd")
            problems = check(root)
            self.assertTrue(problems)
            self.assertTrue(
                all(
                    p.startswith("guides/CAPABILITIES.md: invalid UTF-8:")
                    for p in problems
                ),
                problems,
            )

    def test_unreadable_markdown_fail_closed(self) -> None:
        if os.geteuid() == 0:  # pragma: no cover
            self.skipTest("root ignores file permissions")
        with tempfile.TemporaryDirectory() as tmp:
            root = make_root(Path(tmp), {"README.md": "ок\n"})
            secret = root / "secret.md"
            secret.write_text("# secret\n", encoding="utf-8")
            secret.chmod(0)
            try:
                problems = check(root)
            finally:
                secret.chmod(0o600)
            self.assertEqual(len(problems), 1)
            self.assertTrue(
                problems[0].startswith("secret.md: cannot open file:"),
                problems,
            )

    def test_symlink_parent_dir_capabilities_and_guides_not_followed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            parent = Path(tmp)
            outside_guides = parent / "outside-guides"
            outside_guides.mkdir()
            (outside_guides / "CAPABILITIES.md").write_text(
                capabilities_table([1, 2]), encoding="utf-8"
            )
            for rel in EXPECTED_REQUIRED_GUIDES:
                (outside_guides / Path(rel).name).write_text("# ok\n", encoding="utf-8")

            root = make_root(parent / "repo", {"README.md": "ок\n"}, cv=None, guides=[])
            try:
                (root / "guides").symlink_to(outside_guides, target_is_directory=True)
            except OSError as exc:  # pragma: no cover
                self.skipTest(f"symlink unsupported: {exc}")

            problems = check(root)
            self.assertIn("guides/CAPABILITIES.md: symlink not followed", problems)
            for rel in EXPECTED_REQUIRED_GUIDES:
                self.assertIn(f"{rel}: symlink not followed", problems)

    def test_symlink_required_guide_not_followed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            parent = Path(tmp)
            present = [g for g in EXPECTED_REQUIRED_GUIDES if g != "guides/security.md"]
            root = make_root(parent / "repo", {"README.md": "ок\n"}, guides=present)
            outside = parent / "outside-security.md"
            outside.write_text("# security\n", encoding="utf-8")
            try:
                (root / "guides" / "security.md").symlink_to(outside)
            except OSError as exc:  # pragma: no cover
                self.skipTest(f"symlink unsupported: {exc}")
            problems = check(root)
            self.assertEqual(
                set(problems), {"guides/security.md: symlink not followed"}
            )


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
