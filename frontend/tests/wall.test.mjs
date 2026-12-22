import assert from "node:assert/strict";
import { test } from "node:test";
import { CELL, buildTrend, cellGap, nightShifts, parseSceneId, planCells, problems, vendorCounts } from "../src/wall/model.ts";

const row = (kind, code, severity, device, more = {}) => ({ key: `${device}-${code}`, id: `${device}::${code}`, kind, days: 1, addedPorts: 0, hold: null, row: { device_id: device, hostname: device, code, severity, ...more } });

test("the scene comes from the address and falls back to the first", () => {
  assert.equal(parseSceneId("trend"), "trend");
  assert.equal(parseSceneId("nope"), "overview");
  assert.equal(parseSceneId(null), "overview");
});

test("cells fit the space for any number of devices, and shrink only when they must", () => {
  const used = (counts, h, head) => {
    const per = Math.floor((1500 + cellGap(h)) / (h * CELL + cellGap(h)));
    return counts.reduce((s, n) => s + Math.max(head, Math.ceil(n / per) * (h + cellGap(h)) - cellGap(h)), 0) + 34 * (counts.length - 1);
  };
  let last = Infinity;
  for (const counts of [[2, 3, 4, 13], [6, 10, 34, 190], [12, 40, 150, 800]]) {
    const h = planCells(counts, 1500, 700, 34, 79);
    assert.ok(used(counts, h, 79) <= 700, `${counts}`);
    assert.ok(h <= last);
    last = h;
  }
  assert.ok(planCells([2, 3, 4, 13], 1500, 700, 34, 79) >= 92);
});

test("problems are grouped by kind, worst first, without held, hinted or recovered rows", () => {
  const list = problems([
    { kind: "new", rows: [row("new", "alarm_port_down", "P2", "a")] },
    { kind: "long", rows: [row("long", "env_fan_fault", "P1", "b", { recommendation: "检查风扇。 涉及 1/FAN1。" }), row("long", "env_fan_fault", "P1", "c")] },
    { kind: "held", rows: [row("held", "env_power_fault", "P1", "d")] },
    { kind: "hint", rows: [row("hint", "ntp_unsync", "P3", "e")] },
    { kind: "resolved", rows: [row("resolved", "cpu_high", "P2", "f")] },
  ]);
  assert.deepEqual(list.map((p) => [p.s, p.devices, p.fresh]), [["P1", 2, 0], ["P2", 1, 1]]);
  assert.equal(list[0].advice, "检查风扇。", "the ports of one device are not said for all");
});

test("a night without a report has no rate and does not count in the mean", () => {
  const t = buildTrend({ series: [{ date: "2026-12-20", has_analysis: true, healthy_rate: 80, inspected: 10, healthy_devices: 8, severity: { P0: 1 } }, { date: "2026-12-21", has_analysis: false, healthy_rate: 0 }, { date: "2026-12-22", has_analysis: true, healthy_rate: 60, inspected: 10, healthy_devices: 6 }] }, "2026-12-22");
  assert.deepEqual(t.nights.map((n) => [n.rate, n.open]), [[80, 2], [null, null], [60, 4]]);
  assert.deepEqual([t.now, t.mean, t.low, t.p0], [60, 70, 60, 1]);
});

test("the jobs stand on one axis at the times in the files", () => {
  const run = (a, b) => ({ started_at: `2026-12-22 ${a}`, finished_at: `2026-12-22 ${b}`, succeeded_count: 9, eligible_count: 10 });
  const fleet = { runs: { basic: run("02:30:00", "02:40:00"), standard: run("02:40:00", "02:45:00") }, analysis: { generated_at: "2026-12-22 02:50:00" }, day: { exports: {} } };
  const { shifts, start, end } = nightShifts(fleet, undefined);
  assert.deepEqual(shifts.map((s) => [s.key, s.from, s.to]), [["basic", 0, 0.5], ["standard", 0.5, 0.75], ["report", 1, 1], ["registry", null, null]]);
  assert.deepEqual([start, end, shifts[0].when, shifts[0].result, shifts[3].done], ["02:30", "02:50", "02:30 到 02:40", "9/10 台", false]);
});

test("vendors are left out when they do not add up to the report's count", () => {
  const devices = [{ vendor: "H3C", status: "healthy" }, { vendor: "Huawei", status: "warning" }, { vendor: "Huawei", status: "not_run" }];
  assert.deepEqual(vendorCounts(devices, 2), [["华为", 1], ["新华三", 1]]);
  assert.equal(vendorCounts(devices, 3), null);
});
