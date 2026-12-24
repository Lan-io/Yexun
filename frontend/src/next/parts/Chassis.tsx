import { memo, useMemo, useRef, useState, type CSSProperties, type PointerEvent } from "react";
import { isHot, ageText } from "../lib/board";
import { chipOf, fit, frontOf, hotPortsOf, lampOf, markOf, NOTE, noteAt, onChip, placeOf, type Face, type Layout, type PlacedPart, type PlacedPort } from "../lib/chassis";
import { rank, type RiskLine } from "../lib/overview";
import type { Panel } from "../lib/panel";
import { faultPlace } from "../lib/wording";
import { RiskLines } from "./RiskLines";
import { Severity } from "./Severity";
import { useSize } from "./useSize";

const r = (value: number): number => Math.round(value * 10) / 10;

/**
 * The front of a device, drawn from the interface names, fans and power supplies of the night (lib/chassis.ts).
 * Up to two risks are pointed at. ``ghostOf``: only the outline, for a night without data, and the day it is taken from.
 * Too many ports for the room: the same ports as dots, and the two risks as a list. ``bare``: the page lists every risk
 * beside it, so none is written under it
 * and the notes are only a name. ``titled``: its one risk is the title above, so the note only names the part. The line at the foot names the port, fan or power supply pointed at.
 */
export function Chassis({
  name,
  panel,
  lines,
  ghostOf,
  word,
  bare,
  titled,
  active,
  onPick,
}: {
  name: string;
  panel: Panel;
  lines: readonly RiskLine[];
  ghostOf?: string;
  bare?: boolean;
  titled?: boolean;
  word: string;
  /** Key of the risk that is explained elsewhere on the page. */
  active?: string;
  onPick?: (key: string) => void;
}) {
  const box = useRef<HTMLDivElement>(null);
  const [width, height] = useSize(box);
  const [said, setSaid] = useState("");
  const say = (event: PointerEvent) => {
    const next = event.target instanceof Element ? event.target.closest("[data-say]")?.getAttribute("data-say") : null;
    if (next && next !== said) setSaid(next);
  };
  const ghost = ghostOf !== undefined;
  const hotPorts = useMemo(() => hotPortsOf(lines), [lines]);
  const units = useMemo(() => frontOf(panel), [panel]);
  const { layout, pointed, listed } = useMemo(() => {
    const found = fit(units, width, height, lines);
    const { layout: at } = found;
    // A name on the corner of the lid would point at the wrong place.
    const placed = (line: RiskLine) => at !== null && faultPlace(line.row) !== "" && placeOf(line, at).join() !== lampOf(at).join();
    return titled ? { ...found, pointed: found.pointed.filter(placed) } : found;
  }, [units, width, height, lines, titled]);
  const high = bare ? NOTE - 18 : NOTE;
  return (
    <div className="chassis" ref={box} onPointerOver={say} onPointerDown={say} onPointerLeave={(event) => event.pointerType === "mouse" && setSaid("")}>
      {layout && (
        <>
          <Front name={name} titled={titled} layout={layout} panel={panel} lines={lines} pointed={pointed} ghost={ghost} hotPorts={hotPorts} width={width} height={height} />
          {pointed.map((line, i) => {
            const note = noteAt(placeOf(line, layout), i === 0, layout, width, titled ? wideOf(line) : undefined);
            const at: CSSProperties = { left: r(note.left), width: r(note.width), height: high, top: r(note.above ? note.edge - high : note.edge) };
            const inside = (
              <>
                <b>
                  {!titled && rank(line.level) < 4 && <Severity level={line.level} />}
                  <span>{titled ? faultPlace(line.row) : line.text}</span>
                </b>
                {!bare && <span>{ageText(line, word)}</span>}
              </>
            );
            const rest = { className: "chassis-note", "data-hot": isHot(line) || undefined, style: at, title: line.source || undefined };
            return onPick && lines.length > 1 ? (
              <button key={line.key} type="button" {...rest} aria-pressed={line.key === active} onClick={() => onPick(line.key)}>
                {inside}
              </button>
            ) : (
              <div key={line.key} {...rest}>
                {inside}
              </div>
            );
          })}
        </>
      )}
      {width > 0 && height > 0 && !layout && (
        <div className="chassis-small">
          <Small panel={panel} ghost={ghost} hotPorts={hotPorts} />
          {!bare && <RiskLines lines={listed} active={active} onPick={onPick} />}
        </div>
      )}
      {/* Next to a real switch one would count ports by this drawing. */}
      <div className="chassis-foot">
        <p>{said || (ghost ? `外形按 ${ghostOf} 的接口名画，不是实物位置` : "按接口名排列，不是实物位置")}</p>
        {layout && !bare && <RiskLines lines={listed} active={active} onPick={onPick} />}
      </div>
    </div>
  );
}

