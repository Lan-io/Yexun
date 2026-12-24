import assert from "node:assert/strict";
import { existsSync, readdirSync, readFileSync } from "node:fs";
import test from "node:test";
import { EDGES as DRAWN, NODES, PHASES, STAGES } from "../src/lib/archmap.ts";
import { cornersOf, EDGES, flowsOf, levelOf, LIST, litOf, MAP, nodeOf, nodesOfPart, numberOf, ORDER, PATROL, placeNames, STEPS, toX, toZ } from "../src/next/lib/arch.ts";

const read = (path) => readFileSync(new URL(path, import.meta.url), "utf8");
const ids = NODES.map((node) => node.id).sort();

test("the list holds every component once, with the number that stands in the picture", () => {
  const listed = LIST.flatMap(({ stages }) => stages.flatMap(({ nodes }) => nodes));
  assert.deepEqual(listed.map((node) => node.id).sort(), ids);
  assert.deepEqual(listed.map((node) => numberOf(node.id)), ORDER.map((_, i) => i + 1));
  assert.throws(() => nodeOf("nowhere"));
  // The stages belong to the nightly batch: a model does not "collect" and a gate does not "judge".
  assert.deepEqual(LIST.map(({ stages }) => stages.map(({ stage }) => stage).filter(Boolean).length), [STAGES.length, 0, 0]);
});

test("a night has the steps of the map, and every line is used by one of them", () => {
  assert.equal(STEPS.length, PHASES.length);
  assert.deepEqual(STEPS.map((step) => step.name.join("")).filter((name) => /\d|随后|随时|手动/.test(name)), [], "a step has a name and nothing else");
  for (const step of STEPS) assert.ok(step.edges.length > 0, step.key);
  assert.deepEqual([...new Set(STEPS.flatMap((step) => step.edges))].sort(), EDGES.map((edge) => edge.id).sort());
});

test("the demo gets its data past the gate, and the gate stands before its visitors", () => {
  const titles = (nodes) => nodes.map((node) => node.id);
  assert.deepEqual(titles(flowsOf("demo").to), ["cloud"]);
  assert.deepEqual([titles(flowsOf("gate").from), titles(flowsOf("gate").to), titles(flowsOf("gate").both)], [[], [], ["cloud"]]);
  // Everything else as in the map of /deck.
  const kept = (edges) => edges.filter(({ id }) => !["e-demo-gate", "e-demo-cloud", "e-gate-cloud"].includes(id));
  assert.deepEqual(kept(EDGES), kept(DRAWN));
  assert.equal(EDGES.length, DRAWN.length);
});

test("a component stands in the light with its neighbours, a part without the others", () => {
  const all = { part: "all", step: -1 };
  const { nodes, edges } = litOf(all, "analysis");
  assert.ok(nodes.has("analysis") && nodes.has("storage") && nodes.has("report") && !nodes.has("devices"));
  for (const id of edges) assert.ok([EDGES.find((edge) => edge.id === id)].some((edge) => edge.from === "analysis" || edge.to === "analysis"));
  assert.equal(litOf(all, null).nodes.size, NODES.length);
  assert.equal(litOf(all, null).edges.size, EDGES.length);
  const demo = litOf({ part: "demo", step: -1 }, null);
  assert.deepEqual([...demo.nodes].sort(), nodesOfPart("demo").sort());
  assert.ok(!demo.nodes.has("llm") && !demo.nodes.has("devices"));
});

test("what comes before and after agrees from both ends", () => {
  for (const { id } of NODES) {
    const { from, to, both } = flowsOf(id);
    assert.ok(from.length + to.length + both.length > 0, id);
    for (const other of from) assert.ok(flowsOf(other.id).to.some((node) => node.id === id), `${other.id} -> ${id}`);
    for (const other of both) assert.ok(flowsOf(other.id).both.some((node) => node.id === id), `${other.id} <-> ${id}`);
  }
});

test("a line in space reaches both bodies and keeps to the height of the plates", () => {
  for (const edge of EDGES) {
    const corners = cornersOf(edge.id);
    for (const [node, [x, , z]] of [[edge.from, corners[0]], [edge.to, corners.at(-1)]]) {
      const box = MAP.boxes[node];
      assert.ok(Math.abs(x - toX(box.x + box.w / 2)) < 0.76, `${edge.id} ends beside ${node}`);
      assert.ok(Math.abs(z - toZ(box.y + box.h / 2)) < (box.h * 0.0236) / 2 + 0.01, `${edge.id} ends before ${node}`);
    }
    for (const [, y] of corners) assert.ok(y > levelOf(9999) && y < 0.1);
  }
  // The lamp walks lines that join up.
  let at = "devices";
  for (const [id, back] of PATROL) {
    const edge = EDGES.find((one) => one.id === id);
    assert.equal(back ? edge.to : edge.from, at);
    at = back ? edge.from : edge.to;
  }
  assert.equal(at, "spa");
});

test("names stay in the picture and off each other", () => {
  const name = (x, y, first = 0) => ({ x, y, body: [x - 30, x + 30, y - 40, y], width: 70, height: 19, first, lit: true, was: null });
  const placed = placeNames([name(200, 200, 1), name(230, 205), name(20, 100), name(390, 296)], [], 400, 300);
  for (const { x, y } of placed) assert.ok(x >= 4 && x + 70 <= 396 && y >= 4 && y + 19 <= 300);
  const [a, b] = placed;
  assert.ok(Math.abs(a.x - b.x) >= 70 || Math.abs(a.y - b.y) >= 19);
  // A line under the usual place sends the name elsewhere.
  const line = [170, 180, 190, 200, 210, 220, 230].map((x) => [x, 212]);
  assert.equal(placeNames([name(200, 200)], [], 400, 300)[0].place, 0);
  assert.notEqual(placeNames([name(200, 200)], line, 400, 300)[0].place, 0);
});

test("three.js comes only with the architecture, in one version, with its licence", () => {
  const pinned = JSON.parse(read("../package.json")).dependencies.three;
  assert.match(pinned, /^\d+\.\d+\.\d+$/);
  assert.match(read("../src/next/assets/LICENSE-three.txt"), /The MIT License/);
  const page = read("../src/next/pages/Arch.tsx");
  assert.match(page, /import\("\.\/arch\/scene"\)/);
  assert.match(page, /import type \{ ArchScene \}/);
  const sources = readdirSync(new URL("../src/", import.meta.url), { recursive: true }).map(String).filter((file) => /\.tsx?$/.test(file));
  const users = sources.filter((file) => /from "three["/]/.test(read(`../src/${file}`))).map((file) => file.replaceAll("\\", "/"));
  assert.deepEqual(users.sort(), ["next/pages/arch/scene.ts", "next/pages/arch/shapes.ts", "next/pages/arch/wires.ts"]);
});

test("without WebGL there is a picture, and page and scene change shape at the same width", () => {
  for (const name of ["wide", "phone"]) assert.ok(existsSync(new URL(`../src/next/assets/arch-${name}.webp`, import.meta.url)));
  const narrow = Number(read("../src/next/pages/arch/scene.ts").match(/NARROW = (\d+)/)[1]);
  assert.match(read("../src/next/styles/arch.css"), new RegExp(`min-width: ${narrow}px`));
});
