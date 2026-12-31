# Device Health Trends, Risk Recurrence & Config Correlations (LAN-283 / LAN-285)

`aion.intelligence` provides deterministic, pure-stdlib **Auxiliary Insights** built on top of the SQLite v4 tables (`device_metrics`, `risk_facts`) pre-declared by LAN-282.

It never modifies `SCHEMA_VERSION` (`"4"`), `risk_engine.py`, `analysis.json`, P0–P3 risk severities, healthy-device rate, formal `device_score`, or risk holds. Every insight carries `insight_type` and `signal_strength` (`"info"` or `"attention"` only).

---

## 1. SQLite v4 Index Population (`cockpit/index.py`)

Populated inside the existing `rebuild_day()` / `--all-days` / v3→v4 backfill pipeline (reusing `index_write_lock`, temp-DB atomic replace, and DELETE journal settle):

- **`device_metrics`** `(day, device_id)`: structured telemetry from `data/<day>/<id>/*.json` and `reports/<day>/analysis.json`. Missing or invalid values remain SQL `NULL` (never coerced to `0`). `device_score` reuses `inspected[].device_score` or `aion.health.device_score()` for pre-LAN-159 reports, staying `NULL` when no analysis covers the device. `config_change_domains` is populated by LAN-285 (sorted unique JSON array of allowed domain tags, `[]` when confirmed unchanged, `NULL` when incomparable or unreadable).
- **`risk_facts`** `(day, device_id, code, port)`: normalized by `aion.analysis.day_trends.risk_keys()` (`port` via `normalize_ifname()`, `""` for non-port risks) and evaluated chronologically with `aion.analysis.evaluation.disappearance_reason()`.
  - `state = "active"`: present in `analysis.json.risks[]`.
  - `state = "resolved"`: previously open risk absent on a day with full collection (`basic_status == "ok"` and `standard_status == "ok"`) and valid section evaluation (including dual-source exemption and `env_power_fault` dedup guard).
  - `state = "unconfirmed"`: previously open risk absent on a day with missing report (`no_report`), incomplete collection (`not_collected`), or unevaluated dependency (`not_evaluated`).
- `port_transitions` is populated by LAN-284 (see `docs/intelligence-ports.md`). Single-day incremental rebuilds and `--all-days` full-history rebuilds produce identical rows and are idempotent on repeated execution.

---

## 2. Health Trend Engine (`src/aion/intelligence/trends.py`)

Computes 30-day and 90-day window statistics over `cpu_percent` (`%`), `memory_percent` (`%`), `temp_max_c` (`°C`), and `device_score` (`score`):

- **Filtering**: keeps only finite numeric values inside `[end - (W - 1), end]`; ignores `None`, `NaN`, `Inf`, and booleans (never converts missing samples to `0`).
- **Minimum history**: `valid_days < 7` returns `status = "insufficient_history"`, `insight_type = "insufficient_history"`, `signal_strength = "info"`, and `null` statistical summaries.
- **Robust statistics** (`valid_days >= 7`):
  - `median`: standard sample median.
  - `mad`: `median(|y_i - median|)`.
  - `theil_sen_slope`: median of pairwise slopes `(y_j - y_i) / (t_j - t_i)` over calendar-day gaps `t_j - t_i >= 1` (`unit/day`), plus `estimated_change = slope * (t_last - t_first)`.
  - `kendall_tau`: Kendall's tau-a `(concordant - discordant) / total_pairs` (retaining ties in the denominator so a flat baseline plus a single tail spike does not appear monotonic).
- **Spike vs sustained drift classification** (fixed, auditable thresholds):

| Metric | Unit | Concern Direction | Sustained Drift (`|estimated_change| >=` and `|tau| >= 0.4`) | Spike (`|y - median| >=` and `mad == 0` or `0.6745 * |y - median| / mad >= 3.5`) |
| --- | --- | --- | --- | --- |
| `cpu_percent` | `%` | `up` | `5.0` | `10.0` |
| `memory_percent` | `%` | `up` | `5.0` | `10.0` |
| `temp_max_c` | `°C` | `up` | `3.0` | `5.0` |
| `device_score` | `score` | `down` | `5.0` | `8.0` |

- `sustained_drift_up` / `sustained_drift_down`: `signal_strength = "attention"` only when moving in `concern_direction`, otherwise `"info"`.
- `spike_only` / `stable` / `insufficient_history`: `signal_strength = "info"`.

---

## 3. Risk Persistence & Recurrence Engine (`src/aion/intelligence/recurrence.py`)

Identifies each risk event by `(device_id, code, port)` over a 30-day calendar window `[end - 29, end]`:

- `active_days`: total calendar days in the window with confirmed `state == "active"`.
- `episodes_30d`: count of distinct risk episodes in the 30-day window. An episode opens on `active` (`start_evidence = "risk_active"`) and closes **only** on a confirmed `resolved` day (`end_evidence = "confirmed_resolved"`). Unconfirmed gaps (`no_report`, `not_collected`, `not_evaluated`) never close an open episode.
- `streak_days`: confirmed active days in the current unclosed episode (bridges across mid-episode and trailing unverified gaps without resetting to `0`; `0` once confirmed resolved; kept distinct from `active_days` and calendar `streak_span_days`).
- `unverified_gap_days`: unconfirmed gap days occurring while an episode is open (between active days, prior to confirmed resolution, or trailing at window end).
- `is_flapping`: fixed conservative deterministic rule **`episodes_30d >= 3`** (at least three distinct episodes in 30 days, requiring at least two confirmed recoveries followed by recurrence).
- Signal mapping: `risk_flapping` (`is_flapping`) → `attention`; `risk_recurrent` (`episodes_30d >= 2`) → `attention`; `risk_persistent` (`streak_days >= 7`) → `attention`; `risk_single_episode` → `info`.

