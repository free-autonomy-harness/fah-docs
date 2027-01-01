from __future__ import annotations

import re
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
WORKFLOWS_DIR = REPO_ROOT / ".github" / "workflows"

USES_RE = re.compile(r"^\s*(?:-\s*)?uses:\s*([^\s#]+)")
PINNED_SHA_RE = re.compile(r"^[^@]+@[0-9a-f]{40}$")
PERMISSIONS_RE = re.compile(r"^\s*permissions:")
TIMEOUT_RE = re.compile(r"^\s*timeout-minutes:\s*\d+")
TOJSON_SECRETS_RE = re.compile(r"toJSON\(\s*secrets\s*\)", re.IGNORECASE)
RUN_LINE_RE = re.compile(r"^(\s*)(?:-\s*)?run:\s*(.*)$")
GITHUB_EVENT_EXPR_RE = re.compile(r"\$\{\{\s*github\.event\.[^}]+\}\}")


def _workflow_files() -> list[Path]:
    return sorted(WORKFLOWS_DIR.glob("*.yml")) + sorted(WORKFLOWS_DIR.glob("*.yaml"))


class WorkflowSecurityTest(unittest.TestCase):
    def test_workflows_exist(self) -> None:
        self.assertTrue(_workflow_files(), "Expected at least one workflow file")

    def test_actions_pinned_to_full_sha(self) -> None:
        for wf in _workflow_files():
            for lineno, line in enumerate(wf.read_text(encoding="utf-8").splitlines(), 1):
                match = USES_RE.match(line)
                if not match:
                    continue
                target = match.group(1)
                if target.startswith("./") or target.startswith("docker://"):
                    continue
                self.assertRegex(
                    target,
                    PINNED_SHA_RE,
                    f"{wf.name}:{lineno} action '{target}' must be pinned to a 40-char SHA",
                )

    def test_permissions_declared_and_not_write_all(self) -> None:
        for wf in _workflow_files():
            text = wf.read_text(encoding="utf-8")
            lines = text.splitlines()
            has_permissions = any(PERMISSIONS_RE.match(line) for line in lines)
            self.assertTrue(has_permissions, f"{wf.name} must declare permissions")
            self.assertNotIn("write-all", text, f"{wf.name} must not use write-all permissions")

    def test_timeout_minutes_present(self) -> None:
        for wf in _workflow_files():
            lines = wf.read_text(encoding="utf-8").splitlines()
            has_timeout = any(TIMEOUT_RE.match(line) for line in lines)
            self.assertTrue(has_timeout, f"{wf.name} must declare timeout-minutes on jobs")

    def test_no_tojson_secrets(self) -> None:
        for wf in _workflow_files():
            text = wf.read_text(encoding="utf-8")
            self.assertIsNone(
                TOJSON_SECRETS_RE.search(text),
                f"{wf.name} must not serialize secrets with toJSON(secrets)",
            )

    def test_no_github_event_injection_in_run(self) -> None:
        for wf in _workflow_files():
            lines = wf.read_text(encoding="utf-8").splitlines()
            in_multiline_run = False
            run_indent = 0
            for lineno, line in enumerate(lines, 1):
                if in_multiline_run:
                    stripped = line.lstrip()
                    if stripped and (len(line) - len(stripped)) <= run_indent:
                        in_multiline_run = False
                    else:
                        self.assertIsNone(
                            GITHUB_EVENT_EXPR_RE.search(line),
                            f"{wf.name}:{lineno} must not interpolate github.event.* in run:",
                        )
                        continue
                match = RUN_LINE_RE.match(line)
                if match:
                    indent_str, rest = match.groups()
                    self.assertIsNone(
                        GITHUB_EVENT_EXPR_RE.search(rest),
                        f"{wf.name}:{lineno} must not interpolate github.event.* in run:",
                    )
                    if rest.strip() in {"|", "|-", ">", ">-"}:
                        in_multiline_run = True
                        run_indent = len(indent_str)


if __name__ == "__main__":
    unittest.main()
