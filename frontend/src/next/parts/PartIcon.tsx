import type { Part } from "../lib/panel";

const BLADES = [0, 72, 144, 216, 288];

/** A fan or a power supply. Its colours come from the list it stands in. */
export function PartIcon({ part }: { part: Part }) {
  if (part.kind === "fan") {
    return (
      <svg viewBox="0 0 40 40" aria-hidden="true">
        <circle className="ring" cx="20" cy="20" r="18" />
        {BLADES.map((turn) => (
          <path key={turn} className="blade" transform={`rotate(${turn} 20 20)`} d="M22 18C24 11 29 7 32 10 34 14 30 19 23 21Z" />
        ))}
        <circle className="hub" cx="20" cy="20" r="4" />
      </svg>
    );
  }
  return (
    <svg viewBox="0 0 40 40" aria-hidden="true">
      <rect className="ring" x="3" y="5" width="34" height="30" rx="4" />
      <path className="bars" d="M14 16v8M20 13v11M26 16v8" />
      <circle className="light" cx="31" cy="30" r="2.5" />
    </svg>
  );
}
