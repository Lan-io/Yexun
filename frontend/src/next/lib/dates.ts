/** LAN-243: how the new cockpit names nights. Pure; every date is a plain YYYY-MM-DD in Taipei time. */
import { formatYmd, parseYmd, weekdayShortZh } from "../../lib/calendar.ts";

const TAIPEI = new Intl.DateTimeFormat("en-US", {
  timeZone: "Asia/Taipei",
  year: "numeric",
  month: "numeric",
  day: "numeric",
});

/** Today in Taipei, whatever time zone the viewing computer is set to. */
export function taipeiToday(now: Date = new Date()): string {
  const part = Object.fromEntries(TAIPEI.formatToParts(now).map((p) => [p.type, Number(p.value)]));
  return formatYmd(part.year, part.month, part.day);
}

/** Minutes since midnight in Taipei. */
export function taipeiMinutes(now: Date = new Date()): number {
  const taipei = new Date(now.getTime() + 8 * 3600_000);
  return taipei.getUTCHours() * 60 + taipei.getUTCMinutes();
}

/** 「14:05」 in Taipei, with the date when it is not today. */
export function clockText(at: number, now: Date = new Date()): string {
  const minutes = taipeiMinutes(new Date(at));
  const clock = [Math.floor(minutes / 60), minutes % 60].map((part) => String(part).padStart(2, "0")).join(":");
  const day = taipeiToday(new Date(at));
  return day === taipeiToday(now) ? clock : `${monthDay(day)} ${clock}`;
}

export function addDays(ymd: string, count: number): string {
  return new Date(Date.parse(`${ymd}T00:00:00Z`) + count * 86_400_000).toISOString().slice(0, 10);
}

export function monthDay(ymd: string | null | undefined): string {
  if (typeof ymd !== "string" || !ymd) return "";
  const p = parseYmd(ymd);
  return p ? `${p.month}月${p.day}日` : ymd;
}

export function dayTitle(ymd: string): string {
  return `${monthDay(ymd)} ${weekdayShortZh(ymd)}`.trim();
}

/**
 * The night run is dated by the morning it runs in, so only today's date is 「昨夜」. Any other date is
 * 「当夜」 with its date written out: an older one, and yesterday's while tonight's run is not done yet.
 * ``newest`` is today, or the last day of a demo dataset, which stands still.
 */
export function isLastNight(ymd: string, newest: string): boolean {
  return ymd === newest;
}

export function nightWord(ymd: string, newest: string): "昨夜" | "当夜" {
  return isLastNight(ymd, newest) ? "昨夜" : "当夜";
}

/** Right end of a 30-night band: 「昨夜」, or the date of that night. */
export function nightEnd(ymd: string, newest: string): string {
  return isLastNight(ymd, newest) ? "昨夜" : monthDay(ymd);
}

interface DayWithData {
  date: string;
  data_present?: boolean;
  has_analysis?: boolean;
}

/** The nearest days with data before and after ``ymd``, which itself may have none (an old link). */
export function neighbours(days: readonly DayWithData[], ymd: string): { older: string | null; newer: string | null } {
  let older: string | null = null;
  let newer: string | null = null;
  for (const day of days) {
    if (!day.data_present && !day.has_analysis) continue;
    if (day.date < ymd && (older === null || day.date > older)) older = day.date;
    if (day.date > ymd && (newer === null || day.date < newer)) newer = day.date;
  }
  return { older, newer };
}

/** Whole days from one date to a later one; negative when it is past. */
export const daysBetween = (from: string, to: string): number => Math.round((Date.parse(`${to}T00:00:00Z`) - Date.parse(`${from}T00:00:00Z`)) / 86_400_000);

/** Another night on the same page, ``null`` for the newest: the span and the device id stay, what belongs to one night goes. */
export function otherNight(search: string, day: string | null): string {
  const prev = new URLSearchParams(search);
  const next = new URLSearchParams();
  if (day) next.set("date", day);
  const span = prev.get("days");
  if (span) next.set("days", span);
  const device = prev.get("device");
  if (device) next.set("device", device);
  const text = next.toString();
  return text && `?${text}`;
}

/**
 * Address inside the cockpit keeping the selected night, plus 90-night span only for the history page.
 * A query or hash already on ``path`` (a device id, a backup diff, the hardware section) stays.
 */
export function cockpitLink(path: string, asked: string | null, latest: string | null, historyDays: 30 | 90): string {
  const hashAt = path.indexOf("#");
  const hash = hashAt < 0 ? "" : path.slice(hashAt);
  const before = hashAt < 0 ? path : path.slice(0, hashAt);
  const cut = before.indexOf("?");
  const base = cut < 0 ? before : before.slice(0, cut);
  const next = new URLSearchParams(cut < 0 ? "" : before.slice(cut + 1));
  if (asked && asked !== latest) next.set("date", asked);
  else next.delete("date");
  if (historyDays === 90 && /\/history$/.test(base)) next.set("days", "90");
  const text = next.toString();
  return (text ? `${base}?${text}` : base) + hash;
}
