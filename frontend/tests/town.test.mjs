import assert from "node:assert/strict";
import test from "node:test";
import { bySite, planTown, shortNames, storeyNote, storeys } from "../src/lib/town.ts";

const dev = (id, more = {}) => ({ device_id: id, hostname: id, role: "access", site: "A", data_present: true, status: "healthy", ...more });
const row = (id, kind, severity) => ({ key: `${id}${severity}`, id: `${id}::x`, kind, days: 1, addedPorts: 0, hold: null, row: { device_id: id, severity, code: "x" } });

test("a storey shows the worst open row; hints and recovered rows do not count, held ones come last", () => {
  const groups = [
    { kind: "new", rows: [row("a", "new", "P2")] },
    { kind: "long", rows: [row("a", "long", "P1")] },
    { kind: "resolved", rows: [row("b", "resolved", "P1")] },
    { kind: "hint", rows: [row("b", "hint", "P3")] },
    { kind: "held", rows: [row("c", "held", "P1"), row("a", "held", "P0")] },
  ];
  const s = storeys([dev("a"), dev("b"), dev("c")], groups);
  assert.deepEqual(s.map((x) => [x.state, x.s, x.old]), [["trouble", "P1", true], ["calm", "", false], ["held", "P1", true]]);
});

test("nothing looks well unless a report says so", () => {
  const list = [dev("a", { status: "collect_failed" }), dev("b", { status: "parse_warning" }), dev("c", { data_present: false }), dev("d")];
  assert.deepEqual(storeys(list, []).map((s) => s.state), ["dark", "unsure", "dark", "calm"]);
  assert.deepEqual(storeys(list, [], false).map((s) => s.state), ["dark", "unsure", "dark", "unsure"]);
  assert.deepEqual(storeys(list, []).map(storeyNote), ["没采到", "没有结论", "没采到", "正常"]);
});

test("districts are sites, or roles when there is only one site; ids keep number order", () => {
  const two = [dev("d-10"), dev("d-9"), dev("d-1", { site: "B" })];
  assert.deepEqual(bySite(two, storeys(two, [])).map((d) => [d.label, d.storeys.map((s) => s.id).join()]), [["A", "d-9,d-10"], ["B", "d-1"]]);
  const one = [dev("a"), dev("b", { role: "core" })];
  assert.deepEqual(bySite(one, storeys(one, [])).map((d) => d.key), ["core", "access"]);
});

test("every device has a storey and the town stays inside the picture, from one device to a thousand", () => {
  for (const width of [280, 420, 700, 976, 1500])
    for (const n of [1, 5, 22, 60, 240, 500, 1000])
      for (const split of [[1], [0.9, 0.1], [0.03, 0.05, 0.15, 0.77]]) {
        const counts = split.map((k) => Math.max(1, Math.round(k * n)));
        const p = planTown(counts, counts.map(() => 60), width, 126);
        const last = p.lots.at(-1);
        const end = Math.max(last.x + last.w, last.towers.at(-1).x + p.tower);
        const say = `${width}px ${counts}`;
        p.lots.forEach((lot, i) => assert.equal(lot.towers.reduce((a, t) => a + t.n, 0), counts[i], say));
        assert.ok(end <= width + 0.5, `${say}: ends at ${end}`);
        assert.ok(Math.max(...p.lots.flatMap((l) => l.towers.map((t) => t.n))) * p.storey <= 126, say);
        assert.ok(p.tower >= 3, `${say}: tower ${p.tower}`);
      }
});

test("fewer devices are seen from closer by", () => {
  const h = [22, 240, 800].map((n) => planTown([n], [60], 976, 126).storey);
  assert.ok(h[0] > h[1] && h[1] > h[2], String(h));
});

test("names lose only a shared start that ends at a separator", () => {
  assert.deepEqual(shortNames(["SITE-A", "SITE-B"]), ["A", "B"]);
  assert.deepEqual(shortNames(["总部机房", "总部库房"]), ["总部机房", "总部库房"]);
  assert.deepEqual(shortNames(["SITE-", "SITE-B"]), ["SITE-", "SITE-B"]);
  assert.deepEqual(shortNames(["SITE-A"]), ["SITE-A"]);
});
