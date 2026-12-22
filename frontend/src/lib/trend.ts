export interface Curve {
  path: string;
  /** Position 0–100 of each value from the top, null where the night has none. */
  y: (number | null)[];
  low: number | null;
  high: number | null;
}

/**
 * A line in a 100 × 100 box. A missing night breaks the line, it is never bridged. ``floor`` and
 * ``ceil`` fix the scale; without them the line uses the values' own range with some air.
 */
export function curve(values: (number | null | undefined)[], floor?: number, ceil?: number): Curve {
  const known = values.filter((v): v is number => typeof v === "number" && Number.isFinite(v));
  if (!known.length) return { path: "", y: values.map(() => null), low: null, high: null };
  const [low, high] = [Math.min(...known), Math.max(...known)];
  const air = high === low ? Math.max(1, Math.abs(high) * 0.1) : (high - low) * 0.12;
  const [a, b] = [floor ?? low - air, ceil ?? high + air];
  const step = values.length > 1 ? 100 / values.length : 100;
  const y = values.map((v) => (typeof v === "number" && Number.isFinite(v) ? +(100 - ((v - a) / (b - a || 1)) * 100).toFixed(2) : null));
  let path = "";
  y.forEach((v, i) => {
    if (v === null) return;
    const x = +((i + 0.5) * step).toFixed(2);
    // A lone night between two gaps would be an invisible move; give it a short dash.
    const alone = (y[i - 1] ?? null) === null && (y[i + 1] ?? null) === null;
    path += (y[i - 1] ?? null) === null ? (alone ? `M${+(x - step * 0.3).toFixed(2)} ${v}h${+(step * 0.6).toFixed(2)}` : `M${x} ${v}`) : `L${x} ${v}`;
  });
  return { path, y, low, high };
}
