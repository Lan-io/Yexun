/**
 * LAN-245: the device panel, made from interface names only (docs/cockpit-content.md「设备」). Pure.
 * One set of rules for every model: a block per stack member or chassis, a line per slot, a group per
 * kind of port. Nothing here guesses a board or where a port sits on the front.
 */
import type { DevicePayload, FanItem, PowerItem } from "../../api/types";
import { FAULT_WORDS } from "./overview.ts";
import { words } from "../../lib/words.ts";

/** Same pattern as ``_ETHERNET_PORT_RE`` in src/aion/parsers/_ports.py; a test compares them. */
export const ETHERNET_PORT =
  "(?!veth|virtual|reth|bridge)(?:\\d+|[a-z-]*)(?:ethernet|gige|ge|eth)\\d+(?:[/_:]\\d+)*(?:\\([^()]*\\))?";
const PORT = new RegExp(`^(?:${ETHERNET_PORT})$`, "i");

export type PortState = "up" | "down" | "off" | "other";
export const PORT_TEXT: Record<PortState, string> = { up: "Up", down: "Down", off: "管理关闭", other: "状态未知" };

export interface Port {
  name: string;
  state: PortState;
  /** What is wrong with it according to the report; empty for every other port. */
  fault: string;
}

export interface PortGroup {
  key: string;
  /** 「XGE1/7/0/0 至 47」. */
  label: string;
  /** 40 Gbit/s and faster ports are drawn wider. */
  wide: boolean;
  ports: Port[];
}

export interface Slot {
  key: string;
  /** 「7 槽」; empty when the unit has only one line. */
  label: string;
  groups: PortGroup[];
}

export type PartState = "ok" | "off" | "bad" | "plain";
export interface Part {
  key: string;
  kind: "power" | "fan";
  name: string;
  text: string;
  state: PartState;
  /** Mode, speed and the state as collected. */
  detail: string;
}

export interface PanelUnit {
  key: string;
  /** 「1 号框」, 「0 号机」; empty for a device of one unit. */
  label: string;
  slots: Slot[];
  parts: Part[];
  /** Slots with nothing in them, by name. */
  empty: string[];
}

export interface Panel {
  units: PanelUnit[];
  up: number;
  down: number;
  off: number;
  other: number;
}

interface Named {
  port: Port;
  /** 「XGigabitEthernet」 */
  kind: string;
  numbers: number[];
  /** Separators between the numbers, so a label is spelled as the device spells it. */
  marks: string[];
}

const SHORT = words({
  gigabitethernet: "GE",
  xgigabitethernet: "XGE",
  "ten-gigabitethernet": "XGE",
  "twenty-fivegige": "25GE",
  fortygige: "40GE",
  hundredgige: "100GE",
  "m-gigabitethernet": "M-GE",
});

/** DPtech writes "hundredgige0_0_24" itself; only the long CamelCase names are shortened. */
const shortKind = (kind: string): string => (kind === kind.toLowerCase() ? kind : (SHORT[kind.toLowerCase()] ?? kind));

function split(name: string): { kind: string; numbers: number[]; marks: string[] } | null {
  const bare = name.replace(/\([^()]*\)$/, "");
  if (!PORT.test(name)) return null;
  // "40GE1/6/0/7": the first number belongs to the kind.
  const found = /^(\d*[a-z-]+)(\d+(?:[/_:]\d+)*)$/i.exec(bare);
  if (!found) return null;
  return { kind: found[1], numbers: found[2].split(/[/_:]/).map(Number), marks: found[2].match(/[/_:]/g) ?? [] };
}

/** True for an Ethernet physical port (management port included), matching the backend parser. */
export const isPhysicalPort = (name: string): boolean => split(name.trim()) !== null;

const SAME = words({
  gigabitethernet: "ge",
  xgigabitethernet: "xge",
  "ten-gigabitethernet": "xge",
  "10ge": "xge",
  "twenty-fivegige": "25ge",
  wge: "25ge",
  fortygige: "40ge",
  fge: "40ge",
  hundredgige: "100ge",
  hge: "100ge",
});

/** A log may spell a port out that the interface table abbreviates: both give the same key. */
export function portKey(name: string): string {
  const found = split(name.trim());
  if (!found) return name.trim().toLowerCase();
  const kind = found.kind.toLowerCase();
  return `${SAME[kind] ?? kind} ${found.numbers.join("/")}`;
}