---

## 4. Config Change Domains & Risk Temporal Correlations (LAN-285)

Scope note: LAN-285 was converged to config change-domain tagging and 3-day temporal correlation only (fault pre/during/post comparison and peer comparison are excluded from this ticket).

### 4.1 Config Change Domain Tagging (`device_metrics.config_change_domains`)

- **Reuse & layering**: symlink/containment-checked backup reading (`probe_and_read_safe_backup_bytes`, `read_safe_backup_bytes`, `load_backup_pair_text`) lives in `aion.analysis.backup_continuity` and is reused by `cockpit.backups.open_backup_file()`. Indentation-aware section-header tracking (`section_headers`, `GLOBAL_SECTION`) lives in `aion.analysis.config_diff` and is re-exported by `aion.assist.configs` so `cockpit` and `intelligence` never depend on `assist`.
- **Allowed domain labels** (sorted, deduplicated JSON array via `serialize_change_domains()`): `aaa`, `acl`, `interface`, `ntp`, `other`, `routing`, `snmp`, `stp`, `vlan`.
- **Classification basis**: compares the current backup against the newest earlier valid backup using the exact same `normalized_lines()` + `SequenceMatcher` logic as `diff_config_text()` (so clock lines, banners, and ciphertext rotation do not appear as changes). Negation prefixes (`undo` / `no`) are stripped before ordered feature matching; generic subcommands such as `description` inherit their enclosing section header (including 1-space-indented VRP/Comware blocks), and `interface Vlanif*` / `interface Vlan-interface*` headers classify as `interface`. Never guesses by hostname, vendor, or management IP.
- **Tri-state semantics**:
  - Confirmed unchanged (valid backup pair, zero normalized diff ops): `"[]"`.
  - Confirmed changed: sorted unique allowed labels (e.g. `'["acl","routing"]'`).
  - Missing current backup, missing previous valid backup, 0-byte file, symlink (including newest older backup), oversized (`> 4 MiB`), unreadable, or binary (`NUL` byte): SQL `NULL` (never coerced to `"[]"`).
- **Zero-secret boundary**: masked changed lines are inspected strictly in memory and immediately discarded. Config bodies, full diffs, passwords, keys, and SNMP communities never enter SQLite, logs, or API responses.

### 4.2 Temporal Correlation (`insights.config_correlations`)

- **Observation window**: for each config change day `T` in `[end - 29, end]`, inspects `[T, min(T + 3, end)]` (`lag_days` in `0..3`, reporting `observation_end` and `window_complete`).
- **Confirmed new-onset rule**: reuses `analyze_device_recurrence()` episodes and `aion.analysis.evaluation.disappearance_reason()`. A risk event `(device_id, code, port)` on day `R` matches only when `R` is an episode's `start_date` (`start_evidence == "risk_active"`), `R` has an explicit `active` fact, and `R - 1` has confirmed absence (`resolved` fact or `disappearance_reason(...) is None`). Pre-existing continuing risks and episodes resuming across unconfirmed gaps (`no_report` / `not_collected` / `not_evaluated`) are excluded.
- **`insufficient_history`**: returned when no day in the 30-day window has comparable config backups (`no_comparable_config_backups`), or when no confirmed overlap was found and any change day lacks a complete, fully evaluated `T - 1` through `T + 3` window: `no_evaluable_observation_window` (no collected/evaluated day in `T - 1..obs_end`), `observation_window_incomplete` (`end < T + 3`), or `incomplete_observation_window` (missing, uncollected, or section-unevaluated day in `T - 1..T + 3`). Confirmed `temporal_overlap` matches are preserved even when `window_complete` is `false`.
- **Output semantics**: every match emits `change_date`, `domains`, `risk_code`, `port`, `severity`, `onset_date`, `prior_absent_date`, `lag_days`, `relation_type = "temporal_overlap"`, `insight_type = "temporal_overlap"`, `signal_strength = "attention"`, and the explicit disclaimer `"时间关联不代表因果关系（temporal_overlap 仅为时间窗重叠，不构成因果结论）。"`. Non-overlapping / no-change / insufficient-history states emit `signal_strength = "info"`.

---

## 5. Read-Only Query API & Reproducible Benchmark

- `GET /api/device/<id>/trend` preserves existing `device_id`, `end`, and `points[]` compatibility while adding read-only `insights` (`health_trends`, `risk_recurrence`, `ports`, `config_correlations`, window bounds, and non-path provenance `source`).
- Uses SQLite v4 indexed range queries when available (`engine = "sqlite_v4"`), supplements unindexed disk days if present (`"sqlite_v4_with_disk_fallback"`, tracking hybrid risk state across indexed/unindexed boundaries), and falls back to disk JSON when SQLite is absent, older than v4, or unreadable (`"disk_fallback"`).
- Reproducible benchmark (90 days × 25 synthetic devices):

```text
.venv/bin/python tests/test_p8_intel_trends_recurrence.py --benchmark
```
