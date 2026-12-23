import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";

const read = (path) => readFileSync(new URL(path, import.meta.url), "utf8");

test("the mark in the menu has the shapes and colours of the brand file", () => {
  const svg = read("../../docs/designs/assets/yexun-mark-small.svg");
  const component = read("../src/next/parts/Mark.tsx").replaceAll("stopColor", "stop-color");
  const drawn = [...svg.matchAll(/ (d|cx|cy|r|offset|stop-color)="([^"]+)"/g)].map((m) => `${m[1]}="${m[2]}"`);
  assert.ok(drawn.length > 15);
  for (const attribute of drawn) assert.ok(component.includes(attribute), attribute);
});
