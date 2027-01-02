# Port History, State Transitions & Error Growth Insights (LAN-284)

`aion.intelligence.ports` provides deterministic, pure-stdlib **Auxiliary Insights** over cross-day `interfaces.json` snapshots and the pre-declared SQLite v4 `port_transitions` edge table (LAN-282).

It never alters `SCHEMA_VERSION` (`"4"`), SQLite DDL, SSH commands, `basic` profile command tables, `risk_engine.py`, `analysis.json.risks[]`, P0–P3 severities, healthy-device rate, formal `device_score`, or risk holds. Every insight emits `insight_type` and `signal_strength` strictly in `{"info", "attention"}`.

---

## 1. Port Identity Normalization & Physical Classification

- **Canonical port identity**: reuses `aion.analysis.alarm_text.normalize_ifname()` (shared with `risk_facts.port`); no duplicate normalizer is defined.
  - Huawei: `GigabitEthernet1/0/1` / `GE1/0/1` → `ge1/0/1`; `XGigabitEthernet1/7/0/41` / `XGE1/7/0/41` → `xge1/7/0/41`; `FortyGigE1/6/0/7` / `40GE1/6/0/7` → `40ge1/6/0/7`; `HundredGigE1/0/1` / `100GE1/0/1` → `100ge1/0/1`; `GigabitEthernet4/0/0(10G)` / `GE4/0/0(10G)` → `ge4/0/0(10g)`.
  - H3C: `Ten-GigabitEthernet1/0/1` / `TenGigabitEthernet1/0/1` → `te1/0/1`; `M-GigabitEthernet0/0/0` / `M-GE0/0/0` / `MGE0/0/0` → `mge0/0/0`; `GigabitEthernet1/0/1` / `GE1/0/1` → `ge1/0/1`.
  - DPtech: `tengige0_0_0` / `TenGigE0_0_0` → `tengige0_0_0`; `hundredgige0_0_24` / `100GE0_0_24` → `100ge0_0_24`; `gige0_12` → `gige0_12`; `meth0_0` → `meth0_0`.
- **Physical port check**: evaluates `aion.parsers._ports.is_physical_port(raw_name)` on the **raw** interface name *before* normalization so names like H3C `Ten-GigabitEthernet1/0/1` (which normalize to `te1/0/1`) retain `is_physical = True`, while `Vlanif`, `Eth-Trunk`, `BAGG`, `RAGG`, `bond`, `LoopBack`, `NULL`, and sub-interfaces stay `is_physical = False`.
- **Deduplication**: if duplicate raw aliases normalize to the same canonical key within one day's `interfaces_sample`, they collapse deterministically to a single port observation. Raw `line` text and port descriptions are never persisted or returned.

---

## 2. Truncated-History & LAN-242 Boundary Rules

A day's capture is marked `partial_port_capture = True` whenever any of the following holds:

- `len(interfaces_sample) < total` (pre-LAN-242 50-row cap) or `len(interfaces_sample) != total` or `total` is missing.
- `meta_basic.json` records `truncated: true` on an accepted interface command (`interface_brief` / `brief_interface` / `interface_status`).