/** Physical ports by number, as on the panel; everything else after them by name. */
export function comparePorts(a: string, b: string): number {
  const [x, y] = [split(a), split(b)];
  if (!x || !y) return Number(!x) - Number(!y) || a.localeCompare(b, "en", { numeric: true });
  for (let i = 0; i < Math.max(x.numbers.length, y.numbers.length); i++) {
    const step = (x.numbers[i] ?? -1) - (y.numbers[i] ?? -1);
    if (step) return step;
  }
  return x.kind.localeCompare(y.kind);
}

const STATES = words<PortState>({ up: "up", down: "down", admin_down: "off" });
export const portState = (state: string | undefined): PortState => STATES[state ?? ""] ?? "other";

const FAST = /^(?:25|40|50|100|200|400)ge|^(?:fge|hge|fortygige|hundredgige|twenty-fivegige)/i;
const isManagement = (port: Named): boolean =>
  /^(?:meth|m-|mge)/i.test(port.kind) || (/^ethernet$/i.test(port.kind) && port.numbers.every((n) => n === 0));

/** How many runs of numbers in a row are still drawn as groups of their own. */
const RUNS = 4;

function groupsOf(ports: Named[]): PortGroup[] {
  const byPrefix = new Map<string, Named[]>();
  for (const port of ports) {
    const key = `${port.kind}|${port.numbers.slice(0, -1).join("/")}|${port.marks.join("")}`;
    byPrefix.set(key, [...(byPrefix.get(key) ?? []), port]);
  }
  const out: PortGroup[] = [];
  for (const [key, all] of byPrefix) {
    const last = (port: Named) => port.numbers[port.numbers.length - 1];
    all.sort((a, b) => last(a) - last(b));
    const runs: Named[][] = [];
    for (const port of all) {
      const run = runs[runs.length - 1];
      if (run && last(port) - last(run[run.length - 1]) <= 1) run.push(port);
      else runs.push([port]);
    }
    const drawn = runs.length <= RUNS ? runs : [all];
    for (const run of drawn) {
      const { kind, numbers, marks } = run[0];
      const prefix = shortKind(kind) + numbers.map((n, i) => (i ? marks[i - 1] : "") + n).join("");
      const end = last(run[run.length - 1]);
      const tail = run.length === 1 ? "" : run.length === 2 ? `、${end}` : ` 至 ${end}`;
      out.push({
        key: `${key}|${last(run[0])}`,
        label: `${prefix}${tail}${drawn === runs ? "" : `，共 ${run.length} 个`}`,
        wide: FAST.test(kind),
        ports: run.map((port) => port.port),
      });
    }
  }
  return out;
}

/** Stack members or chassis by number; empty when the night does not say. */
export function memberIds(stack: DevicePayload["stack"]): number[] {
  const ids = (stack?.members ?? []).map((row) => row.chassis_id).filter((id): id is number => typeof id === "number");
  return [...new Set(ids)].sort((a, b) => a - b);
}

const PART_TEXT = words({
  normal: "正常",
  ok: "正常",
  good: "正常",
  supply: "供电",
  notsupply: "未供电",
  "not supply": "未供电",
});

const isAbsent = (item: PowerItem | FanItem): boolean =>
  `${item.state ?? ""}`.toLowerCase().includes("absent") || /^(?:absent|no)$/i.test(`${item.online ?? ""}`.trim());

export function partState(item: PowerItem | FanItem): { text: string; state: PartState } {
  const state = `${item.state ?? ""}`.trim();
  const lower = state.toLowerCase();
  if (FAULT_WORDS.some((word) => lower.includes(word))) return { text: "故障", state: "bad" };
  // Some models only list the part and give no state of it.
  if (!state || state === "-") return { text: "在位", state: "plain" };
  const text = PART_TEXT[lower] ?? state;
  return { text, state: text === "未供电" ? "off" : PART_TEXT[lower] ? "ok" : "plain" };
}

function partOf(item: PowerItem | FanItem, kind: Part["kind"], own: boolean, i: number): Part {
  const id = `${item.id ?? ""}`.trim() || "?";
  const place = own || item.chassis === null || item.chassis === undefined ? id : `${item.chassis}/${id}`;
  const speed = "speed" in item && item.speed ? `转速 ${item.speed}` : "";
  const role = "role" in item && item.role ? `角色 ${item.role}` : "";
  return {
    key: `${kind}${item.chassis ?? ""}/${id}/${i}`,
    kind,
    name: /^[\d/]+$/.test(place) ? `${kind === "power" ? "电源" : "风扇"} ${place}` : place,
    ...partState(item),
    detail: [item.state, item.mode && item.mode !== "-" ? `模式 ${item.mode}` : "", speed, role].filter(Boolean).join("，"),
  };
}

