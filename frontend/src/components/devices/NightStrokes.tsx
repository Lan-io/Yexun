import type { NightCell } from "../../lib/devices";

/** One device, one row: a stroke for every night the report found something. */
export function NightStrokes({ nights, span, label }: { nights: NightCell[]; span: number; label: string }) {
  const bad = nights.filter((n) => n.k === "P0" || n.k === "P1" || n.k === "P2").length;
  const gaps = nights.filter((n) => n.k === "gap").length;
  return (
    <span className="yx-strokes" role="img" aria-label={`${label} 近 ${span} 夜有 ${bad} 夜出现 P0 到 P2${gaps ? `，${gaps} 夜没有数据或简报` : ""}`}>
      {nights.map((n) => (
        <i key={n.i} data-k={n.k} data-now={n.i === span - 1 || undefined} style={{ gridColumnStart: n.i + 1 }} />
      ))}
    </span>
  );
}
