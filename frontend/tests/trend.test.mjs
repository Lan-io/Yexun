import assert from "node:assert/strict";
import test from "node:test";
import { curve } from "../src/lib/trend.ts";

test("a missing night breaks the line", () => {
  assert.equal(curve([0, 50, null, 100, 100], 0, 100).path, "M10 100L30 50M70 0L90 0");
});
test("a lone night stays visible", () => {
  assert.equal(curve([null, 50, null], 0, 100).path, "M40 50h20");
});
test("no values, no line, no invented range", () => {
  assert.deepEqual(curve([null, undefined]), { path: "", y: [null, null], low: null, high: null });
});
test("a flat line sits in the middle", () => {
  assert.equal(curve([5, 5]).y[0], 50);
});
