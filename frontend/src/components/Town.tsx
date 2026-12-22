import { useMemo, useState } from "react";
import type { CSSProperties, MouseEvent, ReactNode } from "react";
import { splitHost } from "../lib/ledger";
import { planTown, shortNames, type District, type Storey } from "../lib/town";
import { useWidth } from "../lib/useWidth";

const SKY = 146;
const TALL = 126;

const box = (x: number, y: number, w: number, h: number) => `M${x} ${y}h${w}v${h}h${-w}z`;
const textWidth = (s: string) => [...s].reduce((n, c) => n + (c.charCodeAt(0) > 255 ? 12 : 7), 0);

interface Spot {
  x: number;
  y: number;
  storey: Storey;
}

/**
 * The devices as a town at night: a storey is one device, a district one site or role. A well
 * device has its windows lit, a problem fills the storey with its colour: P0 and P1 the whole of
 * it, P2 half. A device that was not collected is a gap in the tower. More devices make smaller
 * storeys and more towers, never a different picture.
 */
export function Town({
  districts,
  selected,
  shown,
  note,
  onPick,
  pressed,
  onDistrict,
  children,
}: {
  districts: District[];
  selected: string | null;
  /** Devices the list below shows; the others step back. */
  shown?: ReadonlySet<string>;
  /** What the name tag says after the name. */
  note: (s: Storey, district: District) => string;
  onPick: (id: string) => void;
  /** The district the list is filtered by. */
  pressed?: string;
  onDistrict?: (key: string) => void;
  /** Goes to the right end of the ground. */
  children?: ReactNode;
}) {
  const [ref, width] = useWidth();
  const [over, setOver] = useState<string | null>(null);
  const { plan, names } = useMemo(() => {
    const full = districts.map((d) => d.label);
    const tail = districts.map((d) => ` ${d.tail ?? d.storeys.length}`);
    const room = Math.max(0, width - 14);
    const gap = Math.max(12, Math.min(36, width * 0.035));
    const wide = (all: string[]) => all.map((s) => textWidth(s) + 6);
    // With little room the numbers go first, then the start that all names share.
    const forms = [full.map((s, i) => s + tail[i]), full, shortNames(full)];
    const names = forms.find((all) => wide(all).reduce((a, b) => a + b + gap, 0) <= room) ?? forms[2];
    return { plan: planTown(districts.map((d) => d.storeys.length), wide(names), room, TALL), names };
  }, [districts, width]);
  const { storey: h, tower: w } = plan;

  const drawn = useMemo(() => {
    const side = Math.max(1, Math.round(h * 0.15));
    const inner = w - 2 * side;
    const tall = h - Math.max(1, Math.round(h * 0.28));
    const count = Math.max(2, Math.round(inner / (h * 0.68)));
    const between = Math.max(1, h * 0.18);
    const pane = (inner - (count - 1) * between) / count;
    const spots = new Map<string, Spot>();
    const towers = plan.lots.flatMap((lot, d) =>
      lot.towers.map((t) => {
        const paths = new Map<string, string>();
        const add = (key: string, path: string) => paths.set(key, (paths.get(key) ?? "") + path);
        for (let i = 0; i < t.n; i += 1) {
          const s = districts[d].storeys[t.from + i];
          const y = SKY - (i + 1) * h;
          const off = shown && !shown.has(s.id) ? " off" : "";
          const mine = `${districts[d].key} ${s.id}`;
          spots.set(mine, { x: t.x, y, storey: s });
          if (s.state === "dark") {
            add(`gap ${s.s}${off}`, box(t.x + 0.5, y + 0.5, w - 1, h - 1));
            continue;
          }
          add("wall", box(t.x, y - (i === t.n - 1 ? 2 : 0), w, h + (i === t.n - 1 ? 2 : 0)));
          const top = y + Math.round((h - tall) / 2);
          const panes = (from: number, to: number, key: string) => {
            for (let k = from; k < to; k += 1) add(key, box(+(t.x + side + k * (pane + between)).toFixed(2), top, +pane.toFixed(2), tall));
          };
          if (s.state === "calm") {
            const on = s.lit >= 1 ? count : Math.min(count - 1, Math.floor(s.lit * count));
            panes(0, on, `calm${off}`);
            panes(on, count, "unlit");
          } else if (s.state === "unsure") panes(0, count, "unlit");
          else if (s.state === "held") add(`held${off}`, box(t.x + side, top, inner, tall));
          else {
            const whole = s.s !== "P2";
            add(`${s.s}${s.old ? " old" : ""}${off}`, box(t.x + side, top, whole ? inner : +(inner / 2).toFixed(2), tall));
            if (!whole) panes(Math.ceil(count / 2 + 0.25), count, "unlit");
          }
        }
        return { x: t.x, paths: [...paths] };
      }),
    );
    return { towers, spots };
  }, [plan, districts, shown, h, w]);

  const under = (e: MouseEvent<HTMLElement>): string | null => {
    const r = e.currentTarget.getBoundingClientRect();
    const [x, y] = [e.clientX - r.left, e.clientY - r.top];
    const up = Math.floor((SKY - y) / h);
    for (const [d, lot] of plan.lots.entries())
      for (const t of lot.towers) if (x >= t.x && x <= t.x + w && up >= 0 && up < t.n) return `${districts[d].key} ${districts[d].storeys[t.from + up].id}`;
    return null;
  };
  const chosen = districts.flatMap((d) => (selected && d.storeys.some((s) => s.id === selected) ? [`${d.key} ${selected}`] : []));
  const tagged = over ?? chosen[0] ?? null;
  const spot = tagged ? drawn.spots.get(tagged) : undefined;
  const district = tagged ? districts.find((d) => tagged.startsWith(`${d.key} `)) : undefined;

  return (
    <>
      {/* The list under the picture has the same devices, so readers and the Tab key get them once. */}
      <div
        className="yx-sky-field yx-town"
        ref={ref}
        aria-hidden="true"
        data-over={over ? "" : undefined}
        onMouseMove={(e) => setOver(under(e))}
        onMouseLeave={() => setOver(null)}
        onClick={(e) => {
          const hit = under(e);
          if (hit) onPick(drawn.spots.get(hit)!.storey.id);
        }}
      >
        <svg width={width} height={SKY}>
          {width > 0 &&
            drawn.towers.map((t) => (
              <g key={t.x}>
                {t.paths.filter(([k]) => k === "wall" || k === "unlit").map(([k, d]) => (
                  <path key={k} className="yx-storey" data-k={k} d={d} />
                ))}
                {/* One group per tower, so a filter dims the lights without lighting them again. */}
                <g className="yx-lights" style={{ "--x": t.x / width } as CSSProperties}>
                  {t.paths.filter(([k]) => k !== "wall" && k !== "unlit").map(([k, d]) => (
                    <path key={k} className="yx-storey" data-k={k} d={d} />
                  ))}
                </g>
              </g>
            ))}
          {[...new Set([...chosen, ...(over ? [over] : [])])].map((id) => {
            const at = drawn.spots.get(id);
            return at && <rect key={id} className="yx-storey-on" x={at.x - 1} y={at.y - 0.5} width={w + 2} height={h + 1} />;
          })}
        </svg>
        {spot && district && (
          <span className="yx-storey-tag" data-side={spot.x > width * 0.62 ? "left" : "right"} style={{ left: spot.x > width * 0.62 ? spot.x - 8 : spot.x + w + 8, top: spot.y + h / 2 }}>
            <b>{splitHost(spot.storey.host).tail}</b> {note(spot.storey, district)}
          </span>
        )}
        <i className="yx-patrol" />
      </div>
      <div className="yx-ground" role={onDistrict ? "group" : undefined} aria-label={onDistrict ? "按片区筛选" : undefined}>
        {width > 0 &&
          districts.map((d, i) => {
            const lot = plan.lots[i];
            if (!lot.named) return null;
            const text = names[i];
            return onDistrict ? (
              <button key={d.key} type="button" className="yx-block" style={{ left: lot.x }} aria-pressed={pressed === d.key} onClick={() => onDistrict(pressed === d.key ? "" : d.key)}>
                {text}
              </button>
            ) : (
              <span key={d.key} className="yx-block" style={{ left: lot.x }}>
                {text}
              </span>
            );
          })}
        {/* The page says the same again below, so it may give way. */}
        {children && width > 640 && <span className="yx-ground-end">{children}</span>}
      </div>
    </>
  );
}
