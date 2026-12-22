import assert from "node:assert/strict";
import test from "node:test";
import { WINDOWS, configNights, towers } from "../src/lib/months.ts";

const device = (id, ...status) => ({ device_id: id, days: status.map((s, i) => ({ date: `2026-12-0${i + 1}`, status: s })) });

test("each night lists its own changes and gaps", () => {
  const nights = configNights(["2026-12-01", "2026-12-02", "2026-12-03"], [device("a", "changed", "missing", "none"), device("b", "changed", "unchanged", "none")], "2026-12-02");
  assert.deepEqual(nights.map((n) => [n.changed.map((c) => c.device.device_id).join(), n.missing.length, n.empty, n.ahead]), [
    ["a,b", 0, false, false],
    ["", 1, false, false],
    ["", 0, true, true],
  ]);
});

test("few devices keep their own window; with many the busiest night has the tallest tower", () => {
  const dates = ["2026-12-01", "2026-12-02"];
  const few = [device("a", "changed", "unchanged"), device("b", "missing", "changed")];
  assert.deepEqual(towers(configNights(dates, few, "2026-12-02"), few), [["changed", "missing"], ["unchanged", "changed"]]);
  const many = Array.from({ length: 300 }, (_, i) => device(`d${i}`, i < 120 ? "changed" : "unchanged", i === 0 ? "missing" : "unchanged"));
  const [busy, quiet] = towers(configNights(dates, many, "2026-12-02"), many);
  assert.ok(busy.length <= WINDOWS && busy.length > quiet.length);
  assert.deepEqual(quiet.filter((k) => k !== "unchanged"), ["missing"]);
});
