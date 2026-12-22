import { useState, type ReactNode } from "react";

/**
 * Long lists start short. Returns how many rows to draw and the button that adds more; ``at`` is
 * the row that must not be cut off, for example the selected one.
 */
export function useMore(total: number, first: number, unit: string, at = -1): [number, ReactNode] {
  const [asked, setAsked] = useState(first);
  // A few more rows are shorter than a button that offers them.
  const n = total <= Math.max(asked, at + 1) + 5 ? total : Math.max(asked, at + 1);
  const rest = total - n;
  const step = Math.max(100, first);
  return [
    n,
    rest > 0 && (
      <button type="button" className="yx-more yx-more-row" onClick={() => setAsked(n + step)}>
        {rest <= step + 5 ? `其余 ${rest} ${unit}` : `再看 ${step} ${unit}，共 ${total} ${unit}`}
      </button>
    ),
  ];
}
