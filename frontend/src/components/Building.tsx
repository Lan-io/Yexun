import type { CSSProperties } from "react";

/** What is wrong inside, as the floors under the roof show it. */
export interface Trouble {
  severity: string | null | undefined;
  held?: boolean;
  /** It was there the night before too: a dimmer light. */
  old?: boolean;
}

const PITCH = 7;
const FLOOR = 11;
/** More floors for the graver problem, so it reads without the colour too. */
const FLOORS: Record<string, number> = { P0: 3, P1: 2, P2: 1 };

/**
 * A device as a building. As many windows are lit as the device has ports up, counted in shares,
 * from the ground floor; warm ones only where the report found nothing wrong. A problem lights
 * whole floors under the roof in the colour of its severity.
 */
export function Building({
  x,
  w,
  tall,
  ground,
  lit,
  calm,
  dark,
  trouble,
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
  trouble?: Trouble | null;
  title?: string;
  /** 0–1 along the round; the lamp lights it when it comes by. */
  at?: number;
}) {
  const s = (trouble?.severity ?? "").toUpperCase();
  const floors = trouble && !dark ? (FLOORS[s] ?? 1) : 0;
  const cols = Math.max(1, Math.floor((w - 3) / PITCH));
  const rows = Math.max(0, Math.floor((tall - 4 - floors * FLOOR) / PITCH));
  const inset = Math.round((w - (cols * PITCH - 3)) / 2);
  const on = lit === null ? 0 : Math.max(lit > 0 ? 1 : 0, Math.round(lit * cols * rows));
  return (
    <g
      className="yx-house"
      data-dark={dark || undefined}
      data-calm={calm ? "" : undefined}
      data-s={trouble ? s : undefined}
      data-held={trouble?.held || undefined}
      data-old={trouble?.old || undefined}
      style={{ "--x": at } as CSSProperties}
    >
      {title && <title>{title}</title>}
      <rect className="yx-wall" x={dark ? x + 0.5 : x} y={ground - tall + (dark ? 0.5 : 0)} width={dark ? w - 1 : w} height={tall} />
      {!dark &&
        Array.from({ length: cols * rows }, (_, i) => (
          <rect
            key={i}
            className="yx-window"
            data-on={i < on || undefined}
            x={x + inset + (i % cols) * PITCH}
            y={ground - PITCH - Math.floor(i / cols) * PITCH}
            width="4"
            height="4"
          />
        ))}
      {Array.from({ length: floors }, (_, i) => (
        <rect key={`f${i}`} className="yx-floor" x={x + 2} y={ground - tall + 3 + i * FLOOR} width={Math.max(2, w - 4)} height={FLOOR - 3} />
      ))}
    </g>
  );
}