/** ``faults``: port name → what the report says about it. */
export function buildPanel(device: Pick<DevicePayload, "interfaces" | "environment" | "stack">, faults: ReadonlyMap<string, string>): Panel {
  const bad = new Map([...faults].map(([name, text]) => [portKey(name), text]));
  const ports: Named[] = [];
  for (const row of device.interfaces?.sample ?? []) {
    const found = split(row.name ?? "");
    if (!found) continue;
    ports.push({ ...found, port: { name: row.name ?? "", state: portState(row.state), fault: bad.get(portKey(row.name ?? "")) ?? "" } });
  }
  const members = memberIds(device.stack);
  // Four numbers are chassis/slot/card/port. With three, the first is a member of a stack that has
  // more than one, and otherwise the slot.
  const deep = ports.some((port) => port.numbers.length === 4 && !isManagement(port) && !port.marks.includes(":"));
  const stacked = !deep && members.length > 1;
  const levels = (port: Named): { unit: number | null; slot: number | null } => {
    const numbers = port.marks.includes(":") ? port.numbers.slice(0, -1) : port.numbers;
    if (isManagement(port)) return { unit: stacked && members.includes(numbers[0]) && numbers.length > 2 ? numbers[0] : null, slot: null };
    if (deep) return numbers.length >= 4 ? { unit: numbers[0], slot: numbers[1] } : { unit: null, slot: numbers[0] };
    if (stacked && members.includes(numbers[0])) return { unit: numbers[0], slot: null };
    return { unit: null, slot: numbers.length > 1 ? numbers[0] : null };
  };

  const placed = ports.map((port) => ({ port, ...levels(port), management: isManagement(port) }));
  const ids = [...new Set(placed.map((row) => row.unit).filter((id): id is number => id !== null))];
  const parts = [
    ...(device.environment?.power?.items ?? []).map((item, i) => ({ item, kind: "power" as const, i })),
    ...(device.environment?.fans?.items ?? []).map((item, i) => ({ item, kind: "fan" as const, i })),
  ];
  // A member whose ports are missing still has its power and fans.
  if (deep || stacked) for (const id of members) if (!ids.includes(id)) ids.push(id);
  ids.sort((a, b) => a - b);
  const several = ids.length > 1;
  const chassis = new Set(parts.map((part) => part.item.chassis).filter((id) => typeof id === "number"));

  const unit = (id: number | null, label: string): PanelUnit => {
    const mine = placed.filter((row) => (several ? row.unit === id : true));
    const lines = [...new Set(mine.filter((row) => !row.management).map((row) => row.slot))].sort((a, b) => (a ?? -1) - (b ?? -1));
    const slots: Slot[] = lines.map((slot) => ({
      key: `s${slot}`,
      label: lines.length > 1 && slot !== null ? `${slot} 槽` : "",
      groups: groupsOf(mine.filter((row) => !row.management && row.slot === slot).map((row) => row.port)),
    }));
    const management = mine.filter((row) => row.management).map((row) => row.port);
    if (management.length) slots.push({ key: "management", label: "管理口", groups: groupsOf(management) });
    // One unit takes every part; its name keeps the number only where that tells parts apart.
    const own = parts.filter(({ item }) => {
      if (!several) return true;
      return id === null ? !ids.includes(item.chassis ?? -1) : item.chassis === id;
    });
    const plain = several ? id !== null : chassis.size <= 1;
    return {
      key: `u${id}`,
      label,
      slots,
      parts: own.filter(({ item }) => !isAbsent(item)).map(({ item, kind, i }) => partOf(item, kind, plain, i)),
      empty: own.filter(({ item }) => isAbsent(item)).map(({ item, kind, i }) => partOf(item, kind, plain, i).name),
    };
  };

  const units = several ? ids.map((id) => unit(id, `${id} 号${deep || (!ports.length && device.stack?.stack_type === "css") ? "框" : "机"}`)) : [unit(null, "")];
  if (several) {
    const rest = unit(null, "");
    const loose = rest.parts.length > 0 || rest.empty.length > 0 || rest.slots.some((slot) => slot.key !== "management");
    if (rest.slots.length || loose) units.push({ ...rest, label: loose ? "未标明成员" : "" });
  }
  const count = (state: PortState) => ports.filter((row) => row.port.state === state).length;
  return { units, up: count("up"), down: count("down"), off: count("off"), other: count("other") };
}
