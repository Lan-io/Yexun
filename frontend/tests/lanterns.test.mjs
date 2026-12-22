import assert from "node:assert/strict";
import test from "node:test";
import { daysBetween, lanterns } from "../src/lib/lanterns.ts";

const row = (id, until, state = "active") => ({ device_id: id, code: "x", until, since: "2026-12-01", state });

test("days are whole days and may be negative", () => {
  assert.equal(daysBetween("2026-12-22", "2027-01-01"), 10);
  assert.equal(daysBetween("2026-12-22", "2026-12-20"), -2);
});

test("a hold hangs at its review date; a due one hangs at today; an ended one is gone", () => {
  const { list, months } = lanterns([row("c", "2027-03-22"), row("a", "2026-12-20", "expired"), row("b", "2027-01-05"), row("d", "2027-01-05", "ended")], "2026-12-22", 800);
  assert.deepEqual(list.map((l) => l.rows[0].device_id), ["a", "b", "c"]);
  assert.equal(list[0].x, 18);
  assert.ok(list[1].x < list[2].x && list[2].x < 800);
  assert.deepEqual(months.map((m) => m.month), [1, 2, 3]);
});

test("holds due on one day do not cover each other", () => {
  const { list } = lanterns(["a", "b", "c"].map((id) => row(id, "2027-01-05")), "2026-12-22", 800);
  assert.deepEqual(list.map((l) => l.level), [0, 1, 2]);
});

test("more holds on one day than fit share a lantern, none is dropped", () => {
  const rows = Array.from({ length: 9 }, (_, i) => row(`d${i}`, "2027-01-05"));
  const { list } = lanterns(rows, "2026-12-22", 800, 32, 3);
  assert.deepEqual(list.map((l) => l.rows.length), [1, 1, 7]);
});
