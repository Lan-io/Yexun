import { useState } from "react";
import { countsOf } from "../../lib/board";
import { groupName, type Group, type Overview } from "../../lib/overview";
import { Roll } from "../../parts/Roll";

const OUTER = 146;
const INNER = 98;
const GAP = 0.018;
const point = (turn: number, radius: number): string => `${(150 + Math.cos(turn) * radius).toFixed(2)} ${(150 - Math.sin(turn) * radius).toFixed(2)}`;

/** Every device by its state as a half ring, a dot for each one inside. The legend filters the 30 nights. */
export function State({ view, group, onGroup }: { view: Overview; group: Group | ""; onGroup: (group: Group | "") => void }) {
  const [over, setOver] = useState<Group | null>(null);
  const counts = countsOf(view.rows);
  const total = view.rows.length;
  const shown = over ?? (group || null);
  const all = counts.filter(([, count]) => count > 0);
  let from = 0;
  const arcs = all.map(([key, count]) => {
    const a = Math.PI * (1 - from / total);
    from += count;
    const b = Math.PI * (1 - from / total);
    const [start, end] = [a - GAP, b + GAP];
    return { key, d: `M${point(start, OUTER)}A${OUTER} ${OUTER} 0 0 1 ${point(end, OUTER)}L${point(end, INNER)}A${INNER} ${INNER} 0 0 0 ${point(start, INNER)}Z` };
  });
  const name = (key: Group) => groupName(key, view.hasReport);
  return (
    <section className="pane state" aria-label="设备状态">
      <header>
        <p>设备状态</p>
        <strong className="num">
          <Roll value={shown ? (counts.find(([key]) => key === shown)?.[1] ?? 0) : total} quick={shown !== null} />
          <small>台{shown ? name(shown) : ""}</small>
        </strong>
      </header>
      <svg viewBox="0 0 300 158" aria-hidden="true" onPointerLeave={() => setOver(null)}>
        <defs>
          <pattern id="state-held" width="5" height="5" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
            <rect className="stripe-ground" width="5" height="5" />
            <rect className="stripe-line" width="2.2" height="5" />
          </pattern>
          <linearGradient id="state-light" x1="0" y1="0" x2="0" y2="1">
            <stop stopColor="#fff" stopOpacity=".22" />
            <stop offset=".6" stopColor="#fff" stopOpacity="0" />
          </linearGradient>
        </defs>
        {arcs.map(({ key, d }) => (
          <g key={key} className="arc" data-group={key} data-dim={(shown !== null && shown !== key) || undefined} onPointerEnter={() => setOver(key)}>
            <path d={d} />
            {key === "ok" && <path d={d} fill="url(#state-light)" />}
          </g>
        ))}
        {view.rows.map((row, i) => {
          const turn = Math.PI * (1 - (i + 0.5) / total);
          return <circle key={row.id} className="state-dot" data-hot={row.group === "hot" || undefined} cx={150 + Math.cos(turn) * 84} cy={150 - Math.sin(turn) * 84} r="2.2" />;
        })}
      </svg>
      <ul>
        {all.map(([key, count]) => (
          <li key={key}>
            <button type="button" aria-pressed={group === key} onClick={() => onGroup(group === key ? "" : key)} onPointerEnter={() => setOver(key)} onPointerLeave={() => setOver(null)}>
              <i data-group={key} />
              {name(key)} {count}
            </button>
          </li>
        ))}
      </ul>
    </section>
  );
}
