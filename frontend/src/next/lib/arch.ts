/** LAN-248: the LAN-211 map as the new cockpit draws it. Pure; components and lines come from `lib/archmap.ts`. */
import { EDGES, layerOf, layoutMap, MIN_W, NODES, STAGES, type ArchEdge, type ArchNode, type Layer } from "../../lib/archmap.ts";

export const LAYERS: [Layer, string][] = [
  ["main", "夜间日批"],
  ["ai", "本地 AI"],
  ["demo", "云端演示"],
];

/** Drawn once at this width and stretched to the sheet: boxes in per cent, line widths fixed. */
export const MAP = layoutMap(MIN_W);

/** The component on show first, and the one a filter moves to when the selected one is outside it. */
const FIRST: Record<Layer, string> = { main: "storage", ai: "assist", demo: "demo" };

const BY_ID = new Map(NODES.map((node) => [node.id, node]));

export function nodeOf(id: string): ArchNode {
  return BY_ID.get(id) ?? BY_ID.get(FIRST.main)!;
}

export function pickFor(layer: Layer | "", current: string): string {
  return layer === "" || layerOf(nodeOf(current)) === layer ? current : FIRST[layer];
}

/** A line out of the nightly chain into a band belongs to the band. */
export function layerOfEdge(edge: ArchEdge): Layer {
  const from = layerOf(nodeOf(edge.from));
  return from === "main" ? layerOf(nodeOf(edge.to)) : from;
}

/** Names before and after a component. A request with its answer counts on both sides only once, as what it is. */
export function flowsOf(id: string): { from: string[]; to: string[]; both: string[] } {
  const names = (edges: ArchEdge[]) => [...new Set(edges.map((edge) => nodeOf(edge.from === id ? edge.to : edge.from).title))];
  return {
    from: names(EDGES.filter((edge) => !edge.both && edge.to === id)),
    to: names(EDGES.filter((edge) => !edge.both && edge.from === id)),
    both: names(EDGES.filter((edge) => edge.both && (edge.from === id || edge.to === id))),
  };
}

/** For a phone: every layer by stage, top to bottom as on the map. */
export function stagesOf(layer: Layer): { stage: string; nodes: ArchNode[] }[] {
  return STAGES.map((stage, c) => ({
    stage: stage.name,
    nodes: NODES.filter((node) => node.c === c && layerOf(node) === layer).sort((a, b) => MAP.boxes[a.id].y - MAP.boxes[b.id].y),
  })).filter((group) => group.nodes.length > 0);
}

/** Folder notes short enough for the box at its narrowest. */
export const FOLDER_NOTE: Record<string, string> = { "data/": "结构化", "reports/": "简报、登记" };
