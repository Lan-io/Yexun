/**
 * LAN-256: the front of a device as a drawing, laid out from what `buildPanel` found in the interface names. Pure.
 * One face per stack member or chassis, a line per slot, ports two high, fans and power supplies on the right.
 * It is a drawing by name, not a picture of the real front.
 */
import { portKey, type PanelUnit, type Panel, type Part, type Port, type PortGroup } from "./panel.ts";
import type { RiskLine } from "./overview.ts";

export interface FrontUnit {
  key: string;
  label: string;
  rows: PortGroup[][];
  fans: Part[];
  powers: Part[];
}

const frontUnit = (unit: PanelUnit): FrontUnit => ({
  key: unit.key,
  label: unit.label,
  rows: unit.slots.filter((slot) => slot.key !== "management").map((slot) => slot.groups),
  fans: unit.parts.filter((part) => part.kind === "fan"),
  powers: unit.parts.filter((part) => part.kind === "power"),
});

/** Faces to draw; empty when the night has no physical port to place. */
export function frontOf(panel: Panel): FrontUnit[] {
  const units = panel.units.map(frontUnit).filter((unit) => unit.rows.length || unit.fans.length || unit.powers.length);
  return units.some((unit) => unit.rows.length) ? units : [];
}

export interface PlacedPort {
  port: Port;
  x: number;
  y: number;
  w: number;
  h: number;
  /** In the upper row of a pair: its latch looks up. */
  upper: boolean;
}

export interface PlacedPart {
  part: Part;
  /** Middle of a fan, top left corner of a power supply. */
  x: number;
  y: number;
  /** Radius of a fan, width of a power supply. */
  size: number;
}

export interface Face {
  key: string;
  label: string;
  y: number;
  h: number;
  ports: PlacedPort[];
  fans: PlacedPart[];
  powers: PlacedPart[];
  /** Where the bay of fans and power begins; null without one. */
  bay: number | null;
}

export interface Layout {
  x: number;
  y: number;
  w: number;
  h: number;
  /** Height of the lid above the first face. */
  lid: number;
  /** Side of a port with its gap. */
  pitch: number;
  narrow: boolean;
  faces: Face[];
}

export type Point = [x: number, y: number];

const WIDE = 1.35;
const BETWEEN = 0.7;
/** Below this a port is a speck: the plain list of ports says more. */
const SMALLEST = 7;
const FACE_GAP = 5;

const pairs = (group: PortGroup): number => Math.ceil(group.ports.length / 2);
const columns = (row: readonly PortGroup[]): number => row.reduce((sum, group) => sum + pairs(group) * (group.wide ? WIDE : 1) + BETWEEN, -BETWEEN);

interface Room {
  narrow: boolean;
  left: number;
  bay: number;
}

const bandOf = (pitch: number, narrow: boolean): number => pitch * 1.8 + (narrow ? 9 : 14);
const faceHeight = (unit: FrontUnit, pitch: number, { narrow, bay }: Room): number =>
  Math.max(bay ? (narrow ? 34 : 52) : 28, unit.rows.length * bandOf(pitch, narrow) + 7);

/** The bay: fans in one or two lines as large as they fit, power supplies two high at the right edge. */
function placeBay(unit: FrontUnit, from: number, to: number, y: number, h: number, narrow: boolean): Pick<Face, "fans" | "powers"> {
  const size = narrow ? 11 : 15;
  const high = h >= 34 ? 2 : 1;
  const powerColumns = Math.ceil(unit.powers.length / high);
  const right = to - 9 - powerColumns * (size + 4);
  const powers = unit.powers.map((part, i) => {
    const lines = Math.min(high, unit.powers.length - Math.floor(i / high) * high);
    return { part, x: right + 4 + Math.floor(i / high) * (size + 4), y: y + h / 2 - (lines * 15 - 3) / 2 + (i % high) * 15, size };
  });
  const width = right - from - (narrow ? 4 : 10);
  const count = unit.fans.length;
  let best = { lines: 1, r: 0 };
  for (const lines of [1, 2, 3]) {
    const r = Math.min((h / lines) * 0.36, width / Math.ceil(count / lines) / 2 - 2, 17);
    if (r > best.r + 0.5) best = { lines, r };
  }
  const { lines, r } = { lines: best.lines, r: Math.max(best.r, 3) };
  const across = Math.ceil(count / lines);
  const step = Math.min(width / across, r * 2 + 7);
  const fans = unit.fans.map((part, i) => ({
    part,
    x: from + (narrow ? 4 : 10) + (width - step * across) / 2 + (i % across) * step + step / 2,
    y: y + (h / lines) * (Math.floor(i / across) + 0.5),
    size: r,
  }));
  return { fans, powers };
}