/** Room for a note that only names the part. */
const wideOf = (line: RiskLine): number => Math.max(56, 24 + [...faultPlace(line.row)].reduce((sum, char) => sum + (char > "\u2e80" ? 13.5 : 8.4), 0));

/** Too many ports for the room: the same ports as plain dots, a line per group. */
function Small({ panel, ghost, hotPorts }: { panel: Panel; ghost: boolean; hotPorts: ReadonlySet<string> }) {
  return (
    <div data-ghost={ghost || undefined}>
      {panel.units.map((unit) => (
        <div key={unit.key}>
          {unit.label && <b>{unit.label}</b>}
          {unit.slots.map((slot) => (
            <div key={slot.key} className="chassis-slot">
              {slot.groups.map((group) => (
                <span key={group.key} role="img" aria-label={`${group.label}，${ghost ? "没有数据" : `Up ${group.ports.filter((port) => port.state === "up").length}/${group.ports.length}`}`}>
                  {group.ports.map((port) => {
                    const { state, fault, hot, title } = markOf(port, hotPorts, ghost);
                    return <i key={port.name} data-port={state} data-fault={fault} data-hot={hot} data-say={title} title={title} />;
                  })}
                </span>
              ))}
            </div>
          ))}
        </div>
      ))}
    </div>
  );
}

const Front = memo(function Front({
  name,
  titled,
  layout,
  panel,
  lines,
  pointed,
  ghost,
  hotPorts,
  width,
  height,
}: {
  name: string;
  titled?: boolean;
  layout: Layout;
  panel: Panel;
  lines: readonly RiskLine[];
  pointed: readonly RiskLine[];
  ghost: boolean;
  hotPorts: ReadonlySet<string>;
  width: number;
  height: number;
}) {
  const { x, y, w, h, lid } = layout;
  const hot = lines.filter(isHot);
  const hotPart = { fan: hot.some(({ row }) => row.code === "env_fan_fault"), power: hot.some(({ row }) => row.code === "env_power_fault") };
  const chip = lines.find((line) => onChip(line.row.code));
  const inset = w * 0.07;
  const total = panel.up + panel.down + panel.off + panel.other;
  const label = ghost ? `${name}，没有数据` : `${name} 的端口、风扇和电源：${total} 口，Up ${panel.up} 口`;
  return (
    <svg className="chassis-front" viewBox={`0 0 ${width} ${height}`} role="img" aria-label={label} data-ghost={ghost || undefined} key={name}>
      <defs>
        <linearGradient id="cs-lid" x1="0" y1="0" x2="0" y2="1">
          <stop stopColor="#474747" />
          <stop offset="1" stopColor="#262626" />
        </linearGradient>
        <linearGradient id="cs-face" x1="0" y1="0" x2="0" y2="1">
          <stop stopColor="#333" />
          <stop offset=".16" stopColor="#242424" />
          <stop offset="1" stopColor="#161616" />
        </linearGradient>
        <linearGradient id="cs-edge">
          <stop stopColor="#fff" stopOpacity=".12" />
          <stop offset=".3" stopColor="#fff" stopOpacity=".75" />
          <stop offset="1" stopColor="#fff" stopOpacity=".12" />
        </linearGradient>
        <linearGradient id="cs-up" x1="0" y1="0" x2="0" y2="1">
          <stop stopColor="#fff" />
          <stop offset="1" stopColor="#bdbdbc" />
        </linearGradient>
        <linearGradient id="cs-mirror" x1="0" y1="0" x2="0" y2="1">
          <stop stopColor="#fff" stopOpacity=".075" />
          <stop offset="1" stopColor="#fff" stopOpacity="0" />
        </linearGradient>
        <radialGradient id="cs-glow">
          <stop stopColor="#ff6a2b" stopOpacity=".75" />
          <stop offset=".45" stopColor="#ff6a2b" stopOpacity=".22" />
          <stop offset="1" stopColor="#ff6a2b" stopOpacity="0" />
        </radialGradient>
        <filter id="cs-soft" x="-20%" y="-200%" width="140%" height="500%">
          <feGaussianBlur stdDeviation="9" />
        </filter>
      </defs>
      <ellipse className="cs-shadow" cx={r(width / 2)} cy={r(y + h + 13)} rx={r(w * 0.53)} ry="17" filter="url(#cs-soft)" />
      <path className="cs-lid" d={`M${r(x + inset)} ${r(y - lid)}H${r(x + w - inset)}L${r(x + w)} ${r(y)}H${r(x)}Z`} />
      {!ghost && (
        <>
          <path className="cs-lid-edge" d={`M${r(x + inset)} ${r(y - lid)}H${r(x + w - inset)}`} />
          <path className="cs-vents" d={vents(layout, width)} />
          {chip && <Chip at={chipOf(layout)} lid={lid} hot={isHot(chip)} />}
        </>
      )}
      {layout.faces.map((face) => (
        <Unit key={face.key} face={face} layout={layout} ghost={ghost} hotPorts={hotPorts} hotPart={hotPart} />
      ))}
      {!ghost && <rect fill="url(#cs-mirror)" x={r(x)} y={r(y + h + 2)} width={r(w)} height={r(Math.max(0, Math.min(40, height - y - h - 2)))} />}
      {pointed.map((line, i) => {
        const { wire } = noteAt(placeOf(line, layout), i === 0, layout, width, titled ? wideOf(line) : undefined);
        return (
          <g key={line.key} className="cs-wire" data-hot={isHot(line) || undefined}>
            <path d={`M${wire.map((point) => point.map(r).join(" ")).join("L")}`} pathLength="1" />
            <circle cx={r(wire[0][0])} cy={r(wire[0][1])} r="2.6" />
          </g>
        );
      })}
    </svg>
  );
});

