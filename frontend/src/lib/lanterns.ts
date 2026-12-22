import type { HoldRow } from "./holds.ts";

const DAY = 86_400_000;
const at = (day: string) => Date.parse(`${day}T00:00:00Z`);

/** Whole days from ``from`` to ``to``; negative when it has passed. */
export function daysBetween(from: string, to: string): number {
  return Math.round((at(to) - at(from)) / DAY);
}

export interface Lantern {
  /** More than one when the holds of these days leave no room for a lantern each. */
  rows: HoldRow[];
  x: number;
  /** 0 hangs highest; a neighbour that would touch hangs one step lower. */
  level: number;
}

/** Every hold hangs at its review date, from today to the last one (at least a month ahead). */
export function lanterns(rows: HoldRow[], today: string, width: number, gap = 28, levels = 4): { list: Lantern[]; months: { x: number; month: number }[] } {
  const hung = rows.filter((r) => r.state !== "ended").sort((a, b) => a.until.localeCompare(b.until) || a.device_id.localeCompare(b.device_id));
  const span = Math.max(30, ...hung.map((r) => daysBetween(today, r.until))) * 1.06;
  const pad = gap / 2 + 4;
  const place = (days: number) => pad + (Math.max(0, days) / span) * (width - 2 * pad);
  const free: number[] = Array(levels).fill(-Infinity);
  const list: Lantern[] = [];
  for (const row of hung) {
    const x = place(daysBetween(today, row.until));
    const level = free.findIndex((end) => x - end >= gap);
    if (level < 0) list[list.length - 1].rows.push(row);
    else {
      free[level] = x;
      list.push({ rows: [row], x, level });
    }
  }
  const months: { x: number; month: number }[] = [];
  const [y, m] = today.split("-").map(Number);
  for (let i = 1; i <= 13; i++) {
    const first = `${y + Math.floor((m - 1 + i) / 12)}-${String(((m - 1 + i) % 12) + 1).padStart(2, "0")}-01`;
    const days = daysBetween(today, first);
    if (days > span) break;
    months.push({ x: place(days), month: ((m - 1 + i) % 12) + 1 });
  }
  return { list, months };
}