Cross-day comparison between `prev_day` and `day` (where `prev_day` is the device's most recent valid `basic` collection day strictly earlier than `day`, not merely `day - 1`):

1. **Both days complete (`partial_port_capture = 0`)**: compares common ports for state/counter changes and emits `new_port` / `missing_port` for ports added or removed.
2. **Either day partial (`partial_port_capture = 1`)**: compares **only the intersection** of ports observed on both days (`prev.ports ∩ curr.ports`). Never emits `new_port` or `missing_port`, never treats omitted rows as `down`, and never treats a partial day as a complete baseline. This prevents false positives across the LAN-242 50-row → full-capture switchover.
3. **Failed or missing basic collection**: days with `basic_status != "ok"`, `meta_basic.success == False`, `total == 0`, or empty `interfaces_sample` are skipped (never treated as port Down or missing ports); the next valid basic day compares against the prior valid basic day.

---

## 3. State Transitions & Auxiliary Insights

Sparse transition types stored in `port_transitions` (unchanged steady ports emit **no rows**):

| `transition_type` | Meaning | `signal_strength` (timeline) |
| --- | --- | --- |
| `up_to_down` | Confirmed `up` → `down` | `attention` (physical) / `info` (logical) |
| `down_to_up` | Confirmed `down` → `up` | `info` |
| `state_change` | Other confirmed state change (incl. `admin_down` / `other`) | `info` |
| `new_port` | Port appeared (only when both days complete) | `info` |
| `missing_port` | Port absent (only when both days complete; never `down`) | `info` |
| `error_growth` | State unchanged, `delta_in_errors > 0` or `delta_out_errors > 0` | `attention` (physical) / `info` (logical) |
| `counter_reset` | State unchanged, no positive delta, `curr < prev` counter reset | `info` |

Auxiliary insight blocks computed over `[end - 29, end]`:

- **`newly_down_ports`**: physical ports confirmed `up -> down` (`transition_type = "up_to_down"`) on the device's latest valid basic day in the window (`as_of_date`). Excludes `admin_down`, `missing_port`, logical interfaces, and uncollected days.
- **`flapping_ports`**: fixed conservative rule **`up_down_transitions_30d>=3`** — at least 3 confirmed `up_to_down` / `down_to_up` transitions on the same **physical** port within the 30-day window. Excludes `admin_down` (`state_change`), uncollected gaps, `new_port`, `missing_port`, and logical interfaces.
- **`error_growing_ports`**: physical ports with strictly positive confirmed per-port error counter increments (`delta_in_errors > 0` or `delta_out_errors > 0`). Counter decreases (`curr < prev`) record `counter_reset = 1` with `delta = NULL` (never negative or wraparound deltas).
- **`timeline`**: chronological event list containing `device_id`, `port`, `date`, `prev_day`, `transition_type`, `is_physical`, `prev_state`, `curr_state`, `partial_port_capture`, `prev_in_errors`, `curr_in_errors`, `delta_in_errors`, `prev_out_errors`, `curr_out_errors`, `delta_out_errors`, `counter_reset`, `insight_type`, `signal_strength`, and non-path `source`.

---

## 4. Per-Port Error Counter Sources & Availability Matrix

Current `basic` parsers write `{"name", "state", "line"}` per row in `interfaces_sample[]` without dedicated per-port `in_errors`/`out_errors` JSON keys. Device-level `error_in_sum` / `error_out_sum` are **never** distributed to ports, `NULL` is **never** coerced to `0`, and free-text `line` values are **never** guessed.

| Vendor & Basic Command | Current `interfaces.json` Counter Data | LAN-284 `error_growing_ports` Support |
| --- | --- | --- |
| **Huawei** (`display interface brief` with `inErrors`/`outErrors` header) | `error_in_sum`/`error_out_sum` are integers; every `line` follows fixed 7-column layout (`Interface PHY Protocol InUti OutUti inErrors outErrors`) | **Supported** via strict 7-column layout match cross-verified against `error_in_sum`/`error_out_sum` (exact equality on complete captures; `<=` on partial captures); also supports future structured `in_errors`/`out_errors` keys |
| **Huawei** (header lacking `inErrors`/`outErrors`) | `error_in_sum = null`, `error_out_sum = null` | **`counter_unavailable`** |
| **H3C** (`display interface brief` / `display brief interface`) | Route/bridge brief tables contain no error columns (`error_in_sum = null`, `error_out_sum = null`) | **`counter_unavailable`** |
| **DPtech** (`show interface status` / `show ip interface brief`) | Status/IP brief tables contain no error columns (`error_in_sum = null`, `error_out_sum = null`) | **`counter_unavailable`** |
| Any vendor with `< 2` valid basic days or no cross-day same-port, same-direction counter overlap | Insufficient comparable snapshots | **`insufficient_data`** |

**Recorded follow-up (out of scope for LAN-284)**: emitting explicit structured `in_errors`/`out_errors` fields in `huawei_basic.py` (to remove dependence on `line`) and evaluating whether H3C/DPtech per-port error counters merit a separate profile/command decision belong to independent future tickets.

---

## 5. SQLite v4 Storage & Read-Only Query API

- **Storage**: reuses existing SQLite v4 table `port_transitions` (16 columns, `PRIMARY KEY (day, device_id, port, transition_type)`) and index `idx_port_transitions_dev_port_day (device_id, port, day)`. Populated idempotently inside `cockpit/index.py` across single-day incremental, `--all-days`, corruption-recovery, and v3→v4 backfill rebuilds; expired days are cleaned via existing `_DAY_KEYED_V4_TABLES` in `prune_index_days()`.
- **API**: integrated read-only into existing `GET /api/device/<id>/trend` under `insights.ports` (`newly_down_ports`, `flapping_ports`, `error_growing_ports`, `timeline`, and `insights.source.ports`). Existing `device_id`, `end`, `points[]`, `insights.health_trends`, and `insights.risk_recurrence` fields are unchanged.
- **Fallback**: uses SQLite v4 (`sqlite_v4`), supplements unindexed recent disk days (`sqlite_v4_with_disk_fallback`), and falls back cleanly to on-disk `interfaces.json` when SQLite is absent, v3, or corrupt (`disk_fallback`) without mutating the database.

---

## 6. Reproducible Performance & Storage Verification (Synthetic)

Measured on local macOS dev machine with 90 days × 25 multi-vendor devices (Huawei / H3C / DPtech, 56 ports/device = 126,000 port-days):

```text
.venv/bin/python tests/test_p8_intel_ports.py --benchmark
```

| Metric | Measured (90d × 25 devices) | Target / Baseline |
| --- | --- | --- |
| Full-history rebuild (`--all-days`) | `0.604 s` | fast offline rebuild |
| Single-day incremental rebuild | `0.032 s` | fast nightly append |
| SQLite `port_transitions` query (20 runs) | median `0.131 ms` (max `0.140 ms`) | uses `idx_port_transitions_dev_port_day` |
| `GET /api/device/<id>/trend` query (20 runs) | median `1.750 ms` (max `1.815 ms`) | `< 50 ms` |
| 90-day `port_transitions` table + index (`dbstat`) | `0.391 MB` (`409,600 bytes`) | `< 5 MB` |
| Representative 90-day edge rows | `2,377` rows | sparse transitions only |

---

## 7. Production Verification (`PASS — 2027-01-02`)

Owner-approved read-only production verification was completed on `2027-01-02` against `aiom` (`62ab28f78c010f026fb2fbe1586b9ac9953a0fd2` / PR #339, containing `769e9bf` / PR #315). All replay and API checks executed on an isolated local temporary copy using worktree `96aa3f9be8082334d00a2e3c9244c7f7bb50b1ff` (only one docs-only commit `LAN-316` / #344 ahead of `62ab28f`, touching `CHANGELOG.md`, `PROGRESS.md`, `PROJECT.md`, and `docs/archive/progress-phase8.md`, with identical executable code and `0` writes to `aiom`). Full report: [`docs/ops-lan284-production-replay-2027-01-02.md`](ops-lan284-production-replay-2027-01-02.md).

- **Status**: `PASS` (verified `2027-01-02`; PR #345 merged at `852b3c6`; `LAN-284` and parent `LAN-272` closed `Done` in Linear).
- **Full-port data window**: `2026-12-26`–`2027-01-01` (7 consecutive days, `22/22` full-port capture daily; `2027-01-02` also `22/22` full), preceded by boundary day `2026-12-25` (`18/22` truncated at `50/total`, `4/22` `<50` complete).
- **Offline replay parity** (isolated temp copy, all 16 `port_transitions` columns exact match):
  - Full-history chronological replay across **142 indexed/collected dates** (`2026-08-10`–`2027-01-02`, not 142 consecutive calendar days): `743/743` exact match (`0` missing, `0` extra, `0` column diffs).
  - Single-day incremental replay (`2026-12-25`–`2027-01-02`): `62/62` exact match.
  - Target 7-day window (`2026-12-26`–`2027-01-01`): `55/55` exact match.
- **API parity**: `assemble_device_trend` `insights.ports` (`sqlite_v4` vs `disk_fallback`, excluding `source` metadata) matched `22/22` on each of `2026-12-26`, `2027-01-01`, and `2027-01-02`.
- **Vendor error counters**: Huawei full-day `error_in_sum`/`error_out_sum` reconciliation across `2026-12-27`–`2027-01-02` matched `77/77` (`946/946` snapshots verified since `2026-09-25`); H3C and DPtech returned `counter_unavailable`.
- **Read-only integrity**: production `data/cockpit.sqlite` remained `SCHEMA_VERSION = "4"`, `quick_check = ok`, and byte-for-byte unchanged (`SHA-256` `9f2e1b7d2570bce7b3025d247c6ec092ffe4bad469c09a8d0f4e19400e2d4e47` before and after; zero production writes).
- **Future follow-ups (non-blocking, out of scope for LAN-284)**: emitting explicit structured `in_errors`/`out_errors` fields in `huawei_basic.py` and evaluating H3C/DPtech per-port error counters remain independent future improvements (see §4).
