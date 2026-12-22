import type { CSSProperties } from "react";

/**
 * A device as a building. As many windows are lit as the device has ports up, counted in
 * shares, from the ground floor. Warm windows only where the report found nothing wrong.
 */
export function Building({
  x,
  w,
  tall,
  ground,
  lit,
  calm,
  dark,
  title,
  at = 0,
}: {
  x: number;
  w: number;
  tall: number;
  /** y of the street. */
  ground: number;
  /** Share of ports that are up; null = not known. */
  lit: number | null;
  calm: boolean;
  /** Not collected: an outline. */
  dark: boolean;
  title?: string;
  /** 0–1 along the round; the lamp lights it when it comes by. */
  at?: number;
}) {
  const cols = Math.max(1, Math.floor((w - 3) / 5));
  const rows = Math.max(1, Math.floor((tall - 5) / 6));
  const inset = Math.round((w - (cols * 5 - 2)) / 2);
  const on = lit === null ? 0 : Math.max(lit > 0 ? 1 : 0, Math.round(lit * cols * rows));
  return (
    <g className="yx-house" data-dark={dark || undefined} data-calm={calm ? "" : undefined} style={{ "--x": at } as CSSProperties}>
      {title && <title>{title}</title>}
      <rect className="yx-wall" x={dark ? x + 0.5 : x} y={ground - tall + (dark ? 0.5 : 0)} width={dark ? w - 1 : w} height={tall} />
      {!dark &&
        Array.from({ length: cols * rows }, (_, i) => (
          <rect
            key={i}
            className="yx-window"
            data-on={i < on || undefined}
            x={x + inset + (i % cols) * 5}
            y={ground - 7 - Math.floor(i / cols) * 6}
            width="3"
            height="3"
          />
        ))}
    </g>
  );
}
