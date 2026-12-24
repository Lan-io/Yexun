/** LAN-257: the LAN-211 map as the new cockpit shows it. Pure: what is lit, what flows where, where it stands in space. */
import { EDGES as DRAWN, layerOf, layoutMap, MIN_W, NODES, PHASES, STAGES, type ArchEdge, type ArchNode, type Layer } from "../../lib/archmap.ts";

export type Part = "all" | Layer;
export const PARTS: [Part, string][] = [
  ["all", "全部"],
  ["main", "夜间日批"],
  ["ai", "本地 AI"],
  ["demo", "云端演示"],
];

/**
 * As `/deck/arch` draws it, but for the demo: the data set is published to the demo itself, and the
 * gate stands before the visitors, not between the two.
 */
export const EDGES: ArchEdge[] = DRAWN.map((edge) => {
  if (edge.id === "e-demo-gate") return { ...edge, id: "e-demo-cloud", to: "cloud" };
  return edge.id === "e-gate-cloud" ? { ...edge, both: true } : edge;
});

const BY_ID = new Map(NODES.map((node) => [node.id, node]));

/** From left to right and top to bottom, one part after the other: the order of the list and of the numbers. */
export const ORDER: ArchNode[] = (["main", "ai", "demo"] as const).flatMap((layer) => {
  const { boxes } = layoutMap(MIN_W);
  return NODES.filter((node) => layerOf(node) === layer).sort((a, b) => a.c - b.c || boxes[a.id].y - boxes[b.id].y);
});
const NUMBER = new Map(ORDER.map((node, i) => [node.id, i + 1]));

export function nodeOf(id: string): ArchNode {
  const node = BY_ID.get(id);
  if (!node) throw new Error(`no such component: ${id}`);
  return node;
}

export const numberOf = (id: string): number => NUMBER.get(id) ?? 0;

/** Parts of the nightly chain that the two others start from or end in. */
const SHARED: Record<Part, string[]> = { all: [], main: [], ai: ["storage", "api", "spa"], demo: ["storage", "api"] };

export function nodesOfPart(part: Part): string[] {
  return NODES.filter((node) => part === "all" || layerOf(node) === part || SHARED[part].includes(node.id)).map((node) => node.id);
}

/** One night, step by step. Which lines a step uses is written on the lines themselves. The name is in two halves: two lines on a phone. */
const STEP = [
  ["basic", "基础", "巡检"],
  ["standard", "标准", "巡检"],
  ["report", "拂晓", "简报"],
  ["registry", "登记表", "与索引"],
  ["serve", "驾驶舱", "与问答"],
  ["assist", "AI", "解读"],
  ["demo", "脱敏", "发布"],
] as const;
export type StepKey = (typeof STEP)[number][0];
export const STEPS = PHASES.map((phase, i) => ({
  key: STEP[i][0],
  /** Only a time of the clock: the order already says that a step follows the one before it. */
  at: /^\d/.test(phase.at) ? phase.at : "",
  name: [STEP[i][1], STEP[i][2]] as const,
  edges: EDGES.filter((edge) => edge.phases.includes(phase.key)).map((edge) => edge.id),
}));

export interface Scope {
  part: Part;
  /** Index into STEPS, or -1. */
  step: number;
}

export function nodesInScope({ part, step }: Scope): string[] {
  if (step < 0) return nodesOfPart(part);
  return [...new Set(EDGES.filter((edge) => STEPS[step].edges.includes(edge.id)).flatMap((edge) => [edge.from, edge.to]))];
}

export interface Lit {
  nodes: Set<string>;
  edges: Set<string>;
}

/** What stands in the light: a component with its neighbours, or else the chosen part or step. */
export function litOf(scope: Scope, component: string | null): Lit {
  if (component) {
    const edges = EDGES.filter((edge) => edge.from === component || edge.to === component);
    return { nodes: new Set([component, ...edges.flatMap((edge) => [edge.from, edge.to])]), edges: new Set(edges.map((edge) => edge.id)) };
  }
  const nodes = new Set(nodesInScope(scope));
  const edges = scope.step < 0 ? EDGES.filter((edge) => nodes.has(edge.from) && nodes.has(edge.to)).map((edge) => edge.id) : STEPS[scope.step].edges;
  return { nodes, edges: new Set(edges) };
}

