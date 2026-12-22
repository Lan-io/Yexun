/**
 * Outline of the lit part of a moon of radius ``r`` around 0,0. The lit area is exactly the
 * share ``k`` of the disc, so 9 of 22 healthy devices light 9/22 of it. Lit from the left,
 * like the moon in the logo.
 */
export function moonPath(k: number, r: number): string {
  const share = Math.max(0, Math.min(1, k));
  if (share === 0) return "";
  if (share === 1) return `M0 ${-r}A${r} ${r} 0 1 0 0 ${r}A${r} ${r} 0 1 0 0 ${-r}Z`;
  const rx = Math.abs(1 - 2 * share) * r;
  // The edge of the shadow bulges into the dark side past half, into the lit side before it.
  return `M0 ${-r}A${r} ${r} 0 0 0 0 ${r}A${+rx.toFixed(3)} ${r} 0 0 ${share > 0.5 ? 0 : 1} 0 ${-r}Z`;
}

/** Seas of the moon as [x, y, rx, ry] on a disc of radius 50: enough to read as a moon, not a plate. */
export const SEAS = [
  [-19, -17, 13, 10],
  [-3, -23, 10, 7],
  [13, -12, 9, 8],
  [-27, 3, 9, 13],
  [-9, 9, 8, 5],
  [22, 5, 7, 9],
  [-14, 27, 9, 6],
] as const;

/** Outline of a line of hills, 1200 wide with the ground at 0. It never changes, so it says nothing. */
export function ridge(height: number, seed: number): string {
  const waves = [
    [0.5, 1.6],
    [0.28, 3.7],
    [0.15, 8.3],
    [0.07, 19.1],
  ];
  const points = Array.from({ length: 121 }, (_, i) => {
    const t = i / 120;
    const up = waves.reduce((sum, [a, f], k) => sum + a * (0.5 + 0.5 * Math.sin(Math.PI * f * t + seed * (k + 1.3))), 0);
    return `${i * 10} ${(-height * (0.25 + 0.75 * up)).toFixed(1)}`;
  });
  return `M0 0L${points.join("L")}L1200 0Z`;
}
