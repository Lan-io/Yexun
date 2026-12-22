import type { MouseEvent } from "react";
import { num } from "../lib/format";
import { curve } from "../lib/trend";

/** One reading over the nights. Several of these share one pointer, so a night lines up in all. */
export function Trend({
  name,
  unit = "",
  values,
  dates,
  hover,
  onHover,
  onNight,
  floor,
  ceil,
  limits = [],
  format = (v) => num(v, Number.isInteger(v) ? 0 : 1),
}: {
  name: string;
  unit?: string;
  values: (number | null | undefined)[];
  dates: string[];
  hover: number | null;
  onHover: (i: number | null) => void;
  onNight?: (date: string) => void;
  floor?: number;
  ceil?: number;
  /** Lines the report judges by. */
  limits?: number[];
  format?: (v: number) => string;
}) {
  const c = curve(values, floor, ceil);
  const at = hover ?? dates.length - 1;
  const v = values[at];
  const under = (e: MouseEvent<HTMLElement>) => {
    const r = e.currentTarget.getBoundingClientRect();
    return Math.max(0, Math.min(dates.length - 1, Math.floor(((e.clientX - r.left) / r.width) * dates.length)));
  };
  const said = c.low === null || c.high === null ? "没有数据" : `最低 ${format(c.low)}${unit}，最高 ${format(c.high)}${unit}`;
  return (
    <figure className="yx-trend">
      <figcaption>
        <span>{name}</span>
        <b>{typeof v === "number" ? `${format(v)}${unit}` : "—"}</b>
      </figcaption>
      <div
        className="yx-trend-plot"
        role="img"
        aria-label={`${name}，${dates.length} 夜，${said}`}
        onMouseMove={(e) => onHover(under(e))}
        onMouseLeave={() => onHover(null)}
        onClick={(e) => onNight?.(dates[under(e)])}
      >
        <svg viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true">
          {limits.map((l) => {
            const y = 100 - ((l - (floor ?? 0)) / ((ceil ?? 100) - (floor ?? 0))) * 100;
            return <path key={l} d={`M0 ${y}H100`} className="yx-trend-limit" />;
          })}
          <path d={c.path} className="yx-trend-line" />
        </svg>
        <i className="yx-trend-at" style={{ left: `${((at + 0.5) / dates.length) * 100}%` }} data-on={hover !== null || undefined}>
          {typeof c.y[at] === "number" && <i style={{ top: `${c.y[at]}%` }} />}
        </i>
      </div>
      <small>{c.low === null ? "没有数据" : c.low === c.high ? "一直没变" : `${format(c.low)} 到 ${format(c.high as number)}${unit}`}</small>
    </figure>
  );
}
