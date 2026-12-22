import { useId } from "react";
import { SEAS, moonPath } from "../lib/sky";

/** A moon whose lit area is ``share`` of the disc; ``null`` = not known, only an outline. */
export function Moon({ share, size, className = "" }: { share: number | null; size: number; className?: string }) {
  const id = useId().replace(/:/g, "");
  const r = 50;
  const lit = share === null ? "" : moonPath(share, r);
  return (
    <svg className={`yx-moon ${className}`} width={size} height={size} viewBox="-52 -52 104 104" aria-hidden="true">
      {share === null ? (
        <circle r={r - 1} className="yx-moon-none" />
      ) : (
        <>
          <defs>
            <radialGradient id={`${id}f`} cx="0.36" cy="0.4" r="0.72">
              <stop offset="0" stopColor="#fffdf4" />
              <stop offset="0.55" stopColor="#f0eee4" />
              <stop offset="1" stopColor="#c9ccd0" />
            </radialGradient>
            <radialGradient id={`${id}s`}>
              <stop offset="0.35" stopColor="#8b909c" stopOpacity="0.34" />
              <stop offset="1" stopColor="#8b909c" stopOpacity="0" />
            </radialGradient>
            <clipPath id={`${id}c`}>
              <path d={lit} />
            </clipPath>
          </defs>
          <g transform="rotate(-32)">
            <circle r={r} className="yx-moon-dark" />
            {lit && (
              <g clipPath={`url(#${id}c)`}>
                <circle r={r} className="yx-moon-lit" fill={`url(#${id}f)`} />
                {SEAS.map(([x, y, rx, ry]) => (
                  <ellipse key={x} className="yx-moon-sea" fill={`url(#${id}s)`} cx={x} cy={y} rx={rx * 1.35} ry={ry * 1.35} transform={`rotate(${x} ${x} ${y})`} />
                ))}
              </g>
            )}
          </g>
        </>
      )}
    </svg>
  );
}
