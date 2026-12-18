import assert from "node:assert/strict";
import test from "node:test";
import { EDGES, MIN_W, NODES, VIEW_H, layoutMap } from "../src/lib/archmap.ts";

const WIDTHS = [MIN_W, 1700, 2000, 2400];
const segs = (pts) => pts.slice(1).map((b, i) => [pts[i], b]);
const between = (v, a, b) => v > Math.min(a, b) && v < Math.max(a, b);

/** Proper crossing of a horizontal and a vertical segment. */
function cross([a, b], [c, d]) {
  const h = a[1] === b[1];
  if (h === (c[1] === d[1])) return false;
  const [p, q] = h ? [[a, b], [c, d]] : [[c, d], [a, b]];
  return between(q[0][0], p[0][0], p[1][0]) && between(p[0][1], q[0][1], q[1][1]);
}

test("LAN-211: every edge joins two known components and has an orthogonal path", () => {
  const ids = new Set(NODES.map((n) => n.id));
  assert.equal(ids.size, NODES.length);
  assert.equal(new Set(NODES.map((n) => n.no)).size, NODES.length);
  const { boxes, paths } = layoutMap(MIN_W);
  assert.deepEqual(Object.keys(paths).sort(), EDGES.map((e) => e.id).sort());
  const onBorder = ([x, y], b) =>
    ((x === b.x || x === b.x + b.w) && y >= b.y && y <= b.y + b.h) || ((y === b.y || y === b.y + b.h) && x >= b.x && x <= b.x + b.w);
  for (const e of EDGES) {
    assert.ok(ids.has(e.from) && ids.has(e.to), e.id);
    const pts = paths[e.id];
    for (const [a, b] of segs(pts)) assert.ok(a[0] === b[0] || a[1] === b[1], `${e.id} is not orthogonal`);
    assert.ok(onBorder(pts[0], boxes[e.from]), `${e.id} starts off its box`);
    assert.ok(onBorder(pts[pts.length - 1], boxes[e.to]), `${e.id} ends off its box`);
  }
});

test("LAN-211: boxes stay on the canvas and apart, and no line runs through a box", () => {
  for (const width of WIDTHS) {
    const { w, boxes, paths } = layoutMap(width);
    const list = Object.entries(boxes);
    for (const [id, b] of list) {
      assert.ok(b.x >= 0 && b.y >= 0 && b.x + b.w <= w && b.y + b.h <= VIEW_H, id);
      for (const [other, o] of list)
        if (id !== other) assert.ok(b.x + b.w < o.x || o.x + o.w < b.x || b.y + b.h < o.y || o.y + o.h < b.y, `${id} / ${other}`);
    }
    for (const [edge, pts] of Object.entries(paths))
      for (const [a, b] of segs(pts))
        for (const [id, n] of list) {
          const hit =
            Math.max(a[0], b[0]) > n.x && Math.min(a[0], b[0]) < n.x + n.w && Math.max(a[1], b[1]) > n.y && Math.min(a[1], b[1]) < n.y + n.h;
          assert.ok(!hit, `${edge} runs through ${id} at ${w}`);
        }
  }
});

test("LAN-211: only the demo export crosses other lines", () => {
  for (const width of WIDTHS) {
    const { paths } = layoutMap(width);
    const found = new Set();
    for (let i = 0; i < EDGES.length; i++)
      for (let j = i + 1; j < EDGES.length; j++)
        if (segs(paths[EDGES[i].id]).some((s) => segs(paths[EDGES[j].id]).some((t) => cross(s, t)))) found.add(`${EDGES[i].id} x ${EDGES[j].id}`);
    assert.deepEqual([...found].sort(), ["e-assist-briefing x e-storage-demo", "e-assist-fault x e-storage-demo", "e-qa-llm x e-storage-demo"]);
  }
});

test("LAN-211: the main line only moves right or within a stage, and labels fit their box", () => {
  const col = Object.fromEntries(NODES.map((n) => [n.id, n.c]));
  for (const e of EDGES.filter((x) => x.main && x.id !== "e-ssh-devices")) assert.ok(col[e.to] >= col[e.from], e.id);
  const width = (text, size) => [...text].reduce((s, ch) => s + (ch.charCodeAt(0) > 0x2e7f ? size : size * 0.6), 0);
  const { nodeW } = layoutMap(MIN_W);
  for (const n of NODES) {
    assert.ok(width(n.sub, 12) <= nodeW - 22, `${n.id}: ${n.sub}`);
    assert.ok(width(n.title, 17) <= nodeW - 50, `${n.id}: ${n.title}`);
  }
});
