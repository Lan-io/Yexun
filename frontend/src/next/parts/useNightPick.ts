import { useMemo, type PointerEvent } from "react";

/** What pointing at a night does, the same in every chart of the overview. */
export interface NightPick {
  /** The night pointed at; null for the one on screen. */
  at: number | null;
  count: number;
  onPoint: (index: number | null) => void;
  /** Opens the night when there is something to open. */
  onOpen: (index: number) => void;
}

/**
 * The mouse names a night by standing on it and opens it with a click. A finger names it with the first tap,
 * which stays until the next one, and opens it with the second. ``left`` and ``right``: room beside the nights.
 */
export function useNightPick({ at, count, onPoint, onOpen }: NightPick, left = 0, right = 0) {
  return useMemo(() => {
    const index = (event: PointerEvent): number => {
      const box = event.currentTarget.getBoundingClientRect();
      const i = Math.floor(((event.clientX - box.left - left) / (box.width - left - right)) * count);
      return Math.max(0, Math.min(count - 1, i));
    };
    return {
      onPointerMove: (event: PointerEvent) => {
        if (event.pointerType !== "touch") onPoint(index(event));
      },
      onPointerLeave: (event: PointerEvent) => {
        if (event.pointerType !== "touch") onPoint(null);
      },
      onPointerUp: (event: PointerEvent) => {
        if (event.pointerType === "mouse" && event.button !== 0) return;
        const i = index(event);
        if (event.pointerType === "touch" && at !== i) onPoint(i);
        else onOpen(i);
      },
    };
  }, [at, count, onPoint, onOpen, left, right]);
}
