import assert from "node:assert/strict";
import test from "node:test";
import { moonPath, placeLabels, street, sunk } from "../src/lib/sky.ts";

/** Lit area from the path: half the disc plus or minus the half ellipse at the terminator. */
function litShare(path, r) {
  if (!path) return 0;
  const arcs = [...path.matchAll(/A([\d.]+) ([\d.]+) 0 (\d) (\d)/g)];
  if (arcs[0][3] === "1") return 1;
  const half = Math.PI * r * r * 0.5;
  const ellipse = Math.PI * Number(arcs[1][1]) * r * 0.5;
  return (half + (arcs[1][4] === "0" ? ellipse : -ellipse)) / (Math.PI * r * r);
}

test("the lit area of the moon is the healthy share", () => {
  for (const k of [0, 0.05, 9 / 22, 0.5, 0.81, 1]) assert.ok(Math.abs(litShare(moonPath(k, 50), 50) - k) < 0.001, String(k));
});

const dev = (id, start, end, more = {}) => ({
  device_id: id,
  hostname: id,
  role: "access",
  data_present: true,
  status: "healthy",
  interfaces: { total: 10, up: 5 },
  collect: { basic: start ? { started_at: `2026-12-22 ${start}`, finished_at: `2026-12-22 ${end}` } : null, standard: null },
  ...more,
});
const row = (id, kind, severity, days = null) => ({ key: `${id}${severity}`, id: `${id}::x`, kind, days, addedPorts: 0, hold: null, row: { device_id: id, severity, code: "x" } });

test("a house stands where and for as long as the patrol was there", () => {
  const s = street([dev("a", "02:30:00", "02:30:10"), dev("b", "02:30:10", "02:30:40", { role: "core" })], []);
  assert.deepEqual(s.map((h) => [h.from, h.to, h.lit]), [[0, 0.25, 0.5], [0.25, 1, 0.5]]);
  assert.ok(s[1].height > s[0].height);
});

test("without times the houses stand evenly", () => {
  assert.deepEqual(street([dev("a"), dev("b", "02:30:10", "02:30:40")], []).map((h) => h.from), [0, 0.5]);
});

test("one device is one house with its worst open row; hints and recovered rows do not count", () => {
  const groups = [
    { kind: "new", rows: [row("a", "new", "P2", 1)] },
    { kind: "long", rows: [row("a", "long", "P1", 20)] },
    { kind: "resolved", rows: [row("b", "resolved", "P1")] },
    { kind: "hint", rows: [row("b", "hint", "P3", 3)] },
  ];
  const s = street([dev("a", "02:30:00", "02:30:10"), dev("b", "02:30:10", "02:30:20")], groups);
  assert.equal(s[0].item.row.severity, "P1");
  assert.equal(s[1].item, null);
});

test("a device that was not collected is marked, never calm", () => {
  const [h] = street([dev("a", "02:30:00", "02:30:30", { status: "collect_failed" })], []);
  assert.deepEqual([h.dark, h.calm], [true, false]);
  assert.equal(street([dev("a", "02:30:00", "02:30:30", { status: "parse_warning" })], [])[0].calm, false);
  assert.equal(street([dev("a", "02:30:00", "02:30:30")], [])[0].calm, true);
});

test("older problems hang lower", () => {
  assert.ok(sunk(2) < sunk(5) && sunk(5) < sunk(23) && sunk(400) === 1);
});

test("name tags never overlap and stay inside", () => {
  const spots = [10, 40, 60, 290].map((x) => ({ x, w: 100 }));
  const placed = placeLabels(spots, 300, 3);
  assert.deepEqual(placed.map((p) => p?.lane), [0, 1, 2, 0]);
  assert.equal(placed[3].side, "left");
  assert.equal(placeLabels([10, 12, 14, 16].map((x) => ({ x, w: 100 })), 300, 3)[3], null);
});
