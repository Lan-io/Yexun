import assert from "node:assert/strict";
import test from "node:test";
import { moonPath } from "../src/lib/sky.ts";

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
