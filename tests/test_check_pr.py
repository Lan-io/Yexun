"""Tests for ``scripts/check_pr.py`` (LAN-183 pull request conventions)."""

from __future__ import annotations

import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
_SCRIPT = _ROOT / "scripts" / "check_pr.py"
_spec = importlib.util.spec_from_file_location("check_pr", str(_SCRIPT))
assert _spec is not None and _spec.loader is not None
check_pr = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(check_pr)

GOOD_BODY = """<!-- Fill in each section. One pull request does one thing. -->

## What changed

The cockpit keeps column spaces in raw output.

## Related ticket

<!-- `Fixes LAN-xxx` closes the Linear ticket on merge. -->

Fixes LAN-173

## How it was verified

- [x] `pytest tests`
- [ ] `pyright src scripts tests`

Commands run and their results: 1500 passed.

## Scope

- [ ] Documentation or tests only
"""


def _pr(title: str = "fix(LAN-173): keep column spaces in raw output", body: str = GOOD_BODY, **kw: str):
    return check_pr.PullRequest(title=title, body=body, **kw)


class TestTitle(unittest.TestCase):
    def test_accepts_type_scope_summary(self) -> None:
        for title in (
            "fix(LAN-173): keep column spaces in raw output",
            "docs: release v0.6.0",
            "ci(LAN-182)!: drop Node 20",
            "feat(cockpit): config-backup calendar API",
        ):
            with self.subTest(title=title):
                self.assertEqual(check_pr.check_title(title), [])

    def test_rejects_free_text_and_unknown_type(self) -> None:
        self.assertTrue(check_pr.check_title("LAN-158: one-command cloud demo publish"))
        self.assertTrue(check_pr.check_title("Update README"))
        self.assertTrue(check_pr.check_title("fix:missing space"))
        problems = check_pr.check_title("docs+test: fix four rules")
        self.assertTrue(problems)
        self.assertTrue(any("type" in p for p in check_pr.check_title("feature(x): add y")))

    def test_rejects_long_title(self) -> None:
        self.assertTrue(check_pr.check_title("docs: " + "x" * 120))


class TestBody(unittest.TestCase):
    def test_good_template_passes(self) -> None:
        self.assertEqual(check_pr.check_pull_request(_pr()), [])

    def test_refs_and_part_of_count_as_links(self) -> None:
        for link in ("Refs LAN-12", "Part of LAN-168", "fixes lan-7"):
            with self.subTest(link=link):
                body = GOOD_BODY.replace("Fixes LAN-173", link)
                self.assertEqual(check_pr.check_body(body, maintainer=True), [])

    def test_placeholder_ticket_fails(self) -> None:
        body = GOOD_BODY.replace("Fixes LAN-173", "Fixes LAN-xxx")
        problems = check_pr.check_body(body, maintainer=True)
        self.assertEqual(len(problems), 1)
        self.assertIn("Related ticket", problems[0])

    def test_ticket_in_html_comment_does_not_count(self) -> None:
        body = GOOD_BODY.replace("Fixes LAN-173", "<!-- Fixes LAN-173 -->")
        problems = check_pr.check_body(body, maintainer=True)
        self.assertIn("'## Related ticket' is empty", problems)

    def test_github_issue_only_for_outside_contributors(self) -> None:
        body = GOOD_BODY.replace("Fixes LAN-173", "Fixes #42")
        self.assertEqual(check_pr.check_body(body, maintainer=False), [])
        self.assertTrue(check_pr.check_body(body, maintainer=True))
        self.assertTrue(check_pr.check_pull_request(_pr(body=body, association="OWNER")))
        self.assertEqual(check_pr.check_pull_request(_pr(body=body, association="CONTRIBUTOR")), [])

    def test_body_without_template_fails(self) -> None:
        problems = check_pr.check_body("Small fix. Fixes LAN-9", maintainer=True)
        self.assertEqual(sum("section" in p for p in problems), 4)

    def test_empty_what_changed_fails(self) -> None:
        body = GOOD_BODY.replace("The cockpit keeps column spaces in raw output.", "")
        self.assertIn("'## What changed' is empty", check_pr.check_body(body, maintainer=True))

    def test_no_ticked_box_fails(self) -> None:
        body = GOOD_BODY.replace("- [x] `pytest tests`", "- [ ] `pytest tests`")
        problems = check_pr.check_body(body, maintainer=True)
        self.assertEqual(len(problems), 1)
        self.assertIn("ticked", problems[0])

    def test_crlf_body(self) -> None:
        self.assertEqual(check_pr.check_body(GOOD_BODY.replace("\n", "\r\n"), maintainer=True), [])

    def test_repo_template_fails_until_filled(self) -> None:
        template = (_ROOT / ".github" / "pull_request_template.md").read_text(encoding="utf-8")
        problems = check_pr.check_body(template, maintainer=True)
        self.assertIn("'## What changed' is empty", problems)
        self.assertTrue(any("Related ticket" in p and "LAN-<n>" in p for p in problems))
        self.assertTrue(any("ticked" in p for p in problems))
        self.assertFalse([p for p in problems if "section" in p])


class TestMain(unittest.TestCase):
    def _event(self, tmp: str, **pr: object) -> Path:
        path = Path(tmp) / "event.json"
        path.write_text(json.dumps({"pull_request": pr}), encoding="utf-8")
        return path

    def test_event_pass_and_fail(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            good = self._event(
                tmp,
                title="fix(LAN-173): keep column spaces",
                body=GOOD_BODY,
                user={"login": "Lan-io"},
                author_association="OWNER",
            )
            self.assertEqual(check_pr.main(["--event", str(good)]), 0)
            bad = self._event(tmp, title="Update", body=None, user={"login": "Lan-io"}, author_association="OWNER")
            self.assertEqual(check_pr.main(["--event", str(bad)]), 1)

    def test_dependabot_is_skipped(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            event = self._event(
                tmp,
                title="ci: bump the actions group with 2 updates",
                body="Bumps the actions group.",
                user={"login": "dependabot[bot]"},
                author_association="NONE",
            )
            self.assertEqual(check_pr.main(["--event", str(event)]), 0)

    def test_local_title_and_body_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            body = Path(tmp) / "pr.md"
            body.write_text(GOOD_BODY, encoding="utf-8")
            self.assertEqual(check_pr.main(["--title", "docs(LAN-183): workflow", "--body-file", str(body)]), 0)

    def test_unreadable_event_is_setup_error(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            missing = Path(tmp) / "missing.json"
            self.assertEqual(check_pr.main(["--event", str(missing)]), 2)
            broken = Path(tmp) / "broken.json"
            broken.write_text("{}", encoding="utf-8")
            self.assertEqual(check_pr.main(["--event", str(broken)]), 2)


class TestWorkflow(unittest.TestCase):
    def test_no_run_is_cancelled_by_a_later_event(self) -> None:
        # A cancelled run on the same commit can block the required check (#281).
        workflow = (_ROOT / ".github" / "workflows" / "pr-lint.yml").read_text(encoding="utf-8")
        lines = [line for line in workflow.splitlines() if not line.lstrip().startswith("#")]
        self.assertFalse([line for line in lines if line.startswith("concurrency") or "cancel-in-progress" in line])
        self.assertIn("types: [opened, edited, synchronize, reopened, ready_for_review]", workflow)


if __name__ == "__main__":
    unittest.main()
