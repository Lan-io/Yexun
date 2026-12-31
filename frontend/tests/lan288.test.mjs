// LAN-288: conditional ETag/304 cache, historical smart polling, 7-dim quality, and M8.2 insights helpers.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import {
  ConditionalCache,
  DEFAULT_CACHE_MAX_ENTRIES,
  isImmutableHistoricalDate,
  isUrlImmutableHistorical,
} from "../src/lib/polling.ts";
import {
  capabilityMatrixRows,
  formatQualityRate,
  formatQualityRatio,
  freshnessItems,
  qualityDimNote,
  qualityDimState,
  qualityReasonLabel,
} from "../src/next/lib/quality.ts";
import {
  CORRELATION_DISCLAIMER_FALLBACK,
  configCorrelationsForCode,
  domainLabel,
  formatTrendSummary,
  insightReasonLabel,
  insightTypeLabel,
  metricLabel,
  riskRecurrenceForCode,
  signalLabel,
  signalTone,
} from "../src/next/lib/insights.ts";

test("LAN-288: 304 retains existing data and never bumps the real updatedAt timestamp", async () => {
  const cache = new ConditionalCache();
  let clock = 1_700_000_000_000;
  const sentHeaders = [];
  const payload = { date: "2026-12-31", devices: [{ device_id: "dev-01" }] };

  const first = await cache.load(
    "/api/fleet?date=2026-12-31",
    async (_url, inm) => {
      sentHeaders.push(inm);
      return { status: 200, data: payload, etag: 'W/"etag-v1"' };
    },
    { now: () => clock },
  );
  assert.equal(first.data, payload);
  assert.equal(first.updatedAt, 1_700_000_000_000);
  assert.equal(first.notModified, false);
  assert.deepEqual(sentHeaders, [null]);

  // 5 minutes later, periodic revalidation gets 304.
  clock += 300_000;
  const second = await cache.load(
    "/api/fleet?date=2026-12-31",
    async (_url, inm) => {
      sentHeaders.push(inm);
      return { status: 304, etag: 'W/"etag-v1"' };
    },
    { revalidate: true, now: () => clock },
  );
  assert.equal(second.data, payload, "304 keeps exact previous data reference");
  assert.equal(second.updatedAt, 1_700_000_000_000, "304 must NOT bump real data updatedAt");
  assert.equal(second.checkedAt, 1_700_000_300_000);
  assert.equal(second.notModified, true);
  assert.deepEqual(sentHeaders, [null, 'W/"etag-v1"']);

  // Another 5 minutes later, server has new data -> 200 updates data and updatedAt.
  clock += 300_000;
  const nextPayload = { date: "2026-12-31", devices: [{ device_id: "dev-01" }, { device_id: "dev-02" }] };
  const third = await cache.load(
    "/api/fleet?date=2026-12-31",
    async (_url, inm) => {
      sentHeaders.push(inm);
      return { status: 200, data: nextPayload, etag: 'W/"etag-v2"' };
    },
    { revalidate: true, now: () => clock },
  );
  assert.equal(third.data, nextPayload);
  assert.equal(third.updatedAt, 1_700_000_600_000);
  assert.equal(third.notModified, false);
  assert.deepEqual(sentHeaders, [null, 'W/"etag-v1"', 'W/"etag-v1"']);
});

test("LAN-288: concurrent loads for one URL coalesce into one fetch and failed refresh preserves prior entry", async () => {
  const cache = new ConditionalCache();
  let calls = 0;
  let release;
  const gate = new Promise((resolve) => {
    release = resolve;
  });
  const fetcher = async () => {
    calls += 1;
    await gate;
    return { status: 200, data: { ok: true }, etag: 'W/"a"' };
  };

  const p1 = cache.load("/api/quality?date=2026-12-31", fetcher, { now: () => 1000 });
  const p2 = cache.load("/api/quality?date=2026-12-31", fetcher, { now: () => 1000 });
  release();
  const [r1, r2] = await Promise.all([p1, p2]);
  assert.equal(calls, 1, "concurrent callers share one in-flight request");
  assert.equal(r1.data, r2.data);

  // Failed silent revalidation keeps previous cached data + etag + updatedAt intact.
  await assert.rejects(
    cache.load(
      "/api/quality?date=2026-12-31",
      async () => {
        throw new Error("network down");
      },
      { revalidate: true, now: () => 5000 },
    ),
  );
  const kept = cache.peek("/api/quality?date=2026-12-31");
  assert.deepEqual(kept?.data, { ok: true });
  assert.equal(kept?.etag, 'W/"a"');
  assert.equal(kept?.updatedAt, 1000);
});

