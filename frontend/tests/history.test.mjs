import assert from "node:assert/strict";
import test from "node:test";
import { historyRows, historySums, windowEnd } from "../src/lib/history.ts";
import { rounds } from "../src/lib/rounds.ts";

test("picking a night inside the window does not move the window", () => {
  assert.equal(windowEnd("2026-12-10", "2026-12-22", 30), "2026-12-22");
  assert.equal(windowEnd("2026-10-01", "2026-12-22", 30), "2026-10-01");
  assert.equal(windowEnd("2026-12-22", null, 30), "2026-12-22");
});

test("the device with the most troubled nights comes first, P3 does not count", () => {
  const cell = (date, risk_level) => ({ date, status: "warning", parse_warning: false, risk_level });
  const rows = historyRows(["2026-12-21", "2026-12-22"], [
    { device_id: "a", cells: [cell("2026-12-21", "P3"), cell("2026-12-22", "P3")] },
    { device_id: "b", cells: [cell("2026-12-21", "P2"), cell("2026-12-22", "P1")] },
  ]);
  assert.deepEqual(rows.map((r) => [r.id, r.bad]), [["b", 2], ["a", 0]]);
});

test("nights without a report take no part in the sums", () => {
  const night = (date, healthy_rate) => ({ date, data_present: true, reports_present: true, has_analysis: true, healthy_rate, trend_counts: { new: 1 } });
  const s = historySums([night("2026-12-20", 90), { date: "2026-12-21", data_present: true, has_analysis: false }, night("2026-12-22", 40), undefined]);
  assert.deepEqual([s.reports, s.gaps, s.average, s.low.date, s.high.date, s.fresh], [2, 1, 65, "2026-12-22", "2026-12-20", 2]);
  assert.equal(historySums([]).average, null);
});

test("each pass is a district, its storeys in the order the patrol came by", () => {
  const visit = (at, ok, success = true) => ({ started_at: `2026-12-22 ${at}`, commands_ok: ok, commands_total: 8, success });
  const devices = [
    { device_id: "a", collect: { basic: visit("02:31:00", 8), standard: visit("03:00:00", 0, false) } },
    { device_id: "b", collect: { basic: visit("02:30:00", 4) } },
  ];
  const [one, two] = rounds(devices);
  assert.deepEqual(one.storeys.map((s) => [s.id, s.state, s.lit]), [["b", "calm", 0.5], ["a", "calm", 1]]);
  assert.equal(one.tail, "02:30");
  assert.deepEqual(two.storeys.map((s) => [s.id, s.state, s.s]), [["a", "dark", "P1"]]);
});

test("a pass that never ran is not drawn", () => {
  assert.deepEqual(rounds([{ device_id: "a", collect: {} }]), []);
});
