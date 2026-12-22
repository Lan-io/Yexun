import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";

const css = readFileSync(new URL("../src/styles/theme.css", import.meta.url), "utf8");
const block = (from) => css.slice(css.indexOf(from), css.indexOf("\n}", css.indexOf(from)));
const palettes = {
  light: block(":root {"),
  dark: block(':root[data-theme="dark"]'),
  "dark by the system": block(':root:not([data-theme="light"])'),
};
const hex = (text, name) =>
  text
    .match(new RegExp(`--${name}:\\s*#([0-9a-f]{6})`, "i"))[1]
    .match(/../g)
    .map((h) => parseInt(h, 16));
const lum = (rgb) =>
  rgb
    .map((v) => v / 255)
    .map((v) => (v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4))
    .reduce((sum, v, i) => sum + v * [0.2126, 0.7152, 0.0722][i], 0);
const contrast = (a, b) => (Math.max(lum(a), lum(b)) + 0.05) / (Math.min(lum(a), lum(b)) + 0.05);

test("text stays readable on both grounds of both palettes", () => {
  for (const [name, text] of Object.entries(palettes)) {
    for (const ground of ["bg", "panel"]) {
      for (const ink of ["ink", "ink-2", "ink-3", "p1-t", "p2-t", "p3-t"]) {
        const c = contrast(hex(text, ink), hex(text, ground));
        assert.ok(c >= 4.5, `${name}: ${ink} on ${ground} is ${c.toFixed(2)}`);
      }
    }
  }
});

test("the dark palette is the same whether the system or the person chose it", () => {
  const vars = (text) => [...text.matchAll(/(--[\w-]+):\s*([^;]+);/g)].map((m) => `${m[1]}=${m[2]}`);
  assert.deepEqual(vars(palettes.dark), vars(palettes["dark by the system"]));
});