test("LAN-288: ConditionalCache enforces bounded LRU eviction and refreshes recency on reads", async () => {
  const cache = new ConditionalCache(3);
  let clock = 1000;
  const fetch200 = async (url) => ({
    status: 200,
    data: { url, seq: ++clock },
    etag: `W/"${url}"`,
  });

  const heldA = await cache.load("/api/device/dev-01?date=2026-12-01", fetch200, { now: () => clock });
  await cache.load("/api/device/dev-02?date=2026-12-01", fetch200, { now: () => clock });
  await cache.load("/api/device/dev-03?date=2026-12-01", fetch200, { now: () => clock });
  assert.equal(cache.size, 3);

  // Cache read on dev-01 refreshes its recency, making dev-02 the least-recently-used entry.
  const hitA = await cache.load("/api/device/dev-01?date=2026-12-01", fetch200, { now: () => clock });
  assert.equal(hitA.fromCache, true);
  assert.equal(hitA.data, heldA.data);

  // Loading a 4th URL evicts dev-02 (LRU) while keeping dev-03, dev-01, and dev-04.
  await cache.load("/api/device/dev-04?date=2026-12-01", fetch200, { now: () => clock });
  assert.equal(cache.size, 3);
  assert.equal(cache.peek("/api/device/dev-02?date=2026-12-01"), undefined);
  assert.ok(cache.peek("/api/device/dev-01?date=2026-12-01"));
  assert.ok(cache.peek("/api/device/dev-03?date=2026-12-01"));
  assert.ok(cache.peek("/api/device/dev-04?date=2026-12-01"));

  // Revalidating dev-03 with 304 refreshes its recency without changing its updatedAt; dev-01 becomes LRU.
  const beforeC = cache.peek("/api/device/dev-03?date=2026-12-01");
  const revalC = await cache.load(
    "/api/device/dev-03?date=2026-12-01",
    async (_url, inm) => {
      assert.equal(inm, 'W/"/api/device/dev-03?date=2026-12-01"');
      return { status: 304, etag: inm };
    },
    { revalidate: true, now: () => clock + 500 },
  );
  assert.equal(revalC.notModified, true);
  assert.equal(revalC.updatedAt, beforeC?.updatedAt);

  // Loading a 5th URL evicts dev-01 (now LRU), without mutating the payload reference held by a caller.
  await cache.load("/api/device/dev-05?date=2026-12-01", fetch200, { now: () => clock });
  assert.equal(cache.size, 3);
  assert.equal(cache.peek("/api/device/dev-01?date=2026-12-01"), undefined);
  assert.deepEqual(heldA.data, { url: "/api/device/dev-01?date=2026-12-01", seq: 1001 });

  // Re-fetching an evicted URL sends no stale If-None-Match header.
  let seenInm = "UNSET";
  await cache.load(
    "/api/device/dev-01?date=2026-12-01",
    async (url, inm) => {
      seenInm = inm;
      return { status: 200, data: { url, fresh: true }, etag: 'W/"fresh-1"' };
    },
    { now: () => clock + 1000 },
  );
  assert.equal(seenInm, null);
});

test("LAN-288: ConditionalCache stays bounded under many unique device/date URLs", async () => {
  const cache = new ConditionalCache();
  assert.equal(cache.maxEntries, DEFAULT_CACHE_MAX_ENTRIES);
  const total = DEFAULT_CACHE_MAX_ENTRIES * 4;
  const keptRefs = [];

  for (let i = 0; i < total; i += 1) {
    const url = `/api/device/dev-${String(i % 25).padStart(2, "0")}?date=2026-12-${String((i % 28) + 1).padStart(2, "0")}&seq=${i}`;
    const res = await cache.load(
      url,
      async () => ({ status: 200, data: { id: i }, etag: `W/"v-${i}"` }),
      { now: () => 10_000 + i },
    );
    if (i === 0) keptRefs.push(res.data);
    assert.ok(
      cache.size <= DEFAULT_CACHE_MAX_ENTRIES,
      `cache size ${cache.size} must stay <= ${DEFAULT_CACHE_MAX_ENTRIES}`,
    );
  }

  assert.equal(cache.size, DEFAULT_CACHE_MAX_ENTRIES);
  // Oldest entries were evicted, while the caller's held object reference stays untouched.
  assert.equal(cache.peek("/api/device/dev-00?date=2026-12-01&seq=0"), undefined);
  assert.deepEqual(keptRefs[0], { id: 0 });

  // Most recent DEFAULT_CACHE_MAX_ENTRIES entries remain cached.
  const newestIdx = total - 1;
  const newestUrl = `/api/device/dev-${String(newestIdx % 25).padStart(2, "0")}?date=2026-12-${String((newestIdx % 28) + 1).padStart(2, "0")}&seq=${newestIdx}`;
  assert.deepEqual(cache.peek(newestUrl)?.data, { id: newestIdx });
  const oldestKeptIdx = total - DEFAULT_CACHE_MAX_ENTRIES;
  const oldestKeptUrl = `/api/device/dev-${String(oldestKeptIdx % 25).padStart(2, "0")}?date=2026-12-${String((oldestKeptIdx % 28) + 1).padStart(2, "0")}&seq=${oldestKeptIdx}`;
  assert.deepEqual(cache.peek(oldestKeptUrl)?.data, { id: oldestKeptIdx });
  const justEvictedIdx = oldestKeptIdx - 1;
  const justEvictedUrl = `/api/device/dev-${String(justEvictedIdx % 25).padStart(2, "0")}?date=2026-12-${String((justEvictedIdx % 28) + 1).padStart(2, "0")}&seq=${justEvictedIdx}`;
  assert.equal(cache.peek(justEvictedUrl), undefined);
});

