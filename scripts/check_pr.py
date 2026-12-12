"""Check a pull request's title and description against the project conventions.

Rules live in ``docs/conventions.md`` (开发流程 and Linear 票据与 PR). This script
only enforces them; change the doc first, then this file and its tests.

Checks:

- Title: ``<type>(<scope>): <summary>`` with a known type; scope optional.
- Ticket: ``Fixes`` / ``Refs`` / ``Part of LAN-<n>`` in the description. Outside
  contributors (not owner, member or collaborator) may link a GitHub issue
  (``Fixes #<n>``) instead.
- Template: the four headings of ``.github/pull_request_template.md`` are present,
  "What changed" and "Related ticket" are not empty, and at least one
  verification box is ticked.

Dependabot pull requests are skipped: their title and body are generated.

Usage:

- CI: ``python scripts/check_pr.py --event "$GITHUB_EVENT_PATH"``
- Before opening a PR: ``python scripts/check_pr.py --title "docs(LAN-1): ..." --body-file pr.md``

Exit code: 0 pass or skipped, 1 findings, 2 setup error.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import NamedTuple

TYPES = (
    "feat",
    "fix",
    "docs",
    "test",
    "refactor",
    "perf",
    "ci",
    "build",
    "deps",
    "sec",
    "chore",
    "revert",
)
MAX_TITLE = 100
SECTIONS = ("What changed", "Related ticket", "How it was verified", "Scope")
NON_EMPTY = ("What changed", "Related ticket")
SKIP_AUTHORS = frozenset({"dependabot[bot]"})
MAINTAINER_ASSOCIATIONS = frozenset({"OWNER", "MEMBER", "COLLABORATOR"})

_TITLE_RE = re.compile(r"^(?P<type>[a-z]+)(?:\((?P<scope>[^()\s][^()]*)\))?!?: (?P<summary>\S.*)$")
_COMMENT_RE = re.compile(r"<!--.*?-->", re.DOTALL)
_HEADING_RE = re.compile(r"^##[ \t]+(?P<name>.+?)[ \t]*#*[ \t]*$", re.MULTILINE)
_LINEAR_RE = re.compile(r"\b(?:fixes|refs|part of)[ \t]+LAN-\d+\b", re.IGNORECASE)
_GITHUB_ISSUE_RE = re.compile(r"\b(?:fixes|refs|part of)[ \t]+#\d+\b", re.IGNORECASE)
_TICKED_RE = re.compile(r"^[ \t]*[-*][ \t]+\[[xX]\]", re.MULTILINE)


class PullRequest(NamedTuple):
    title: str
    body: str
    author: str = ""
    association: str = "OWNER"


def check_title(title: str) -> list[str]:
    title = title.strip()
    match = _TITLE_RE.match(title)
    if match is None:
        return [
            f"title {title!r} does not match '<type>(<scope>): <summary>', "
            "for example 'fix(LAN-123): keep column spaces in raw output'"
        ]
    problems: list[str] = []
    if match.group("type") not in TYPES:
        problems.append(f"title type {match.group('type')!r} is not one of: {', '.join(TYPES)}")
    if len(title) > MAX_TITLE:
        problems.append(f"title is {len(title)} characters; keep it within {MAX_TITLE}")
    return problems


def split_sections(body: str) -> dict[str, str]:
    """Map each ``## heading`` to its text, with HTML comments removed."""
    text = _COMMENT_RE.sub("", body.replace("\r\n", "\n"))
    sections: dict[str, str] = {}
    matches = list(_HEADING_RE.finditer(text))
    for index, match in enumerate(matches):
        end = matches[index + 1].start() if index + 1 < len(matches) else len(text)
        sections[match.group("name").strip()] = text[match.end() : end].strip()
    return sections


def check_body(body: str, *, maintainer: bool) -> list[str]:
    problems: list[str] = []
    sections = split_sections(body)
    for name in SECTIONS:
        if name not in sections:
            problems.append(
                f"description has no '## {name}' section; open the PR with the template "
                "(gh pr create --body-file, not --body)"
            )
    for name in NON_EMPTY:
        if name in sections and not sections[name]:
            problems.append(f"'## {name}' is empty")

    ticket_text = sections.get("Related ticket", "")
    if not _LINEAR_RE.search(ticket_text):
        if maintainer:
            problems.append("'## Related ticket' needs 'Fixes LAN-<n>', 'Refs LAN-<n>' or 'Part of LAN-<n>'")
        elif not _GITHUB_ISSUE_RE.search(ticket_text):
            problems.append("'## Related ticket' needs 'Fixes #<issue>' or 'Refs #<issue>'")

    verified = sections.get("How it was verified")
    if verified is not None and not _TICKED_RE.search(verified):
        problems.append("'## How it was verified' has no ticked box; tick the checks you ran")
    return problems


def check_pull_request(pr: PullRequest) -> list[str]:
    if pr.author in SKIP_AUTHORS:
        return []
    maintainer = pr.association.upper() in MAINTAINER_ASSOCIATIONS
    return check_title(pr.title) + check_body(pr.body, maintainer=maintainer)


def load_event(path: Path) -> PullRequest:
    event = json.loads(path.read_text(encoding="utf-8"))
    pr = event["pull_request"]
    return PullRequest(
        title=pr.get("title") or "",
        body=pr.get("body") or "",
        author=(pr.get("user") or {}).get("login") or "",
        association=pr.get("author_association") or "NONE",
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    parser.add_argument("--event", type=Path, help="GitHub pull_request event JSON (GITHUB_EVENT_PATH)")
    parser.add_argument("--title", help="pull request title, for a local check")
    parser.add_argument("--body-file", type=Path, help="file holding the pull request description")
    args = parser.parse_args(argv)

    try:
        if args.event is not None:
            pr = load_event(args.event)
        elif args.title is not None and args.body_file is not None:
            pr = PullRequest(title=args.title, body=args.body_file.read_text(encoding="utf-8"))
        else:
            parser.error("give --event, or --title together with --body-file")
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(f"check_pr: cannot read the pull request: {exc}", file=sys.stderr)
        return 2

    if pr.author in SKIP_AUTHORS:
        print(f"check_pr: skipped ({pr.author})")
        return 0
    problems = check_pull_request(pr)
    if not problems:
        print("check_pr: title, ticket and template OK")
        return 0
    for problem in problems:
        print(f"::error::{problem}")
    print(f"check_pr: {len(problems)} problem(s). Rules: docs/conventions.md (开发流程).", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
