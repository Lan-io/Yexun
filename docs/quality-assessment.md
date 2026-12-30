# Quality Assessment & SQLite v4 Schema (LAN-282)

`aion.quality` computes deterministic, offline 7-dimension collection and parsing quality metrics per `(collection_date, device_id, profile)` and writes the independent sidecar `reports/YYYY-MM-DD/quality.json` plus the SQLite v4 `quality_day` and `quality_device` tables.

It never modifies `analysis.json`, `risk_engine.py`, P0–P3 semantics, healthy-device rate, or device scores. Quality evaluation or write failures never block formal daily reports, registration workbooks, or core cockpit index tables.

---

## 1. Observation Unit, Separation, and Grouping

- **Observation unit**: `(collection_date, device_id, profile)`.
- **Profile separation**: `basic` and `standard` are never merged at device, group, or day level.
- **Grouping**: `(profile, vendor, model, software_version)`. Missing values (or `software_version` not proven `"device"` via `identity.json.field_sources`) fall into the explicit `"unknown"` bucket; no values are guessed.
- **Pooled aggregation**: Group and day rates are always pooled (`sum(numerator) / sum(denominator)`), never simple averages of device rates. When pooled `denominator == 0`, `status = "not_evaluated"` and `rate = null`.

---

## 2. Seven Dimensions

| # | Dimension Key | Numerator | Denominator | Exclusions & Attribution | `not_evaluated` Conditions |
| --- | --- | --- | --- | --- | --- |
| 1 | `collection_success` | `1` if `summary_<profile>.json` row is `ok` (or fallback `meta_<profile>.json` `success == true`) | `1` if attempted (`ok` / `fail`) | `skipped`, `not_attempted`, `disabled`, `profile_not_applicable` | `no_collection_evidence`, `meta_corrupt`, or excluded |
| 2 | `command_success` | Commands in `meta_<profile>.json` with `ok == true` | Commands excluding `confirmed_unsupported` | `confirmed_unsupported` excluded; `rejected_unconfirmed` stays in denominator as failure (`rejected_unconfirmed_count`) | `meta_missing`, `meta_corrupt`, `no_command_records`, `all_commands_excluded`, or skipped |
| 3 | `output_completeness` | Verifiable `ok` commands with raw file present, `stat.st_size == meta.bytes` (0-byte valid outputs count as complete), and `truncated != true` | Verifiable `ok` commands (`bytes` int and `command` present) | Failed and `confirmed_unsupported` commands excluded | `raw_expired` (when `raw/<day>/<id>/` is absent; does not affect dims 4–7), `no_successful_commands`, `meta_missing`, `meta_bytes_missing` |
| 4 | `parse_success` | Evaluated `SectionDiag` rows with status `ok` or `field_missing` | Evaluated rows (`ok + field_missing + parse_partial + parse_failed`) | `not_evaluated` sections attributed by upstream note (`confirmed_unsupported`, `rejected_unconfirmed`, `command_failed`, `not_collected`, `blank_output`, `no_alarm_command_for_vendor`) and never counted as `parse_failed`; any `ok`/`field_missing` row with `unknown_lines > 0` or `unknown_tokens` is downgraded to `parse_partial` | `diagnostics_missing` (legacy pre-LAN-281 days), `diagnostics_corrupt`, `upstream_not_collected`, `all_sections_not_evaluated` |
| 5 | `field_coverage` | Core contract fields present in structured JSON (numeric `0` is valid; valid empty collections require diagnostic proof such as `valid_empty_response`, `explicit_no_alarm`, `standalone_no_stack`, or `time_filter == "parsed"`; `parse_failed` default zeros are rejected; `identity.field_sources == "inventory"` is excluded from coverage and recorded in `inventory_fallback_fields`) | Core fields across evaluated sections in the declarative `(vendor, profile, device_type)` field contract | `not_evaluated` sections excluded (`section_not_evaluated`); command-level fallbacks remain covered and are surfaced in `command_fallback_fields` | `field_contract_unavailable` (no explicit contract; never inferred unsupported), `diagnostics_missing`, `diagnostics_corrupt`, `upstream_not_collected`, `no_evaluated_sections` |
| 6 | `unknown_content` | `sum(unknown_lines)` across evaluated sections with `candidate_lines > 0` | `sum(candidate_lines)` across evaluated sections with `candidate_lines > 0` | `not_evaluated` sections and `candidate_lines == 0` sections excluded from ratio; controlled `unknown_tokens` (LAN-281 allowlist) are still aggregated | `no_candidate_lines`, `diagnostics_missing`, `diagnostics_corrupt`, `upstream_not_collected` |
| 7 | `capability_coverage` | Applicable contract sections that reached an evaluated parse status (`ok`, `field_missing`, `parse_partial`, `parse_failed`) | Declared contract sections minus vendor-excluded sections (`DPtech standard alarms`) and `confirmed_unsupported` sections | `confirmed_unsupported` and vendor-excluded sections excluded; `rejected_unconfirmed`, failed commands, and uncollected eligible devices stay in denominator as uncovered (`0 / N`) | `capability_contract_unavailable` (unknown vendor or DPtech standard with unknown `device_type`), `diagnostics_missing` (legacy collected pre-LAN-281 days), `diagnostics_corrupt`, `all_capabilities_excluded`, or skipped/inapplicable profile |

