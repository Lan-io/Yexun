import { moonPath } from "../lib/sky";

/** A moon whose lit area is ``share`` of the disc; ``null`` = not known, only an outline. */
export function Moon({ share, size, className = "" }: { share: number | null; size: number; className?: string }) {
  const r = 50;
  return (
    <svg className={`yx-moon ${className}`} width={size} height={size} viewBox="-52 -52 104 104" aria-hidden="true">
      {share === null ? (
        <circle r={r - 1} className="yx-moon-none" />
      ) : (
        <g transform="rotate(-32)">
          <circle r={r} className="yx-moon-dark" />
          <path d={moonPath(share, r)} className="yx-moon-lit" />
        </g>
      )}
    </svg>
  );
}
