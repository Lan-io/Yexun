import type { DeviceCard, RunSummary } from "../api/types";
import { seconds } from "./sky.ts";

export const PASSES = ["basic", "standard"] as const;
export type Pass = (typeof PASSES)[number];
export const PASS_NAME: Record<Pass, string> = { basic: "基础巡检", standard: "标准巡检" };

export interface Visit {
  id: string;
  host: string;
  /** Left and right edge in pixels. */
  from: number;
  to: number;
  ok: number;
  total: number;
  failed: boolean;
}

export interface Round {
  pass: Pass;
  from: number;
  to: number;
  visits: Visit[];
}

/**
 * The night's passes over a strip of ``width`` pixels. A second is as wide in both passes; the
 * wait between them is not to scale, it is always ``gap`` pixels.
 */
export function rounds(devices: DeviceCard[], runs: Partial<Record<Pass, RunSummary | null>>, width: number, gap: number): Round[] {
  const spans = PASSES.flatMap((pass) => {
    const run = runs[pass];
    const start = seconds(run?.started_at);
    const end = seconds(run?.finished_at);
    return run && start !== null && end !== null && end > start ? [{ pass, start, end }] : [];
  });
  const total = spans.reduce((a, s) => a + s.end - s.start, 0);
  const scale = total ? (width - gap * (spans.length - 1)) / total : 0;
  let left = 0;
  return spans.map(({ pass, start, end }) => {
    const x = (t: number) => left + (t - start) * scale;
    const round: Round = {
      pass,
      from: left,
      to: x(end),
      visits: devices.flatMap((d): Visit[] => {
        const c = d.collect[pass];
        const [a, b] = [seconds(c?.started_at), seconds(c?.finished_at)];
        if (!c || a === null || b === null) return [];
        return [{ id: d.device_id, host: d.hostname ?? d.device_id, from: x(a), to: x(b), ok: c.commands_ok, total: c.commands_total, failed: c.success === false }];
      }),
    };
    left = round.to + gap;
    return round;
  });
}
