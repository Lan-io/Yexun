# Yexun 夜巡

[![CI](https://github.com/Lan-io/Yexun/actions/workflows/ci.yml/badge.svg)](https://github.com/Lan-io/Yexun/actions/workflows/ci.yml)
![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-3776AB)
![Vendors](https://img.shields.io/badge/vendors-Huawei%20%7C%20H3C%20%7C%20DPtech-2ea44f)
![Read-only](https://img.shields.io/badge/device%20access-read--only-orange)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue)](LICENSE)

Read-only, offline inspection for multi-vendor campus networks: nightly SSH collection,
deterministic risk analysis, daily reports and a local web cockpit.

English · [简体中文](README.zh-CN.md)

![Yexun cockpit overview](docs/images/cockpit-overview.webp)

## Overview

Yexun collects device state over read-only SSH every night, keeps the raw device output, parses it
with vendor-specific parsers and evaluates it against deterministic risk rules. The results are
delivered as a printable daily report, an Excel asset register and a read-only web cockpit. No
language model is involved in collection, risk evaluation or reporting: the same input files always
produce the same report. An optional job (off by default, Phase 7) that runs once a day at 13:00 (an administrator can also start it from the cockpit) can ask a self-hosted model on the
local network for read-only commentary, shown separately in the cockpit and never fed back into risk or reports.

The system has been in nightly production use since September 2026.

| Aspect | Details |
| --- | --- |
| Scope | 22 devices from 3 vendors on the campus and metro network of a public-sector IT center |
| Host | A single Windows Server 2022 VM runs collection, file store, index and cockpit; no internet access required |
| Schedule | One sequential nightly batch in Windows Task Scheduler, four stages in order |
| Access | Office network only, through nginx (TLS) and personal accounts |
| Public demo | A separate cloud host serves the same cockpit on sanitized data, also behind an access code |

> Formerly **AI-OM-Platform**. The Python package is still named `aion`, and older documents and
> changelog entries use the former name.

## Features

- **Read-only collection.** An in-house SSH client built on Paramiko authenticates with public keys
  and verifies host keys strictly. Only `display` / `show` commands are permitted:
  [`tests/test_readonly_commands.py`](tests/test_readonly_commands.py) fails CI if any command the
  code can send starts with another verb.
- **Raw evidence retention.** Device output is stored verbatim in `raw/`, parsed results in
  `data/` and running configurations in `backups/`, organized by date and device ID. Every
  downstream result is derived from these files.
- **Vendor plugins.** Each vendor registers `supports`, `commands` and `parse` in a plugin
  registry, so the collector contains no vendor-specific branches. Parsers are written in-house for
  each vendor and command.
- **Deterministic risk engine.** Rules map alarms, power supplies, fans, temperature, interface
  flapping, OSPF state, CPU and memory, NTP and missing backups to P0–P3 risks. Planned shutdowns,
  empty optic slots and similar noise are filtered out. A parse failure is reported as "needs
  verification" and never counted as healthy. Rules are documented in
  [`docs/reporting.md`](docs/reporting.md).
- **Day-over-day comparison.** New, persisting (with age in days) and resolved risks; CPU and
  memory changes; configuration diffs against the last non-empty backup, with timestamps and
  re-encrypted secrets ignored.
- **Daily deliverables.** `analysis.json`, a printable A4 HTML report (「拂晓简报」, Dawn Brief)
  and an Excel asset register.
- **Read-only cockpit.** A dark-first React + TypeScript single-page application, served as static
  files by a Python standard-library HTTP server that binds to `127.0.0.1`, queues requests cleanly
  for concurrent viewers, and answers `GET` only. It reads a SQLite index rebuilt from the file
  store. Pages: overview (with an interactive chassis front-panel port map backed by full-port
  collection), one per device, risks (with 30-night per-risk history), history, collection,
  configuration backups (30 nights at a glance, downloads for administrators only), Q&A,
  architecture (interactive 3D view with automatic 2D static fallback when no GPU / WebGL 2 is
  available), and for administrators holds (`config/holds/risk-holds.yaml` on the machine) and
  accounts with the audit. Optional local AI commentary (`briefing-v3` prioritizing whom to handle
  first while skipping held risks, log triage, config diff/baseline explanations, fault guidance
  cards, and an admin manual trigger) is shown separately as "for reference only". Access uses
  personal accounts with roles, optional TOTP second factor and RADIUS login (off by default);
  the access-code gate stays for the public demo and as rollback. Fonts and chart code are
  bundled, so the cockpit loads nothing from the internet.
- **Sanitized demo data.** [`scripts/build_demo_dataset.py`](scripts/build_demo_dataset.py)
  replaces hostnames, sites, addresses, MAC addresses, serial numbers and account names, then scans
  every output file for leftover identifiers and refuses to publish on any match.

## Architecture

![Yexun architecture](docs/images/architecture.svg)

The file store is the system of record. Analysis, reports and the cockpit index are derived from
it and can be regenerated for any past date without contacting a device.

| Step | Job | Output |
| --- | --- | --- |
| 1, at 02:30 | `basic` collection: identity, version, CPU / memory, interfaces, configuration backup | `raw/`, `backups/`, `data/` |
| 2 | `standard` collection: stacking / HA, power, fans, temperature, active alarms, log sample, clock / NTP | `data/` |
| 3 | Analysis and daily report | `reports/<date>/analysis.json`, `daily_inspection.html` |
| 4 | Asset register, cockpit index rebuild | `registration.xlsx`, `cockpit.sqlite` |

One entry script runs the four steps in order; each starts when the previous one ends. A cross-process file
lock ensures that only one job runs at a time.

## Design principles

- **Read-only by construction.** No configuration commands, no `save`, no automated remediation.
  Yexun reports and recommends; operators decide.
- **Files as the system of record.** The SQLite index is a derived cache. Deleting it loses no
  data.
- **Minimal runtime dependencies.** `paramiko`, `PyYAML`, `Jinja2`, `openpyxl` and `cryptography`
  (platform-state AES-256-GCM backups). Netmiko,
  ntc-templates and pandas are not used; ntc-templates has no DPtech templates and does not cover
  several of the commands used here. The production host needs neither Node.js nor internet
  access.
- **Strict host-key verification.** Legacy SSH algorithms are enabled per device for older
  hardware, never globally, and host-key checks are never skipped.

## Supported platforms

| Vendor | Models | Device roles |
| --- | --- | --- |
| Huawei | S12700E, S5720 / S5735 series, USG9560, AC6005 | Switch, firewall, WLAN controller |
| H3C | S10506, S9810, S5130S, S5120 EI / SI, SecPath M9006 | Switch, firewall |
| DPtech | LSW6600, ADX3000 | Switch, application delivery controller |

All listed models run in nightly production collection, and most series are covered by parser
regression tests built from captured device output. Other models of the same vendors may work
but have not been validated.

## Getting started

The test suite, type check and frontend build run without access to any network device.

### Requirements

- Python 3.11 or later
- Node.js 22.18 or later, only for changes under `frontend/` (the frontend tests import TypeScript directly)

### Install and test

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt pytest pyright pymarkdownlnt
.venv/bin/python -m pytest tests
.venv/bin/python -m pyright src scripts tests
.venv/bin/python scripts/lint_markdown.py
```

The suite currently includes about 1,900 pytest tests covering read-only command enforcement, module
import boundaries, three-vendor parsers, the risk engine, reporting, cockpit APIs, auth/Q&A and the
demo sanitizer, alongside about 290 frontend unit tests, nginx dual-mode `web-stack` tests, and
4-browser Playwright E2E checks (`browsers`). On Windows, use `.venv\Scripts\python.exe`, as
[CI](.github/workflows/ci.yml) does. Windows-only tests (file locks, PowerShell wrappers) are
skipped on macOS and Linux.

### Frontend

```bash
cd frontend
npm ci
npm test         # unit tests (node --test)
npm run build    # type check, then build to frontend/dist/
npm run dev      # development server on 127.0.0.1
```

### Command-line tools

| Command | Purpose |
| --- | --- |
| `scripts/collect.py` | Collect a profile from the devices in the inventory |
| `scripts/generate_daily_report.py` | Build `analysis.json` and the HTML report for a date |
| `scripts/generate_registration.py` | Build the Excel asset register for a date |
| `scripts/rebuild_cockpit_index.py` | Rebuild the cockpit SQLite index from the file store |
| `scripts/serve_cockpit_api.py` | Serve the cockpit and its read-only API on `127.0.0.1` |
| `scripts/backup_platform_state.py` | Encrypt, verify, restore and rotate keys for platform-state backups |
| `scripts/build_demo_dataset.py` | Produce a sanitized dataset for the public demo |
| `scripts/build_sample_dataset.py` | Build a sample data root from the test fixtures, without devices |

Each command supports `--help`.

### Configuration

Copy `config/settings.example.yaml` to `config/settings.yaml` (gitignored). It covers SSH timeouts,
data paths, retention, risk thresholds and the owner notice printed on reports. Collecting from
real devices also requires a device inventory, a read-only account and SSH keys. Copy
[`docs/device-inventory.example.json`](docs/device-inventory.example.json) to
`config/device-inventory.json` (gitignored) and fill in your own devices; see
[`docs/conventions.md`](docs/conventions.md) and
[`docs/ops-ssh-hostkeys.md`](docs/ops-ssh-hostkeys.md).

### Try the cockpit without devices

A fresh clone contains no collected data. `scripts/build_sample_dataset.py` builds a small sample
data root from the captured device output in [`tests/fixtures/`](tests/fixtures/): it replays that
output through the real collector, then builds the daily reports, the registration workbook and
the cockpit index. No network device, SSH key or Node.js is needed (the built frontend is
committed).

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python scripts/build_sample_dataset.py --out sample-data
AION_DATA_ROOT=sample-data .venv/bin/python scripts/serve_cockpit_api.py
```

Then open <http://127.0.0.1:8766/>. On Windows PowerShell, serve with
`$env:AION_DATA_ROOT = "sample-data"; .venv\Scripts\python.exe scripts\serve_cockpit_api.py`.
Use `AION_DATA_ROOT` rather than `--root`, which would also look for the frontend inside the data root.

The sample covers five devices (three Huawei, two DPtech) over the last seven days. Hostnames and
addresses are placeholders, configuration backups are placeholder text, and every day replays the
same output, so trends are flat. Commands without a captured fixture are shown as failed, not as
healthy. H3C has no basic fixtures and is not included. The cockpit marks the data as `SAMPLE`.

## Screenshots

The pictures show invented data of 22 devices, with a few faults, so that every kind of state is in them.
Hostnames and addresses are placeholders. The [sample data root](#try-the-cockpit-without-devices) of a
fresh clone shows the same pages with five devices.

| Risks | Device |
| --- | --- |
| ![One risk on its device](docs/images/cockpit-risks.webp) | ![Device page](docs/images/cockpit-device.webp) |

| Collection of one night | Architecture |
| --- | --- |
| ![Collection sessions of one night](docs/images/cockpit-collection.webp) | ![Architecture in space](docs/images/cockpit-architecture.webp) |

## Project layout

```text
src/aion/
  ssh/           read-only SSH session layer (Paramiko)
  vendors/       vendor plugin registry
  profiles/      collection profiles and command tables
  parsers/       Huawei / H3C / DPtech parsers
  analysis/      risk engine, cross-day trends, backup continuity
  report/        daily report rendering (Jinja2)
  registration/  Excel asset register
  cockpit/       SQLite index, read model, HTTP server
  auth/          personal cockpit accounts: passwords, TOTP, RADIUS, sessions, audit
  assist/        model side-commentary and Q&A (checks, queue, routing)
  recovery/      file locks, stage status
  backup/        encrypted platform-state backup, verify, restore, key rotation
  demo/          demo sanitizer, leak scan, access gate
frontend/        cockpit source (React + TypeScript + Vite) and built dist/
scripts/         command-line tools and Task Scheduler wrappers
deploy/          nginx / systemd / fail2ban / Windows setup templates (no secrets)
docs/            conventions, profiles, risk rules, runbooks
tests/           pytest suite; fixtures captured from real devices
```

## Development process

A single network engineer defines the requirements, reviews every change and validates it on the
production network. Most of the code is written with AI coding agents (Claude Code, Grok and
others) under the rules in [`AGENTS.md`](AGENTS.md): read-only commands only, no fabricated device
data, tests and type checks passing before every pull request, and the status board and changelog
updated with each ticket. The full change history is in [`CHANGELOG.md`](CHANGELOG.md).

Test fixtures are captured device output. Public IP addresses in them are replaced with RFC 5737
documentation ranges. Vendor manuals consulted during development are not distributed with the
repository.

## Limitations

- Three vendors are supported, and only the models listed above have been validated.
- Deployment targets Windows (Task Scheduler, PowerShell wrappers). The code runs on macOS and
  Linux, but no Linux scheduling setup is provided.
- Inspection runs once per night. Yexun is not a real-time monitoring system and does not replace
  Zabbix or an NMS.
- There is no topology view. The planned `deep` profile (routing tables, BGP, NAT sessions, optical
  power) is not implemented.
- The cockpit and reports are available in Chinese only.
- Rules and thresholds are tuned for one network. Another deployment needs its own inventory and
  likely its own thresholds.

## Roadmap

- **Phase 6 (complete, December 2026): hardening and handover.** Production host migration, separation of program
  and data roots, offline license check, batch fault tolerance, SSH robustness.
- **Phase 7 (in progress, from December 2026): configuration analysis, fault guidance and local model assistance.**
  Configuration diffs between backup days and deterministic baseline checks; an optional job that runs once a day
  at 13:00 (administrators can also run it from the cockpit), off by default, that sends tiered, pseudonymized data to a self-hosted OpenAI-compatible model and shows its checked
  answers as "for reference only" commentary and fault guidance cards in the cockpit; a Q&A page that answers
  from the platform's own documents and inspection data. Only locally deployed, non-internet models are used;
  the nightly pipeline, risk levels and reports stay model-free.

## Documentation

| Document | Contents |
| --- | --- |
| [`PROJECT.md`](PROJECT.md) | Goals, architecture, phases |
| [`PROGRESS.md`](PROGRESS.md) | Current status board |
| [`CHANGELOG.md`](CHANGELOG.md) | Change history by ticket |
| [`docs/profiles.md`](docs/profiles.md) | Commands per collection profile and success criteria |
| [`docs/reporting.md`](docs/reporting.md) | Risk rules, scoring, trends, backup comparison |
| [`docs/conventions.md`](docs/conventions.md) | Directory layout, CLI, encoding rules |
| [`docs/assist.md`](docs/assist.md) | Phase 7 model commentary and Q&A: model hosts, data tiers, queue, display |
| [`docs/accounts.md`](docs/accounts.md) | Cockpit personal accounts: roles, lockout, TOTP, RADIUS, audit |
| [`DESIGN.md`](DESIGN.md) | Cockpit visual design system and layout guidelines |
| [`docs/cockpit-guide.md`](docs/cockpit-guide.md) | Cockpit page guide and navigation reference |
| [`docs/ops-cloud-demo.md`](docs/ops-cloud-demo.md) | Building, publishing and gating the sanitized demo |
| [`CONTRIBUTING.md`](CONTRIBUTING.md) | Development setup, ground rules, pull requests |
| [`SECURITY.md`](SECURITY.md) | Reporting vulnerabilities; read-only and SSH security design |
| [`AGENTS.md`](AGENTS.md) | Rules for the coding agents that work on this repository |

Most project documents are written in Chinese.

## License

Released under the [MIT License](LICENSE). The fonts bundled in `frontend/src/assets/fonts/`
(Yexun Mono, a renamed IBM Plex Mono subset, Noto Sans SC, Host Grotesk and Hedvig Letters Serif)
are licensed under the SIL Open Font License 1.1; see the license files in that directory.
