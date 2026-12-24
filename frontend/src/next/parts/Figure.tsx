import { useId, useMemo, useRef, type ReactNode } from "react";
import { curveRange } from "../lib/board";
import { useNightPick, type NightPick } from "./useNightPick";
import { useSize } from "./useSize";

/** A small panel with one figure and its nights. */
export function Figure({ name, value, note, hot, children }: { name: string; value: ReactNode; note: ReactNode; hot?: boolean; children: ReactNode }) {
  return (
    <section className="pane figure" aria-label={name}>
      <header>
        <p>{name}</p>
        <strong className="num">{value}</strong>
        <p data-hot={hot || undefined}>{note}</p>
      </header>
      {children}
    </section>
  );
}

export function rangeText(values: (number | null)[], unit: string): string {
  const known = values.filter((value): value is number => value !== null).map(Math.round);
  return known.length ? `近 ${values.length} 夜，最低 ${Math.min(...known)}${unit}，最高 ${Math.max(...known)}${unit}` : "没有数据";
}

/** A value a night as a line over fine strokes. It breaks where a night has no value. */
export function Curve({
  values,
  none,
  dashed,
  pick,
  label,
  range,
  limit,
}: {
  values: (number | null)[];
  none: string;
  dashed?: boolean;
  pick: NightPick;
  label: string;
  /** Bottom and top of the scale; as close as the values allow when left out. */
  range?: [low: number, high: number];
  /** Where the report starts to call it P2. */
  limit?: number;
}) {
  const box = useRef<HTMLDivElement>(null);
  const [width, height] = useSize(box);
  const handlers = useNightPick(pick);
  const id = useId();
  const [from, to] = range ?? [];
  const { line, strokes, points, bound } = useMemo(() => {
    const [low, high] = from === undefined || to === undefined ? curveRange(values) : [from, to];
    const y = (value: number) => 10 + (1 - (Math.min(value, high) - low) / (high - low)) * (height - 16);
    const step = width / Math.max(1, values.length);
    const at = values.map((value, i) => (value === null ? null : ([(i + 0.5) * step, y(value)] as const)));
    let path = "";
    let fine = "";
    at.forEach((point, i) => {
      if (!point) return;
      const [x, y] = point;
      const next = at[i + 1];
      const [first, final] = [!at[i - 1], !next];
      // The first and the last night reach the edge of the panel.
      path += `${first ? `M${(i ? x : 0).toFixed(1)} ${y.toFixed(1)}L` : "L"}${x.toFixed(1)} ${y.toFixed(1)}`;
      if (final) path += `L${(i === at.length - 1 ? width : x + 0.1).toFixed(1)} ${y.toFixed(1)}`;
      for (const part of [0, 0.5]) {
        const y2 = next ? y + (next[1] - y) * part : y;
        if (!part || next) fine += `M${(x + step * part).toFixed(1)} ${y2.toFixed(1)}V${height}`;
      }
    });
    return { line: path, strokes: fine, points: at, bound: limit === undefined ? null : y(limit) };
  }, [values, width, height, from, to, limit]);
  const point = pick.at === null ? null : points[pick.at];
  return (
    <div className="figure-plot" ref={box} role="img" aria-label={none || label} {...handlers}>
      {none && <p>{none}</p>}
      {width > 0 && values.length > 0 && (
        <svg width={width} height={height}>
          <defs>
            <linearGradient id={id} gradientUnits="userSpaceOnUse" x1="0" y1="8" x2="0" y2={height}>
              <stop className="fade-from" />
              <stop className="fade-to" offset=".96" />
            </linearGradient>
          </defs>
          {bound !== null && <path className="curve-limit" d={`M0 ${bound.toFixed(1)}H${width}`} />}
          <g className="wipe">
            <path d={strokes} stroke={`url(#${id})`} strokeWidth="1.15" />
            <path className="curve" d={line} data-dashed={dashed || undefined} />
          </g>
          {pick.at !== null && (
            <g className="curve-at" transform={`translate(${((pick.at + 0.5) * width) / values.length} 0)`}>
              <path d={`M0 0V${height}`} />
              {point && <circle r="3.6" cy={point[1]} />}
            </g>
          )}
        </svg>
      )}
    </div>
  );
}