test("LAN-288: historical immutable date skips periodic polling while current mutable date keeps polling", () => {
  // Current today -> mutable (keeps polling).
  assert.equal(
    isImmutableHistoricalDate({
      date: "2026-12-31",
      newest: "2026-12-31",
      latest: "2026-12-31",
      asked: null,
      demo: false,
    }),
    false,
  );
  // Following latest without ?date= while tonight's batch is still running -> mutable.
  assert.equal(
    isImmutableHistoricalDate({
      date: "2026-12-30",
      newest: "2026-12-31",
      latest: "2026-12-30",
      asked: null,
      demo: false,
    }),
    false,
  );
  // Explicitly inspecting an earlier historical date -> immutable (skip periodic polling).
  assert.equal(
    isImmutableHistoricalDate({
      date: "2026-12-20",
      newest: "2026-12-31",
      latest: "2026-12-31",
      asked: "2026-12-20",
      demo: false,
    }),
    true,
  );
  // Demo mode on any date strictly before last_day -> immutable.
  assert.equal(
    isImmutableHistoricalDate({
      date: "2026-12-25",
      newest: "2026-12-29",
      latest: "2026-12-29",
      asked: "2026-12-25",
      demo: true,
    }),
    true,
  );
  assert.equal(isUrlImmutableHistorical("/api/device/dev-01?date=2026-12-10", "2026-12-31", "2026-12-31"), true);
  assert.equal(isUrlImmutableHistorical("/api/device/dev-01?date=2026-12-31", "2026-12-31", "2026-12-31"), false);
  assert.equal(isUrlImmutableHistorical("/api/backups?month=2026-10", "2026-12-31", "2026-12-31"), true);
  assert.equal(isUrlImmutableHistorical("/api/backups?month=2026-12", "2026-12-31", "2026-12-31"), false);
});

