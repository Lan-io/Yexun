# Yexun 夜巡

[![CI](https://github.com/Lan-io/Yexun/actions/workflows/ci.yml/badge.svg)](https://github.com/Lan-io/Yexun/actions/workflows/ci.yml)
![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-3776AB)
![Vendors](https://img.shields.io/badge/vendors-Huawei%20%7C%20H3C%20%7C%20DPtech-2ea44f)
![Read-only](https://img.shields.io/badge/device%20access-read--only-orange)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue)](LICENSE)

Read-only, offline network inspection for a small multi-vendor campus network:
nightly SSH collection, deterministic risk analysis, daily reports, and a local web cockpit.

English · [简体中文](README.zh-CN.md)

---

Yexun ("night patrol") checks a network while nobody is watching it. Every night it logs in to
each switch, firewall, load balancer and wireless controller with a read-only account, saves what
the device printed, parses it, scores the risks, and has a report and an asset sheet ready before
the team arrives in the morning. A local web cockpit lets the team browse devices, risks, history
and configuration backups.

It is a working tool for one real network, not a framework or a product. It was built by a
network engineer for their own team, and it has been in daily use since autumn 2026.

> The project was first called **AI-OM-Platform** and was renamed Yexun after the cockpit was
> rebuilt. The Python package is still called `aion`, and older docs and the changelog use the old
> name.

## Screenshots

The cockpit on the public demo host (sanitized data: hostnames, sites and addresses are replaced).

![Cockpit overview](docs/images/cockpit-overview.png)

| Risk ledger | Device fleet |
| --- | --- |
| ![Risk ledger](docs/images/cockpit-risks.png) | ![Device fleet](docs/images/cockpit-fleet.png) |
| **Device record** | **Presentation mode (`/wall`)** |
| ![Device record](docs/images/cockpit-device.png) | ![Presentation mode](docs/images/cockpit-wall.png) |

## Where it runs today

| | |
| --- | --- |
| Network | A campus / metro network of a public-sector IT center |
| Devices | 22, from 3 vendors (Huawei, H3C, DPtech) |
| Production host | One Windows Server 2022 VM; collection, files, index and cockpit all on that host |
| Schedule | Four Windows Task Scheduler jobs, every night since late September 2026 |
| Cockpit access | Office network only, behind nginx (TLS) and an access code |
| Public demo | A separate cloud host serves the same cockpit on a sanitized copy of the data, also behind an access code |

Device models covered by collection and parser tests: Huawei S12700E, S5720 / S5735 series,
USG9560, AC6005; H3C S10506, S9810, S5130S, S5120 EI / SI, SecPath M9006; DPtech LSW6600,
ADX3000.

## What it does

- **Collects, read-only.** A small SSH client of its own (on Paramiko) logs in with public keys
  and strict host-key checking and sends only `display` / `show` commands. A CI test,
  [`tests/test_readonly_commands.py`](tests/test_readonly_commands.py), fails the build if any
  command the code can send starts with any other verb.
- **Keeps the raw output.** What each device printed goes to `raw/`, parsed JSON to `data/`, and
  running configurations to `backups/`, by date and device id. Everything later is computed from
  those files.
- **Parses three vendors.** Parsers are written in-house for each vendor and command set. Each
  vendor is one plugin in a registry (`supports` / `commands` / `parse`), so the collector does no
  per-vendor branching.
- **Scores risk deterministically.** Plain Python rules turn alarms, power, fans, temperature,
  flapping ports, OSPF state, CPU / memory, NTP and missing backups into P0–P3 risks, with filters
  for planned shutdowns, empty optic slots and similar noise. A parse failure is reported as
  "needs checking", never counted as healthy. Rules: [`docs/reporting.md`](docs/reporting.md).
- **Compares days.** New, still-open (for N days) and cleared risks; CPU / memory changes;
  configuration changes against the last non-empty backup, with timestamps and ciphertext noise
  filtered out.
- **Writes the morning report.** `analysis.json`, a printable A4 HTML report (「拂晓简报」,
  "Dawn Brief") and an Excel asset/inspection sheet.
- **Serves a local cockpit.** A React + TypeScript single-page app, built to static files and
  served by a small Python standard-library HTTP server that only answers `GET` and only binds
  `127.0.0.1`. It reads a SQLite index that is rebuilt from the files and can be thrown away at any
  time. Pages: overview, device fleet, risk ledger, timeline, collection jobs, configuration
  backups (month calendar, gated download), architecture, per-device record, and a
  1920×1080 presentation mode (`/wall`). Fonts and charts are bundled; it loads nothing from the
  internet.
- **Builds a sanitized demo.** [`scripts/build_demo_dataset.py`](scripts/build_demo_dataset.py)
  rewrites hostnames, sites, addresses, MACs, serials and account names, then scans every output
  byte for leftovers and refuses to publish if it finds any.

No language model is called at runtime. Collection, parsing, scoring and reports are plain Python,
so the same files always give the same report.

## Architecture

```mermaid
flowchart LR
    DEV["Network devices<br/>Huawei / H3C / DPtech"] -->|"read-only SSH<br/>public key, strict host keys"| COL["Collector<br/>profiles: basic, standard"]
    COL --> RAW["raw/ and backups/<br/>device output as printed"]
    COL --> DATA["data/YYYY-MM-DD/<br/>parsed JSON"]
    DATA --> ANA["Analysis<br/>P0-P3 risks, trends, backup diff"]
    ANA --> REP["reports/YYYY-MM-DD/<br/>analysis.json, HTML report, xlsx"]
    DATA --> IDX["cockpit.sqlite<br/>rebuildable read-only index"]
    REP --> IDX
    IDX --> API["Python stdlib HTTP<br/>127.0.0.1, GET only"]
    API --> UI["Cockpit SPA<br/>React + TypeScript"]
    DATA -.->|"sanitize + leak scan"| DEMO["Cloud demo<br/>nginx 443 + access code"]
```

Nightly batch on the production host:

| Time | Job | Output |
| --- | --- | --- |
| 02:30 | `basic` collection: identity, version, CPU / memory, interfaces, config backup | `raw/`, `backups/`, `data/` |
| 03:30 | `standard` collection: stack / HA, power, fans, temperature, active alarms, log sample, clock / NTP | `data/` |
| 04:00 | Analysis and daily report | `reports/<date>/analysis.json`, `daily_inspection.html` |
| 04:15 | Asset sheet, cockpit index rebuild | `registration.xlsx`, `cockpit.sqlite` |

A cross-process file lock keeps the jobs from overlapping.

## Design choices

- **Read-only, enforced in code.** No configuration commands, no `save`, no remediation. Yexun
  reports and suggests; people decide.
- **Files are the source of truth.** The SQLite index is a cache. Deleting it loses nothing.
- **Small dependency list.** The runtime needs `paramiko`, `PyYAML`, `jinja2` and `openpyxl`.
  No Netmiko, no ntc-templates (they do not cover DPtech or several commands used here), no pandas.
  The production host has no Node.js and needs no internet access.
- **Never skip host-key checks.** Old devices that need legacy SSH algorithms get them per device,
  not globally.

## Quick start (development)

You can run the tests, the type check and the frontend build without any network device.

Requirements: Python 3.11+. Node.js 20+ only if you change `frontend/`.

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt pytest pyright
.venv/bin/python -m pytest tests
.venv/bin/python -m pyright src scripts tests
```

On Windows, use `.venv\Scripts\python.exe` (as [CI](.github/workflows/ci.yml) does). A few
Windows-only tests (file locks, PowerShell wrappers) are skipped on macOS / Linux.

Frontend:

```bash
cd frontend
npm ci
npm run build    # type check, then build to frontend/dist/
npm run dev      # local preview on 127.0.0.1
```

Command-line entry points (each has `--help`): `scripts/collect.py`,
`scripts/generate_daily_report.py`, `scripts/generate_registration.py`,
`scripts/rebuild_cockpit_index.py`, `scripts/serve_cockpit_api.py`,
`scripts/build_demo_dataset.py`.

Collecting from real devices needs a device inventory, a read-only account and SSH keys; see
[`docs/conventions.md`](docs/conventions.md) and [`docs/ops-ssh-hostkeys.md`](docs/ops-ssh-hostkeys.md).

## Repository layout

```text
src/aion/
  ssh/           read-only SSH session layer (Paramiko)
  vendors/       vendor plugin registry
  profiles/      collection profiles and command tables
  parsers/       Huawei / H3C / DPtech parsers
  analysis/      risk engine, cross-day trends, backup continuity
  report/        daily report rendering (Jinja2)
  registration/  Excel asset sheet
  cockpit/       SQLite index, read model, HTTP server
  recovery/      file locks, stage status
  demo/          demo sanitizer, leak scan, access gate
frontend/        cockpit source (React + TypeScript + Vite) and built dist/
scripts/         CLI entry points and Task Scheduler wrappers
deploy/          nginx / systemd / fail2ban / Windows setup templates (no secrets)
docs/            conventions, profiles, risk rules, runbooks
tests/           865 pytest tests; fixtures captured from real devices
```

## How it was built

One network engineer wrote the requirements, reviewed every change and ran it against the real
network. Most of the code was written with AI coding agents (Claude Code, Grok and others),
working under the rules in [`AGENTS.md`](AGENTS.md): read-only commands only, no guessed device
data, tests and type check green before every pull request, and the status board and changelog
updated with each ticket. About 320 commits and 168 pull requests since August 2026; the full
history is in [`CHANGELOG.md`](CHANGELOG.md).

Test fixtures are real device output. Public IP addresses in them are replaced with
documentation ranges (RFC 5737); vendor manuals used during development are not in the repository.

## Limitations

- Three vendors, and only the models listed above have been tested.
- Deployment is Windows-first (Task Scheduler, PowerShell wrappers). The code itself runs on
  macOS / Linux, but there is no Linux scheduling setup.
- It inspects once a night. It is not real-time monitoring and does not replace Zabbix or an NMS.
- No topology view. The planned `deep` profile (routing tables, BGP, NAT sessions, optical power)
  is not implemented.
- The cockpit and reports are in Chinese only.
- Rules and thresholds fit this one network; another network would need its own inventory and
  probably its own tuning.

## Roadmap

- **Phase 6 (now):** hardening and handover: production host migration, program / data root
  split, offline license check, batch fault tolerance, SSH robustness.
- **Phase 7 (planned):** a local knowledge base built from vendor manuals, and an offline
  private model to help analyse hard faults. The nightly batch will stay model-free.

## Documentation

| Document | Contents |
| --- | --- |
| [`PROJECT.md`](PROJECT.md) | Goals, architecture, phases |
| [`PROGRESS.md`](PROGRESS.md) | Current status board |
| [`CHANGELOG.md`](CHANGELOG.md) | Per-ticket change history |
| [`docs/profiles.md`](docs/profiles.md) | What each collection profile runs and when it counts as success |
| [`docs/reporting.md`](docs/reporting.md) | Risk rules, scoring, trends, backup comparison |
| [`docs/conventions.md`](docs/conventions.md) | Directory layout, CLI, encoding rules |
| [`docs/ops-cloud-demo.md`](docs/ops-cloud-demo.md) | How the sanitized demo is built and gated |
| [`AGENTS.md`](AGENTS.md) | Rules for the coding agents that work on this repository |

Most project documents are written in Chinese.

## License

[MIT](LICENSE). The bundled fonts in `frontend/src/assets/fonts/` (Noto Serif SC subsets and
Yexun Mono, a renamed IBM Plex Mono subset) are under the SIL Open Font License 1.1; see the
license files next to them.