/** ``above`` and ``below``: room kept free for the notes. Null when the ports would get too small to read. */
export function layOut(units: readonly FrontUnit[], width: number, height: number, above: number, below: number): Layout | null {
  const narrow = width < 520;
  const w = Math.min(width - (narrow ? 20 : 64), 820);
  const lid = Math.min(narrow ? 26 : 52, height * 0.14);
  const bays = units.map((unit) => unit.fans.length + unit.powers.length > 0);
  const room: Room = { narrow, left: narrow ? 12 : 34, bay: bays.some(Boolean) ? (narrow ? 72 : Math.min(150, w * 0.2)) : 0 };
  const widest = Math.max(...units.flatMap((unit) => unit.rows.map(columns)), 1);
  const free = height - above - below - lid;
  const total = (pitch: number) => units.reduce((sum, unit) => sum + faceHeight(unit, pitch, room) + FACE_GAP, -FACE_GAP);
  let pitch = Math.min(narrow ? (width < 400 ? 13 : 16) : 22, (w - room.left - (room.bay || 14) - 14) / widest);
  while (pitch >= SMALLEST && total(pitch) > free) pitch -= 0.5;
  if (pitch < SMALLEST) return null;

  const h = total(pitch);
  const x = (width - w) / 2;
  const y = above + lid + Math.max(0, (free - h) / 2);
  const port = pitch * 0.8;
  const band = bandOf(pitch, narrow);
  let top = y;
  const faces = units.map((unit, k): Face => {
    const own = faceHeight(unit, pitch, room);
    const spare = Math.max(0, (own - 7 - unit.rows.length * band) / 2);
    const ports = unit.rows.flatMap((row, i) => {
      let left = x + room.left;
      const line = top + 3.5 + i * band + (narrow ? 4 : 7) + spare;
      return row.flatMap((group) => {
        const step = pitch * (group.wide ? WIDE : 1);
        const from = left;
        left += pairs(group) * step + pitch * BETWEEN;
        return group.ports.map((item, n) => ({
          port: item,
          x: from + Math.floor(n / 2) * step,
          y: line + (n % 2) * pitch,
          w: step - pitch * 0.2,
          h: port,
          upper: n % 2 === 0,
        }));
      });
    });
    const bay = bays[k] ? x + w - room.bay : null;
    const face: Face = {
      key: unit.key,
      label: unit.label,
      y: top,
      h: own,
      ports,
      bay,
      ...(bay === null ? { fans: [], powers: [] } : placeBay(unit, bay, x + w, top, own, narrow)),
    };
    top += own + FACE_GAP;
    return face;
  });
  return { x, y, w, h, lid, pitch, narrow, faces };
}

/** The lamp of the first face: for what has no place of its own, as a clock or a failed collection. */
const lampOf = (layout: Layout): Point => [layout.x + (layout.narrow ? 6 : 16), layout.faces[0].y + layout.faces[0].h / 2 - 10];
/** The chip under the lid: processor, memory, heat. */
export const chipOf = (layout: Layout): Point => [layout.x + layout.w / 2, layout.y - layout.lid * 0.72];
export const onChip = (code: string | undefined): boolean => /^(?:cpu|mem|temp)/.test(code ?? "");

/** Where on the drawing a risk sits. ``down``: the note may as well hang below. */
export function placeOf(line: Pick<RiskLine, "row">, layout: Layout): Point {
  const { row } = line;
  const names = new Set((row.ports?.length ? row.ports : row.port ? [row.port] : []).map(portKey));
  if (names.size) {
    const port = layout.faces.flatMap((face) => face.ports).find((item) => names.has(portKey(item.port.name)));
    if (port) return [port.x + port.w / 2, port.y + (port.upper ? 0 : port.h)];
  }
  const kind = row.code === "env_fan_fault" ? "fans" : row.code === "env_power_fault" ? "powers" : null;
  if (kind) {
    const part = layout.faces.flatMap((face) => face[kind]).find((item) => item.part.state === "bad");
    if (part) return kind === "fans" ? [part.x, part.y - part.size] : [part.x + part.size / 2, part.y];
  }
  return onChip(row.code) ? chipOf(layout) : lampOf(layout);
}

export interface Note {
  /** Left edge and width; the note grows away from the device. */
  left: number;
  width: number;
  /** Edge of the note that faces the device. */
  edge: number;
  above: boolean;
  /** The wire, from the place on the device to the note. */
  wire: [Point, Point, Point];
}

/** A note above the device for the first risk, below it for the second. */
export function noteAt([x, y]: Point, above: boolean, layout: Layout, width: number): Note {
  const w = Math.min(layout.narrow ? 230 : 262, width - 24);
  const left = Math.min(width - w - 12, Math.max(12, x - (x > width / 2 ? w * 0.72 : w * 0.28)));
  const edge = above ? layout.y - layout.lid - 14 : layout.y + layout.h + 14;
  const joint = Math.min(left + w - 14, Math.max(left + 14, x));
  return { left, width: w, edge, above, wire: [[x, y], [x, edge + (above ? 8 : -8)], [joint, edge]] };
}
