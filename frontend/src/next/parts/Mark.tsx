import { useId } from "react";

/**
 * The 夜巡 mark for dark ground below 40px. Shapes and gradients are copied from
 * docs/designs/assets/yexun-mark-small.svg, which stays their only source (tests/nextMark.test.mjs).
 */
export function Mark({ size }: { size: number }) {
  // Two marks with the same gradient id lose their colour when one of them is hidden.
  const id = useId().replace(/[^\w-]/g, "");
  return (
    <svg viewBox="0 0 64 64" width={size} height={size} aria-hidden="true">
      <defs>
        <radialGradient id={`${id}m`} gradientUnits="userSpaceOnUse" cx="52.56" cy="14.66" r="52">
          <stop offset="0.4" stopColor="#FFD3B6" />
          <stop offset="0.62" stopColor="#F8E9DE" />
          <stop offset="0.76" stopColor="#F2F1EC" />
          <stop offset="1" stopColor="#C9CACC" />
        </radialGradient>
        <radialGradient id={`${id}l`}>
          <stop offset="0" stopColor="#FF9460" />
          <stop offset="0.55" stopColor="#FF7238" />
          <stop offset="1" stopColor="#F8621F" />
        </radialGradient>
      </defs>
      <path
        d="M26.12 4.93A27.28 27.28 0 1 0 56.29 42.59A1.12 1.12 0 0 0 54.62 41.23A22.07 22.07 0 0 1 27.08 6.85A1.12 1.12 0 0 0 26.12 4.93Z"
        fill={`url(#${id}m)`}
      />
      <circle cx="52.56" cy="14.66" r="7.44" fill={`url(#${id}l)`} />
    </svg>
  );
}
