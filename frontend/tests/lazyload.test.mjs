import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { RELOAD_GAP_MS, loadPage, reloadOnce } from "../src/lib/lazyload.ts";

function host(start = 1_000_000) {
  const h = { t: start, kept: null, reloads: 0 };
  return Object.assign(h, {
    now: () => h.t,
    get: () => h.kept,
    set: (v) => { h.kept = v; },
    reload: () => { h.reloads += 1; },
  });
}

test("LAN-225: reloads once, not in a loop, and again for a later upgrade", () => {
  const h = host();
  assert.equal(reloadOnce(h), true);
  h.t += 2000;
  assert.equal(reloadOnce(h), false);
  assert.equal(h.reloads, 1);
  h.t += RELOAD_GAP_MS;
  assert.equal(reloadOnce(h), true);
  assert.equal(h.reloads, 2);
});

test("LAN-225: without session storage it never reloads by itself", () => {
  const h = host();
  h.get = () => { throw new Error("denied"); };
  assert.equal(reloadOnce(h), false);
  assert.equal(h.reloads, 0);
});

test("LAN-225: a page file that loads is passed through; a missing one fails only after the reload", async () => {
  const h = host();
  assert.equal(await loadPage(async () => "page", h)(), "page");
  assert.equal(h.reloads, 0);
  const gone = loadPage(() => Promise.reject(new Error("404")), h);
  const first = await Promise.race([gone(), new Promise((r) => setTimeout(() => r("pending"), 20))]);
  assert.equal(first, "pending");
  assert.equal(h.reloads, 1);
  await assert.rejects(gone(), /404/);
});

test("LAN-225: the cockpit entry goes through loadPage and shows bootFailed on error", () => {
  const src = readFileSync(new URL("../src/main.tsx", import.meta.url), "utf8");
  assert.match(src, /loadPage\(\(\) => import\("\.\/next\/main"\)\)/);
  assert.match(src, /bootFailed\(root\)/);
});
