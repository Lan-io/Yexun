# Contributing to Yexun

Yexun (夜巡) is a read-only, offline inspection tool for multi-vendor network devices: nightly SSH
collection, deterministic risk analysis, daily reports and a local web cockpit. Thank you for
taking the time to improve it.

## Before you start

- Search the [existing issues](https://github.com/Lan-io/Yexun/issues) before opening a new one.
- Report security problems privately, as described in [`SECURITY.md`](SECURITY.md), not in a
  public issue.
- Follow the [Code of Conduct](CODE_OF_CONDUCT.md) in issues, pull requests and reviews.
- For anything larger than a small fix, open an issue first so the approach can be agreed.

## Development setup

The test suite, type check and frontend build run without access to any network device.
Requirements: Python 3.11 or later; Node.js 22.18 or later for changes under `frontend/`.

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt pytest pyright pymarkdownlnt
.venv/bin/python -m pytest tests
.venv/bin/python -m pyright src scripts tests
.venv/bin/python scripts/lint_markdown.py
```

On Windows, use `.venv\Scripts\python.exe`. The deployment target and
[CI](.github/workflows/ci.yml) are Windows; Windows-only tests (file locks, PowerShell wrappers)
are skipped on macOS and Linux, so CI is the final check for them.

Frontend:

```bash
cd frontend
npm ci
node --test "tests/*.test.mjs"
npm run build
```

`frontend/dist/` is committed because the production host runs no Node.js. If you change anything
under `frontend/src/`, rebuild and commit `frontend/dist/` in the same pull request.

## Ground rules

These come from [`AGENTS.md`](AGENTS.md), which holds the full set:

- Device access is read-only. Collection may only send vendor read-only commands; the guard is
  `tests/test_readonly_commands.py`. Do not loosen it to make a command pass.
- Host-key verification stays on.
- Do not add Netmiko or ntc-templates. Any other new dependency needs a short review in the pull request:
  license, maintenance, known vulnerabilities, a pinned version, and offline installation on the Windows host.
- Vendor differences go through the vendor plugin and parser layers, not hard-coded branches.
- Do not commit runtime data (`raw/`, `data/`, `logs/`, `temp/`, `backups/`, `reports/`), device
  inventories, credentials or keys.
- Do not paste or fabricate device output. Parser changes are tested against the captured fixtures
  in `tests/fixtures/`; replace public addresses with RFC 5737 ranges.
- Changes in a module come with tests for that module. Do not edit or delete tests to make a
  failure go away.

## Pull requests

- One pull request does one thing.
- Describe what changed and how you verified it: the commands you ran and their results.
- Tests, type check and Markdown lint must pass; CI runs them on every pull request.
- External contributors do not need to edit `PROGRESS.md` or `CHANGELOG.md`; the maintainer
  updates them when merging.
- Maintainers track work in Linear (`LAN-xxx`). A maintainer pull request says `Fixes LAN-xxx`
  or `Refs LAN-xxx` in its description; the rules are in
  [`docs/conventions.md`](docs/conventions.md) under “Linear 票据与 PR”.
- Pull request titles follow `<type>(<scope>): <summary>`, for example
  `fix(parsers): keep column spaces in raw output`, and the description fills in every section of
  the template. The `pr-lint` check enforces both; an external contributor may link a GitHub issue
  (`Fixes #<n>`) instead of a Linear ticket. Details: `docs/conventions.md` under “开发流程”.