/** Slots in the lid, narrower towards the back. */
function vents({ y, w, lid }: Layout, width: number): string {
  const middle = width / 2;
  let path = "";
  for (let k = 0; k < 4; k++) {
    const line = y - lid * (0.24 + k * 0.15);
    const scale = 1 - ((y - line) / lid) * 0.14;
    for (const [a, b] of [
      [-0.42, -0.2],
      [0.2, 0.42],
    ]) {
      path += `M${r(middle + w * scale * a)} ${r(line)}H${r(middle + w * scale * b)}`;
    }
  }
  return path;
}

function Chip({ at: [x, top], lid, hot }: { at: [number, number]; lid: number; hot: boolean }) {
  const high = lid * 0.4;
  return (
    <g className="cs-chip" data-hot={hot || undefined}>
      {hot && <ellipse className="cs-glow" cx={r(x)} cy={r(top + high / 2)} rx={r(lid * 1.9)} ry={r(high * 1.5)} />}
      <path d={`M${r(x - lid * 0.42)} ${r(top)}h${r(lid * 0.84)}l${r(lid * 0.1)} ${r(high)}h${r(-lid * 1.04)}z`} />
    </g>
  );
}

function Unit({
  face,
  layout: { x, w, pitch, narrow },
  ghost,
  hotPorts,
  hotPart,
}: {
  face: Face;
  layout: Layout;
  ghost: boolean;
  hotPorts: ReadonlySet<string>;
  hotPart: Record<"fan" | "power", boolean>;
}) {
  const { y, h, bay } = face;
  return (
    <g>
      <rect className="cs-face" x={r(x)} y={r(y)} width={r(w)} height={r(h)} rx="3.5" />
      {!ghost && (
        <>
          <path stroke="url(#cs-edge)" strokeWidth="1.4" d={`M${r(x + 3)} ${r(y + 0.8)}H${r(x + w - 3)}`} />
          <path stroke="#000" d={`M${r(x + 3)} ${r(y + h - 0.6)}H${r(x + w - 3)}`} />
          {bay !== null && (
            <>
              <path stroke="#000" d={`M${r(bay - 2)} ${r(y + 7)}V${r(y + h - 7)}`} />
              <path stroke="#fff" opacity=".09" d={`M${r(bay - 1)} ${r(y + 7)}V${r(y + h - 7)}`} />
            </>
          )}
        </>
      )}
      {face.cards.map((card) => (
        <g key={card.mark}>
          <rect className="cs-card" x={r(x + 3)} y={r(card.y)} width={r((bay ?? x + w) - x - 6)} height={r(card.h)} rx="2" />
          <text className="cs-mark" x={r(x + (narrow ? 15 : 19))} y={r(card.y + card.h / 2 + 4.2)}>
            {card.mark}
          </text>
        </g>
      ))}
      {face.mark && (
        <text className="cs-mark" x={r(x + (narrow ? 8 : 17))} y={r(y + h / 2 + 4.2)}>
          {face.mark}
        </text>
      )}
      {face.ports.map((item) => (
        <Socket key={item.port.name} item={item} pitch={pitch} ghost={ghost} hotPorts={hotPorts} />
      ))}
      {face.fans.map((item) => (
        <Fan key={item.part.key} item={item} ghost={ghost} hot={hotPart.fan && item.part.state === "bad"} />
      ))}
      {face.powers.map((item) => (
        <Power key={item.part.key} item={item} ghost={ghost} hot={hotPart.power && item.part.state === "bad"} />
      ))}
    </g>
  );
}