---

## 3. Sidecar `reports/YYYY-MM-DD/quality.json` and Privacy Boundary

- Produced atomically by `generate_daily_report()` via `aion.quality.write_day_quality()` alongside `analysis.json`.
- Contains only `schema_version`, `date`, `generated_at`, `device_id`, grouping keys (`vendor`, `model`, `software_version`, `device_type` or `"unknown"`), controlled status/reason/token allowlists, safe snake_case section/field identifiers, and numeric counts/rates.
- Never stores raw CLI output, hostnames, management IPs, MACs, serial numbers, port descriptions, usernames, credentials, or local filesystem paths.
- `aion.demo.sanitize` includes `reports/<day>/quality.json` in demo dataset builds, filters status/reason/token/identifier fields through strict allowlists, and verifies zero leaks via `scan_for_leaks()`.

---

## 4. SQLite v3 to v4 One-Time Schema Upgrade

`data/cockpit.sqlite` upgrades once in Phase 8 from `SCHEMA_VERSION = "3"` to `"4"`, leaving existing `day_index` and `device_index` columns untouched and declaring five new tables:

| Table | Primary Key | Populated In | Purpose |
| --- | --- | --- | --- |
| `quality_day` | `(day, profile)` | LAN-282 | Pooled daily & group 7-dimension quality summary |
| `quality_device` | `(day, device_id, profile)` | LAN-282 | Per-device 7-dimension quality rows and controlled details |
| `device_metrics` | `(day, device_id)` | Reserved (LAN-283 / LAN-285) | Numeric device telemetry & backup status facts (empty in LAN-282) |
| `risk_facts` | `(day, device_id, code, port)` | Reserved (LAN-283 / LAN-285) | Normalized daily risk & trend facts (empty in LAN-282; `port` defaults to `''`) |
| `port_transitions` | `(day, device_id, port, transition_type)` | Reserved (LAN-284) | Day-over-day port state/error transitions (empty in LAN-282) |

### Upgrade and Backfill Mechanics

- Reuses LAN-275 atomic rebuild: `index_write_lock` → temporary SQLite database → `_ensure_schema` (rejects downgrade if DB version > 4) → backfill → `_verify_schema_version` (verifies `version == '4'` and all required tables) → WAL settle (`PRAGMA wal_checkpoint(TRUNCATE)` + `PRAGMA journal_mode=DELETE` + `PRAGMA integrity_check`) → atomic `os.replace`.
- Any failure prior to `os.replace` removes the temporary DB and leaves the live v3 database byte-for-byte intact and readable; re-running `scripts/rebuild_cockpit_index.py --all-days` retries cleanly.
- Read-only paths (`open_index_readonly`, `cockpit.queries`, `cockpit.read_model`, `recovery.state`, dry-run prune) never invoke `_ensure_schema` and never mutate a v3 database.
- Index population prefers existing valid `reports/<day>/quality.json` (preserving measured `output_completeness` after `raw/` expires or in demo roots) and falls back to on-the-fly `evaluate_day()` over `data/<day>/` for historical backfill without modifying files on disk.
