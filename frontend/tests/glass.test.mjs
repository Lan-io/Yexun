import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";

const css = readFileSync(new URL("../src/styles/tokens.css", import.meta.url), "utf8");
const hex = (name) => css.match(new RegExp(`--${name}:\\s*#([0-9a-f]{6})`, "i"))[1].match(/../g).map((h) => parseInt(h, 16));
const lum = (rgb) =>
  rgb
    .map((v) => v / 255)
    .map((v) => (v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4))
    .reduce((sum, v, i) => sum + v * [0.2126, 0.7152, 0.0722][i], 0);
const contrast = (a, b) => (Math.max(lum(a), lum(b)) + 0.05) / (Math.min(lum(a), lum(b)) + 0.05);

test("text on glass stays AA over the brightest content that can scroll below", () => {
  const [r, g, b, alpha] = css.match(/--glass:\s*rgba\(([^)]+)\)/)[1].split(",").map(Number);
  for (const under of ["ink", "st-medium", "st-warning", "bg"]) {
    const mixed = hex(under).map((v, i) => [r, g, b][i] * alpha + v * (1 - alpha));
    for (const text of ["ink", "ink-2"]) assert.ok(contrast(hex(text), mixed) >= 4.5, `${text} over ${under}: ${contrast(hex(text), mixed)}`);
  }
});

test("blur is at most 16px", () => {
  assert.ok(Number(css.match(/--glass-filter:\s*blur\((\d+)px\)/)[1]) <= 16);
});
