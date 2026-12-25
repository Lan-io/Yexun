/** LAN-247: times, durations and sizes the way the new cockpit writes them. Pure. */

/** 「02:30:04」 of a stamp written by the collector, which runs on Taipei time. */
export const clock = (stamp: string | null | undefined): string => /[T ](\d{2}:\d{2}:\d{2})/.exec(stamp ?? "")?.[1] ?? "";

/** Seconds on one scale for two stamps of the same night, also across midnight. */
export function stampSeconds(stamp: string | null | undefined): number | null {
  const found = /^(\d{4})-(\d{2})-(\d{2})[T ](\d{2}):(\d{2}):(\d{2})/.exec(stamp ?? "");
  if (!found) return null;
  const [year, month, day, hour, minute, second] = found.slice(1).map(Number);
  return Date.UTC(year, month - 1, day, hour, minute, second) / 1000;
}

export function secondsBetween(start: string | null | undefined, end: string | null | undefined): number | null {
  const a = stampSeconds(start);
  const b = stampSeconds(end);
  return a === null || b === null || b < a ? null : b - a;
}

export interface DurationPart {
  value: number;
  unit: string;
  /** Zero-pad seconds when preceded by minutes (e.g. 7 分 05 秒). */
  pad?: boolean;
}

/** Parts for rendering a duration with Roll/small units; matches `durationText` semantics. */
export function durationParts(seconds: number): DurationPart[] {
  const whole = Math.round(seconds);
  if (whole < 60) return [{ value: whole, unit: "秒" }];
  if (whole >= 3600) {
    // Rounded before it is split, so that 1:59:58 is 2 小时 and never 1 小时 60 分.
    const minutes = Math.round(whole / 60);
    return minutes % 60
      ? [{ value: Math.floor(minutes / 60), unit: "小时" }, { value: minutes % 60, unit: "分" }]
      : [{ value: minutes / 60, unit: "小时" }];
  }
  return whole % 60
    ? [{ value: Math.floor(whole / 60), unit: "分" }, { value: whole % 60, unit: "秒", pad: true }]
    : [{ value: whole / 60, unit: "分" }];
}

/** 「6 分 53 秒」. */
export function durationText(seconds: number): string {
  return durationParts(seconds)
    .map((part) => `${part.pad ? String(part.value).padStart(2, "0") : part.value} ${part.unit}`)
    .join(" ");
}

export function sizeText(bytes: number | null | undefined): string {
  if (typeof bytes !== "number" || !Number.isFinite(bytes)) return "—";
  if (bytes < 1024) return `${bytes} B`;
  const kb = bytes / 1024;
  if (kb < 1024) return `${kb < 10 ? kb.toFixed(1) : Math.round(kb)} KB`;
  return `${(kb / 1024).toFixed(2)} MB`;
}
