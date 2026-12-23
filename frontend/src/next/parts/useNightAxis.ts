import { useRef, useState, type PointerEvent, type RefObject } from "react";

export interface NightAxis {
  /** The element whose width is the axis: one column per night. */
  axis: RefObject<HTMLDivElement>;
  /** The night pointed at. */
  at: number | null;
  area: {
    onPointerMove: (event: PointerEvent) => void;
    onPointerLeave: (event: PointerEvent) => void;
    onPointerUp: (event: PointerEvent) => void;
  };
}

/**
 * Pointing at a night on a shared date axis. A mouse opens the night it points at; a finger first
 * names it and opens it with the second tap.
 */
export function useNightAxis(count: number, onOpen: (at: number) => void): NightAxis {
  const [at, setAt] = useState<number | null>(null);
  const axis = useRef<HTMLDivElement>(null);
  const columnOf = (event: PointerEvent): number | null => {
    const box = axis.current?.getBoundingClientRect();
    if (!box || !box.width) return null;
    const i = Math.floor(((event.clientX - box.left) / box.width) * count);
    return i >= 0 && i < count ? i : null;
  };
  return {
    axis,
    at: at !== null && at < count ? at : null,
    area: {
      onPointerMove: (event) => {
        if (event.pointerType !== "touch") setAt(columnOf(event));
      },
      // Lifting the finger is a "leave" too; the night it named stays.
      onPointerLeave: (event) => {
        if (event.pointerType !== "touch") setAt(null);
      },
      onPointerUp: (event) => {
        const i = columnOf(event);
        if (i === null || (event.pointerType === "mouse" && event.button !== 0)) return;
        if (event.pointerType === "touch" && at !== i) setAt(i);
        else onOpen(i);
      },
    },
  };
}