test("LAN-288: 7-dim quality never disguises not_evaluated or raw_expired as 0% or 100%", () => {
  const rawExpired = {
    status: "not_evaluated",
    numerator: 0,
    denominator: 0,
    rate: null,
    not_evaluated_reason: "raw_expired",
    raw_expired_count: 5,
  };
  assert.equal(qualityDimState(rawExpired), "raw_expired");
  assert.equal(formatQualityRate(rawExpired), "已过期");
  assert.match(qualityDimNote(rawExpired), /raw_expired/);

  const notEval = {
    status: "not_evaluated",
    numerator: 0,
    denominator: 0,
    rate: null,
    not_evaluated_reason: "diagnostics_missing",
  };
  assert.equal(qualityDimState(notEval), "not_evaluated");
  assert.equal(formatQualityRate(notEval), "未评估");
  assert.equal(formatQualityRatio(notEval), "0/0");
  assert.match(qualityDimNote(notEval), /diagnostics_missing/);

  const evaluated = { status: "evaluated", numerator: 9, denominator: 10, rate: 0.9 };
  assert.equal(qualityDimState(evaluated), "evaluated");
  assert.equal(formatQualityRate(evaluated), "90.0%");
  assert.equal(formatQualityRatio(evaluated), "9/10");

  // Prototype-key safety.
  for (const key of ["constructor", "toString", "__proto__"]) {
    assert.equal(qualityReasonLabel(key), key);
  }

  const payload = {
    schema_version: 1,
    date: "2026-12-31",
    available: true,
    reason: null,
    generated_at: "2026-12-31 04:01:00",
    freshness: {
      quality_generated_at: "2026-12-31 04:01:00",
      analysis_generated_at: "2026-12-31 04:01:00",
      basic_finished_at: "2026-12-31 02:35:00",
      standard_finished_at: "2026-12-31 03:35:00",
      raw_present: false,
    },
    profiles: {
      basic: {
        device_count: 1,
        dimensions: {
          collection_success: evaluated,
          command_success: evaluated,
          output_completeness: rawExpired,
          parse_success: evaluated,
          field_coverage: evaluated,
          unknown_content: { status: "evaluated", numerator: 0, denominator: 20, rate: 0 },
          capability_coverage: evaluated,
        },
      },
      standard: {
        device_count: 1,
        dimensions: {
          collection_success: evaluated,
          command_success: evaluated,
          output_completeness: rawExpired,
          parse_success: notEval,
          field_coverage: notEval,
          unknown_content: notEval,
          capability_coverage: notEval,
        },
      },
    },
    groups: [],
    devices: [
      {
        device_id: "dev-01",
        profile: "basic",
        vendor: "Huawei",
        model: "S12700E",
        software_version: "V200R021",
        device_type: "switch",
        dimensions: {
          collection_success: evaluated,
          command_success: evaluated,
          output_completeness: rawExpired,
          parse_success: evaluated,
          field_coverage: evaluated,
          unknown_content: { status: "evaluated", numerator: 0, denominator: 20, rate: 0 },
          capability_coverage: evaluated,
        },
      },
      {
        device_id: "dev-01",
        profile: "standard",
        vendor: "Huawei",
        model: "S12700E",
        software_version: "V200R021",
        device_type: "switch",
        dimensions: {
          collection_success: evaluated,
          command_success: evaluated,
          output_completeness: rawExpired,
          parse_success: notEval,
          field_coverage: notEval,
          unknown_content: notEval,
          capability_coverage: { ...evaluated, uncovered_sections: ["alarms"] },
        },
      },
    ],
  };

  const fresh = freshnessItems(payload);
  assert.match(fresh.find((item) => item.label === "原始输出")?.value ?? "", /raw_expired/);
  // When aionweb cannot stat raw/ (raw_present === null) and outputs are evaluated, show isolated read-only label.
  const isolatedPayload = {
    ...payload,
    freshness: { ...payload.freshness, raw_present: null },
    profiles: {
      basic: {
        ...payload.profiles.basic,
        dimensions: { ...payload.profiles.basic.dimensions, output_completeness: evaluated },
      },
      standard: {
        ...payload.profiles.standard,
        dimensions: { ...payload.profiles.standard.dimensions, output_completeness: evaluated },
      },
    },
  };
  const isolatedFresh = freshnessItems(isolatedPayload);
  assert.equal(isolatedFresh.find((item) => item.label === "原始输出")?.value, "只读服务不读 raw/");
  // Basic and standard stay strictly separated.
  const basicMatrix = capabilityMatrixRows(payload, "basic", [{ device_id: "dev-01", hostname: "CORE-1", management_ip: "192.0.2.1" }]);
  const stdMatrix = capabilityMatrixRows(payload, "standard", [{ device_id: "dev-01", hostname: "CORE-1", management_ip: "192.0.2.1" }]);
  assert.equal(basicMatrix.length, 1);
  assert.equal(stdMatrix.length, 1);
  assert.match(stdMatrix[0].notes.join(" "), /未覆盖：活跃告警/);
});

