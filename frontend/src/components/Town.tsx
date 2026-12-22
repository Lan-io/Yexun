import { useId, useMemo, useState } from "react";
import type { CSSProperties, MouseEvent, ReactNode } from "react";
import { splitHost } from "../lib/ledger";
import { planTown, shortNames, type District, type Storey } from "../lib/town";
import { useWidth } from "../lib/useWidth";

/** Room over the tallest tower. */
const AIR = 20;

const box = (x: number, y: number, w: number, h: number) => `M${x} ${y}h${w}v${h}h${-w}z`;
/** Same text, same number: what varies from house to house stays the same every night. */
const pick = (s: string, n: number) => {
  let h = 2166136261;
  for (let i = 0; i < s.length; i += 1) h = Math.imul(h ^ s.charCodeAt(i), 16777619);
  return ((h ^ (h >>> 15)) >>> 0) % n;
};
const textWidth = (s: string) => [...s].reduce((n, c) => n + (c.charCodeAt(0) > 255 ? 12 : 7), 0);

interface Spot {
  x: number;
  y: number;
  storey: Storey;
}

/** Height of the light on the street. */
const MIRROR = 16;

function Lights({ x, paths }: { x: number; paths: [string, string][] }) {
  return (
    <g className="yx-lights" style={{ "--x": x } as CSSProperties}>
      {paths.map(([k, d]) => (
        <path key={k} className="yx-storey" data-k={k} d={d} />
      ))}
    </g>
  );
}