function Socket({ item: { port, x, y, w, h, upper }, pitch, ghost, hotPorts }: { item: PlacedPort; pitch: number; ghost: boolean; hotPorts: ReadonlySet<string> }) {
  const { state, fault, hot, title } = markOf(port, hotPorts, ghost);
  return (
    <g data-say={title}>
      {title && <title>{title}</title>}
      {hot && <circle className="cs-glow" cx={r(x + w / 2)} cy={r(y + h / 2)} r={r(pitch * 2.3)} />}
      <rect className="cs-port" data-port={state} data-hot={hot} data-fault={fault} x={r(x)} y={r(y)} width={r(w)} height={r(h)} rx="1.8" />
      {state === "up" && !hot && <rect fill="#1a1a1a" opacity=".8" x={r(x + w * 0.24)} y={r(y + h * (upper ? 0.12 : 0.62))} width={r(w * 0.52)} height={r(h * 0.26)} />}
    </g>
  );
}

const TURNS = Array.from({ length: 7 }, (_, k) => (k * 360) / 7);

function Fan({ item: { part, x, y, size }, ghost, hot }: { item: PlacedPart; ghost: boolean; hot: boolean }) {
  const blade = `M0 0C${r(size * 0.2)} ${r(-size * 0.42)} ${r(size * 0.5)} ${r(-size * 0.62)} ${r(size * 0.26)} ${r(-size * 0.86)}C${r(-size * 0.02)} ${r(-size * 0.92)} ${r(-size * 0.12)} ${r(-size * 0.5)} 0 0`;
  return (
    <g className="cs-fan" data-hot={hot || undefined} data-state={ghost ? undefined : part.state} data-say={ghost ? undefined : `${part.name} ${part.text}`} transform={`translate(${r(x)} ${r(y)})`}>
      {!ghost && <title>{`${part.name} ${part.text}`}</title>}
      {hot && <circle className="cs-glow" r={r(size * 2)} />}
      <circle className="cs-ring" r={r(size)} />
      {!ghost && (
        <>
          <g className="cs-blades">
            <circle r={r(size * 0.9)} fill="none" />
            {TURNS.map((turn) => (
              <path key={turn} d={blade} transform={`rotate(${r(turn)})`} />
            ))}
          </g>
          <circle className="cs-hub" r={r(size * 0.2)} />
        </>
      )}
    </g>
  );
}

function Power({ item: { part, x, y, size }, ghost, hot }: { item: PlacedPart; ghost: boolean; hot: boolean }) {
  return (
    <g className="cs-power" data-hot={hot || undefined} data-state={ghost ? undefined : part.state} data-say={ghost ? undefined : `${part.name} ${part.text}`}>
      {!ghost && <title>{`${part.name} ${part.text}`}</title>}
      {hot && <circle className="cs-glow" cx={r(x + size / 2)} cy={r(y + 6)} r="20" />}
      <rect x={r(x)} y={r(y)} width={size} height="12" rx="2" />
      {!ghost && <circle cx={r(x + size - 4)} cy={r(y + 6)} r="1.7" />}
    </g>
  );
}