/** What comes before and after a component. A request with its answer counts once, as both. */
export function flowsOf(id: string): { from: ArchNode[]; to: ArchNode[]; both: ArchNode[] } {
  const others = (edges: ArchEdge[]) => [...new Set(edges.map((edge) => (edge.from === id ? edge.to : edge.from)))].map(nodeOf);
  return {
    from: others(EDGES.filter((edge) => !edge.both && edge.to === id)),
    to: others(EDGES.filter((edge) => !edge.both && edge.from === id)),
    both: others(EDGES.filter((edge) => edge.both && (edge.from === id || edge.to === id))),
  };
}

/** The stages are those of the nightly batch. The two other parts have none: their components follow the data. */
export const LIST = PARTS.filter(([part]) => part !== "all").map(([part, name]) => {
  const own = ORDER.filter((node) => layerOf(node) === part);
  const groups: { stage: string | null; nodes: ArchNode[] }[] =
    part === "main" ? STAGES.map((stage, c) => ({ stage: stage.name, nodes: own.filter((node) => node.c === c) })) : [{ stage: null, nodes: own }];
  return { part: part as Layer, name, stages: groups.filter(({ nodes }) => nodes.length > 0) };
});

/* ---------------------------------------------------------------- in space */

/** The map lies on three steps, x to the right, z towards the viewer. One unit is about one component. */
export const MAP = layoutMap(MIN_W);
{
  // Around the front of the gate.
  const { demo, gate, cloud } = MAP.boxes;
  const front = 696;
  const [out, back] = [(demo.x + demo.w + gate.x) / 2, (gate.x + gate.w + cloud.x) / 2];
  const [leave, arrive] = [demo.y + demo.h / 2, cloud.y + cloud.h / 2 + 12];
  MAP.paths["e-demo-cloud"] = [[demo.x + demo.w, leave], [out, leave], [out, front], [back, front], [back, arrive], [cloud.x, arrive]];
}
const SCALE_X = 0.0112;
const SCALE_Z = 0.0236;
export const toX = (x: number): number => (x - MIN_W / 2) * SCALE_X;
export const toZ = (y: number): number => (y - 352) * SCALE_Z;

/** Where one step ends and the next begins, on the map. */
const STEP_AT = [414, 596];
const DROP = 0.34;
export const levelOf = (y: number): number => (y < STEP_AT[0] ? 0 : y < STEP_AT[1] ? -DROP : -2 * DROP);

/** The three plates: from, to on the map, height of the top, and the left edge. */
export const PLATES = [
  { layer: "main", from: 8, to: 411, left: 0 },
  { layer: "ai", from: 415, to: 593, left: 0 },
  { layer: "demo", from: 597, to: 706, left: 620 },
] as const;

export type Point3 = [number, number, number];

/** Half the width of a body, on the map. */
const BODY_HALF = 62;
/** Height of a line above its plate. */
const LINE = 0.075;

/** The corners of a line. It runs on under the bodies it joins, and down the side of a plate where it leaves it. */
export function cornersOf(edge: string): Point3[] {
  const path = MAP.paths[edge].map(([x, y]) => [x, y] as [number, number]);
  const extend = (end: [number, number], next: [number, number]) => {
    const flat = end[1] === next[1];
    const axis = flat ? 0 : 1;
    end[axis] += Math.sign(end[axis] - next[axis]) * (flat ? 44 : 10);
  };
  extend(path[0], path[1]);
  extend(path[path.length - 1], path[path.length - 2]);
  // A line that comes down beside a body, not onto it, turns in to its side.
  const { from, to } = EDGES.find(({ id }) => id === edge)!;
  const turnIn = (end: [number, number], next: [number, number], node: string): [number, number][] => {
    const { x, y, w, h } = MAP.boxes[node];
    const middle = x + w / 2;
    if (end[0] !== next[0] || Math.abs(end[0] - middle) < BODY_HALF) return [end];
    return [
      [middle + Math.sign(end[0] - middle) * (BODY_HALF - 8), y + h / 2],
      [end[0], y + h / 2],
    ];
  };
  path.splice(0, 1, ...turnIn(path[0], path[1], from));
  path.splice(-1, 1, ...turnIn(path[path.length - 1], path[path.length - 2], to).reverse());
  const out: Point3[] = [];
  path.forEach(([x, y], i) => {
    if (i > 0 && path[i - 1][0] === x) {
      const before = path[i - 1][1];
      const down = Math.sign(y - before);
      const crossed = STEP_AT.filter((at) => (before - at) * (y - at) < 0).sort((a, b) => (a - b) * down);
      for (const at of crossed)
        for (const side of [-down, down]) out.push([toX(x), levelOf(at + side) + LINE, toZ(at + 1.8)]);
    }
    out.push([toX(x), levelOf(y) + LINE, toZ(y)]);
  });
  return out.filter((p, i) => i === 0 || Math.hypot(p[0] - out[i - 1][0], p[1] - out[i - 1][1], p[2] - out[i - 1][2]) > 0.01);
}

