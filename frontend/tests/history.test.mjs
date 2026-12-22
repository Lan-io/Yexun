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

test("both passes share one time scale and never overlap", () => {
  const device = { device_id: "a", collect: {
    basic: { started_at: "2026-12-22 02:30:00", finished_at: "2026-12-22 02:30:50", commands_ok: 6, commands_total: 6, success: true },
    standard: { started_at: "2026-12-22 03:00:50", finished_at: "2026-12-22 03:01:40", commands_ok: 0, commands_total: 9, success: false } } };
  const run = (a, b) => ({ started_at: `2026-12-22 ${a}`, finished_at: `2026-12-22 ${b}` });
  const [one, two] = rounds([device], { basic: run("02:30:00", "02:31:40"), standard: run("03:00:00", "03:01:40") }, 220, 20);
  assert.deepEqual([one.from, one.to, two.from, two.to], [0, 100, 120, 220]);
  assert.deepEqual([two.visits[0].from, two.visits[0].to, two.visits[0].failed], [170, 220, true]);
});

test("a pass that never ran is not drawn", () => {
  assert.deepEqual(rounds([], { basic: null, standard: null }, 200, 20), []);
});