/** What stands on a roof, ``x`` from its left end: nothing, a stairhead, a tank or a mast. */
function onRoof(kind: number, x: number, y: number, w: number, h: number): string {
  if (h < 8 || w < 30) return "";
  const s = Math.round(h * 0.42);
  if (kind === 1) return box(x + Math.round(w * 0.62), y - s, Math.round(w * 0.22), s);
  if (kind === 2) return box(x + Math.round(w * 0.2), y - s, Math.round(h * 0.7), s - 2) + box(x + Math.round(w * 0.2) + 2, y - 2, 1, 2) + box(x + Math.round(w * 0.2) + Math.round(h * 0.7) - 3, y - 2, 1, 2);
  if (kind === 3) {
    const [at, up] = [x + Math.round(w * 0.78), Math.round(h * 0.7)];
    return box(at, y - up, 1, up) + box(at - 5, y - up + 2, 5, 1) + box(at - 3, y - up + 5, 3, 1);
  }
  return "";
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
  const [ref, width, sky] = useWidth();
  const id = useId().replace(/:/g, "");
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
    return { plan: planTown(districts.map((d) => d.storeys.length), wide(names), room, Math.max(60, sky - AIR)), names };
  }, [districts, width, sky]);
  const { storey: h, tower: w } = plan;

  const drawn = useMemo(() => {
    const side = Math.max(1, Math.round(h * 0.15));
    const inner = w - 2 * side;
    const tall = h - Math.max(1, Math.round(h * 0.28));
    const count = Math.max(2, Math.round(inner / (h * 0.68)));
    const between = Math.max(1, h * 0.18);
    const pane = (inner - (count - 1) * between) / count;
    // From far away only the state is left; from close by a house has floors, blinds and a roof.
    const near = h >= 9;
    const spots = new Map<string, Spot>();
    const towers = plan.lots.flatMap((lot, d) =>
      lot.towers.map((t, nth) => {
        const house = new Map<string, string>();
        const lights = new Map<string, string>();
        const add = (to: Map<string, string>, key: string, path: string) => to.set(key, (to.get(key) ?? "") + path);
        for (let i = 0; i < t.n; i += 1) {
          const s = districts[d].storeys[t.from + i];
          const y = sky - (i + 1) * h;
          const off = shown && !shown.has(s.id) ? " off" : "";
          const mine = `${districts[d].key} ${s.id}`;
          const top = y + Math.round((h - tall) / 2);
          const left = (k: number) => t.x + side + k * (pane + between);
          const panes = (to: Map<string, string>, from: number, end: number, key: string | ((k: number) => string)) => {
            for (let k = from; k < end; k += 1) add(to, typeof key === "string" ? key : key(k), box(+left(k).toFixed(2), top, +pane.toFixed(2), tall));
          };
          spots.set(mine, { x: t.x, y, storey: s });
          if (s.state === "dark") {
            add(lights, `gap ${s.s}${off}`, box(t.x + 0.5, y + 0.5, w - 1, h - 1));
            continue;
          }
          const roof = i === t.n - 1 ? 2 : 0;
          add(house, "wall", box(t.x, y - roof, w, h + roof));
          if (roof) {
            const over = near ? onRoof(pick(`${districts[d].key} ${nth}`, 5), t.x, y - roof, w, h) : "";
            if (over) add(house, "over", over);
            add(house, "rim", box(t.x, y - roof, w, 1));
          }
          add(house, "rim", box(t.x, y - roof, 1, h + roof));
          if (near && !roof) add(house, "slab", box(t.x + 1, y, w - 1, 1));
          if (s.state === "calm") {
            const on = s.lit >= 1 ? count : Math.min(count - 1, Math.floor(s.lit * count));
            panes(lights, 0, on, near ? (k) => `calm ${pick(`${s.id} ${k}`, 7)}${off}` : `calm${off}`);
            if (near)
              for (let k = 0; k < on; k += 1)
                if (pick(`${k} ${s.id}`, 6) === 0) add(lights, "blind", box(+left(k).toFixed(2), top, +pane.toFixed(2), Math.round(tall * 0.45)));
            panes(house, on, count, "unlit");
          } else if (s.state === "unsure") panes(house, 0, count, "unlit");
          else if (s.state === "held") add(lights, `held${off}`, box(t.x + side, top, inner, tall));
          else {
            const whole = s.s !== "P2";
            add(lights, `${s.s}${s.old ? " old" : ""}${off}`, box(t.x + side, top, whole ? inner : +(inner / 2).toFixed(2), tall));
            if (near) for (let k = 1; k < count; k += 1) if (whole || left(k) < t.x + side + inner / 2 - 2) add(lights, "bar", box(+(left(k) - between).toFixed(2), top, Math.max(1, Math.round(between / 2)), tall));
            if (!whole) panes(house, Math.ceil(count / 2 + 0.25), count, "unlit");
          }
        }
        const last = (k: string) => Number(k === "bar" || k === "blind");
        return { x: t.x, house: [...house], lights: [...lights].sort((a, b) => last(a[0]) - last(b[0])) };
      }),
    );
    return { towers, spots };
  }, [plan, districts, shown, h, w, sky]);

  const under = (e: MouseEvent<HTMLElement>): string | null => {
    const r = e.currentTarget.getBoundingClientRect();
    const [x, y] = [e.clientX - r.left, e.clientY - r.top];
    const up = Math.floor((sky - y) / h);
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
        <svg width={width} height={sky}>
          <defs>
            <linearGradient id={`${id}w`} x1="0" y1="0" x2="0" y2="1">
              <stop offset="0" stopColor="#172135" />
              <stop offset="1" stopColor="#0c121d" />
            </linearGradient>
          </defs>
          {width > 0 &&
            drawn.towers.map((t) => (
              <g key={t.x}>
                {t.house.map(([k, d]) => (
                  <path key={k} className="yx-storey" data-k={k} d={d} fill={k === "wall" ? `url(#${id}w)` : undefined} />
                ))}
                {/* One group per tower, so a filter dims the lights without lighting them again. */}
                <Lights x={t.x / width} paths={t.lights} />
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
        {/* The street gives a little of the light back. */}
        <svg className="yx-mirror" width={width} height={MIRROR}>
          {width > 0 && (
            <g transform={`translate(0 ${MIRROR}) scale(1 ${-MIRROR / sky})`}>
              {drawn.towers.map((t) => (
                <Lights key={t.x} x={t.x / width} paths={t.lights} />
              ))}
            </g>
          )}
        </svg>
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
