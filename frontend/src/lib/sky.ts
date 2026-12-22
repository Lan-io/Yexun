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