test("LAN-288: M8.2 insights preserve insufficient_history, info|attention, and non-causality", () => {
  assert.equal(signalTone("attention"), "attention");
  assert.equal(signalTone("info"), "info");
  assert.equal(signalTone("P0"), "info", "insights never invent formal risk severities");
  assert.equal(signalLabel("attention"), "关注");
  assert.equal(signalLabel("info"), "常规");

  const insuff = {
    metric: "cpu_percent",
    unit: "%",
    slope_unit: "%/day",
    window_days: 30,
    window_start: "2026-12-02",
    window_end: "2026-12-31",
    valid_days: 3,
    missing_days: 27,
    min_required_days: 7,
    latest: 18,
    latest_date: "2026-12-31",
    status: "insufficient_history",
    insight_type: "insufficient_history",
    signal_strength: "info",
    median: null,
    mad: null,
    theil_sen_slope: null,
    estimated_change: null,
    kendall_tau: null,
    spike_days: 0,
    spike_dates: [],
  };
  assert.match(formatTrendSummary(insuff), /insufficient_history/);
  assert.match(formatTrendSummary(insuff), /3\/7/);
  assert.match(CORRELATION_DISCLAIMER_FALLBACK, /不代表因果关系/);
  assert.equal(domainLabel("acl"), "ACL 策略 (acl)");
  assert.match(insightTypeLabel("counter_unavailable"), /counter_unavailable/);
  assert.match(insightReasonLabel("observation_window_incomplete"), /观察窗/);

  const insights = {
    kind: "auxiliary_insights",
    disclaimer: CORRELATION_DISCLAIMER_FALLBACK,
    health_trends: {},
    risk_recurrence: {
      window_days: 30,
      window_start: "2026-12-02",
      window_end: "2026-12-31",
      total_risks: 1,
      flapping_count: 1,
      flapping_rule: "episodes_30d>=3",
      items: [
        {
          device_id: "dev-01",
          code: "port_down",
          port: "ge1/0/1",
          window_days: 30,
          window_start: "2026-12-02",
          window_end: "2026-12-31",
          active_days: 5,
          episodes_30d: 3,
          episodes_in_window: 3,
          streak_days: 2,
          streak_span_days: 2,
          unverified_gap_days: 0,
          is_flapping: true,
          flapping_rule: "episodes_30d>=3",
          current_state: "active",
          latest_severity: "P2",
          first_active_date: "2026-12-10",
          last_active_date: "2026-12-31",
          insight_type: "risk_flapping",
          signal_strength: "attention",
        },
      ],
    },
    ports: {
      device_id: "dev-01",
      window_days: 30,
      window_start: "2026-12-02",
      window_end: "2026-12-31",
      valid_basic_days: 1,
      latest_valid_day: "2026-12-31",
      partial_capture_days: 0,
      flapping_rule: "up_down_transitions_30d>=3",
      newly_down_ports: { status: "insufficient_data", reason: "fewer_than_two_valid_basic_days", as_of_date: null, count: 0, insight_type: "insufficient_data", signal_strength: "info", items: [] },
      flapping_ports: { status: "insufficient_data", reason: "fewer_than_two_valid_basic_days", flapping_rule: "up_down_transitions_30d>=3", count: 0, insight_type: "insufficient_data", signal_strength: "info", items: [] },
      error_growing_ports: { status: "counter_unavailable", reason: "per_port_counters_unavailable", count: 0, counter_reset_events: 0, insight_type: "counter_unavailable", signal_strength: "info", items: [] },
      timeline: [],
    },
    config_correlations: {
      window_days: 30,
      window_start: "2026-12-02",
      window_end: "2026-12-31",
      observation_window_days: 3,
      relation_type: "temporal_overlap",
      comparable_backup_days: 10,
      change_days: 1,
      status: "evaluated",
      reason: null,
      evaluated_change_days: 1,
      unconfirmed_change_days: 0,
      correlation_count: 1,
      insight_type: "temporal_overlap",
      signal_strength: "attention",
      disclaimer: CORRELATION_DISCLAIMER_FALLBACK,
      change_events: [],
      items: [
        {
          change_date: "2026-12-29",
          domains: ["interface"],
          risk_code: "port_down",
          port: "ge1/0/1",
          severity: "P2",
          onset_date: "2026-12-30",
          prior_absent_date: "2026-12-29",
          lag_days: 1,
          relation_type: "temporal_overlap",
          observation_window_days: 3,
          observation_end: "2026-12-31",
          window_complete: false,
          insight_type: "temporal_overlap",
          signal_strength: "attention",
          disclaimer: CORRELATION_DISCLAIMER_FALLBACK,
        },
      ],
    },
  };
  assert.equal(riskRecurrenceForCode(insights, "port_down").length, 1);
  assert.equal(configCorrelationsForCode(insights, "port_down").length, 1);
  assert.equal(configCorrelationsForCode(insights, "cpu_high").length, 0);

  for (const word of ["constructor", "toString", "__proto__"]) {
    assert.equal(metricLabel(word), word);
    assert.equal(insightTypeLabel(word), word);
    assert.equal(domainLabel(word), word);
    assert.equal(insightReasonLabel(word), word);
  }
});

test("LAN-288: quality and insights CSS never use the sole orange lamp (--lamp / --hot)", () => {
  const partsCss = readFileSync(new URL("../src/next/styles/parts.css", import.meta.url), "utf8");
  const idx = partsCss.indexOf("/* LAN-288:");
  assert.ok(idx > 0, "LAN-288 style section present");
  const section = partsCss.slice(idx).replace(/\/\*[\s\S]*?\*\//g, "");
  assert.doesNotMatch(section, /--lamp|--hot|--p0|--p1|--p2|--back/, "quality and insights stay monochrome");
});
