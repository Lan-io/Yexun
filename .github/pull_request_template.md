<!-- Title: <type>(LAN-<n>): <summary>. Fill in each section; the pr-lint check reads them. One pull request does one thing. Rules: docs/conventions.md (开发流程). -->

<!-- pyml disable-next-line md041 -->
## What changed

## Related ticket

<!-- `Fixes LAN-xxx` closes the Linear ticket on merge; `Refs LAN-xxx` or `Part of LAN-xxx` links without closing. Outside contributors: `Fixes #<issue>`. -->

Fixes LAN-xxx

## How it was verified

- [ ] `pytest tests`
- [ ] `pyright src scripts tests`
- [ ] `scripts/lint_markdown.py`
- [ ] Frontend: `node --test "tests/*.test.mjs"` and `npm run build`, with `frontend/dist/` committed (only if `frontend/` changed)

Commands run and their results:

## Scope

- [ ] Documentation or tests only
- [ ] No change to device commands, host-key checks or collection behavior
