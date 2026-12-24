import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";

const read = (path) => readFileSync(new URL(path, import.meta.url), "utf8");
const brand = (name) => read(`../../docs/designs/assets/${name}.svg`);
const paths = (svg) => [...svg.matchAll(/<path fill="([^"]+)" d="([^"]+)"/g)].map((m) => [m[1], m[2]]);
const component = read("../src/next/parts/Mark.tsx");
const css = read("../src/next/styles/base.css");
const drawn = paths(component);

/** The value of each token, in the order of the style sheet: dark ground, light ground, button of the light theme. */
const values = (token) => [...css.matchAll(new RegExp(`${token}: (#[0-9a-f]{6});`, "g"))].map((m) => m[1]);
const token = (fill) => fill.slice(4, -1);

test("the marks have the cells and colours of the brand files", () => {
  const files = [
    ["yexun-mark-small", "yexun-mark-light-small"],
    ["fuxiao-mark-16", "fuxiao-mark-light-16"],
  ];
  let at = 0;
  for (const [dark, light] of files) {
    const [a, b] = [paths(brand(dark)), paths(brand(light))];
    assert.ok(a.length >= 3);
    a.forEach(([colour, cells], i) => {
      const [fill, d] = drawn[at++];
      assert.equal(d, cells);
      assert.equal(b[i][1], cells);
      assert.deepEqual(values(token(fill)).slice(0, 2), [colour, b[i][0]], fill);
    });
  }
  assert.equal(at, drawn.length);
});

test("the tab icons are the brand files", () => {
  assert.equal(read("../src/next/assets/tab-dark.svg"), brand("yexun-mark-16"));
  assert.equal(read("../src/next/assets/tab-light.svg"), brand("yexun-mark-light-16"));
});