/** The way of the lamp: from the devices to the cockpit. The second value walks a line against its direction. */
export const PATROL: [string, boolean][] = [
  ["e-ssh-devices", true],
  ["e-collect-ssh", true],
  ["e-collect-parsers", false],
  ["e-parsers-storage", false],
  ["e-storage-analysis", false],
  ["e-analysis-report", false],
  ["e-report-index", false],
  ["e-index-api", false],
  ["e-api-entry", false],
  ["e-entry-spa", false],
];

/* ------------------------------------------------------------------ names */

/** Left, right, top, bottom in pixels. */
export type Box = [number, number, number, number];
export interface Name {
  /** The point under the front edge of the component. */
  x: number;
  y: number;
  /** The component on the screen. */
  body: Box;
  width: number;
  height: number;
  /** The first to choose a place. */
  first: number;
  lit: boolean;
  /** Which of the places it has now; it keeps it when another is only a little better. */
  was: number | null;
}

const overlap = (a: Box, b: Box): number =>
  Math.max(0, Math.min(a[1], b[1]) - Math.max(a[0], b[0])) * Math.max(0, Math.min(a[3], b[3]) - Math.max(a[2], b[2]));

/** Dearer the further a place is from where one looks for a name: under the front edge. */
const COST = [0, 26, 30, 34, 38, 30, 34, 60];

/** Closer than this two names read as one, and a name seems to belong to the next component. */
const APART = 12;
const grown = ([left, right, top, low]: Box): Box => [left - APART, right + APART, top - APART, low + APART];

/** Puts every name where it covers the least: below the component, beside it, at a corner, above. `lines` are points along the lines. */
export function placeNames(names: Name[], lines: [number, number][], width: number, bottom: number): { x: number; y: number; place: number }[] {
  const out: { x: number; y: number; place: number }[] = names.map(() => ({ x: 0, y: 0, place: 0 }));
  const taken: Box[] = [];
  const order = names.map((_, i) => i).sort((a, b) => names[b].first - names[a].first || a - b);
  for (const i of order) {
    const { x, y, body, width: w, height: h, was } = names[i];
    const [left, right, top, low] = body;
    const middle = (top + low) / 2 - h / 2 + 4;
    const spots: [number, number][] = [
      [x - w / 2, y + 4],
      [right + 3, middle],
      [left - w - 3, middle],
      [right - w * 0.35, low - 2],
      [left - w * 0.65, low - 2],
      [right + 1, low - h],
      [left - w - 1, low - h],
      [(left + right) / 2 - w / 2, top - h - 4],
    ];
    let least = Infinity;
    spots.forEach(([sx, sy], place) => {
      const box: Box = [sx, sx + w, sy, sy + h];
      let cost = COST[place] - (was === place ? 22 : 0);
      names.forEach((other, j) => {
        cost += overlap(box, other.body) * (j === i ? 0.25 : other.lit ? 1.1 : 0.35);
        if (j !== i) cost += overlap(box, grown(other.body)) * 0.12;
      });
      for (const other of taken) cost += overlap(box, other) * 2.2 + overlap(box, grown(other)) * 0.4;
      for (const [px, py] of lines) if (px > box[0] && px < box[1] && py > box[2] && py < box[3]) cost += 9;
      if (sx < 4 || sx + w > width - 4 || sy < 4 || sy + h > bottom) cost += 6000;
      if (cost < least) {
        least = cost;
        out[i] = { x: sx, y: sy, place };
      }
    });
    taken.push([out[i].x, out[i].x + w, out[i].y, out[i].y + h]);
  }
  return out;
}
