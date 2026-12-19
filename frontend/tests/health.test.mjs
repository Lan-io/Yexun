import assert from "node:assert/strict";
import { registerHooks } from "node:module";
import test from "node:test";

// health.ts imports its siblings without an extension, as Vite resolves them.
registerHooks({
  resolve: (spec, ctx, next) => next(/^\.\.?\//.test(spec) && !/\.\w+$/.test(spec) ? `${spec}.ts` : spec, ctx),
});
const { healthCalendar, healthGroups, rateStep } = await import("../src/lib/health.ts");

const point = (date, healthy_rate, extra = {}) => ({
  date, healthy_rate, data_present: true, reports_present: true, has_analysis: healthy_rate !== null, ...extra,
});

test("calendar crosses a month, starts weeks on Monday and keeps missing days", () => {
  // 2026-11-27 is a Friday; 11-30 is missing from the series.
  const c = healthCalendar([point("2026-11-27", 60), point("2026-11-28", 70), point("2026-11-29", 95),
    point("2026-12-01", null), point("2026-12-02", 50, {})]);
  assert.equal(c.lead, 4);
  assert.deepEqual(c.days.map((d) => d.date.slice(5)), ["11-27", "11-28", "11-29", "11-30", "12-01", "12-02"]);
  assert.deepEqual(c.days.map((d) => d.step), [4, 3, 1, null, null, 5]);
  assert.equal(c.days[3].selectable, false);
  assert.equal(c.days[4].selectable, true); // collected, no report
  assert.equal(c.min, 50);
  assert.equal(c.avg, 69);
});

test("calendar shows at most 30 days and survives no data", () => {
  const many = Array.from({ length: 31 }, (_, i) => point(`2026-12-${String(i + 1).padStart(2, "0")}`, 80));
  assert.equal(healthCalendar(many).days.length, 30);
  assert.equal(healthCalendar(many).days[0].date, "2026-12-02");
  assert.deepEqual(healthCalendar([]), { lead: 0, days: [], min: null, avg: null });
  assert.equal(healthCalendar([point("2026-12-01", null)]).min, null);
});

test("colour steps follow the bounds", () => {
  assert.deepEqual([100, 90, 89, 75, 74, 65, 64, 55, 54, 0].map(rateStep), [1, 1, 2, 2, 3, 3, 4, 4, 5, 5]);
});

test("every device gets one cell, worst first inside its role", () => {
  const d = (device_id, role, status = "healthy") => ({ device_id, role, status });
  const groups = healthGroups(
    [d("dev-01", "core"), d("dev-02", "aggregation", "warning"), d("dev-03", "access", "collect_failed"),
      d("dev-04", "access", "warning"), d("dev-05", undefined), d("dev-06", "lab")],
    [{ device_id: "dev-02", severity: "P2" }, { device_id: "dev-02", severity: "P1" }, { device_id: "dev-04", severity: "P2" },
      { device_id: "dev-01", severity: "P3" }],
  );
  assert.deepEqual(groups.map((g) => g.label), ["核心·汇聚", "接入", "其他", "lab"]);
  assert.deepEqual(groups[0].cells.map((c) => [c.card.device_id, c.severity]), [["dev-02", "P1"], ["dev-01", null]]);
  assert.deepEqual(groups[1].cells.map((c) => c.card.device_id), ["dev-04", "dev-03"]);
  assert.equal(groups.flatMap((g) => g.cells).length, 6);
});

test("a device is hatched only when all its P0–P2 risks are on hold", () => {
  const devices = ["dev-01", "dev-02", "dev-03"].map((device_id) => ({ device_id, role: "core", status: "warning" }));
  const risks = [["dev-01", "P1"], ["dev-01", "P3"], ["dev-02", "P1"], ["dev-02", "P2"]].map(([device_id, severity]) => ({ device_id, severity }));
  const held = healthGroups(devices, risks, [risks[0], risks[2]])[0].cells.filter((c) => c.held);
  assert.deepEqual(held.map((c) => [c.card.device_id, c.severity]), [["dev-01", "P1"]]);
});
