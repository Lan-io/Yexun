import type { DeviceCard } from "../api/types";
import type { District, Storey } from "./town.ts";

export const PASSES = ["basic", "standard"] as const;
export type Pass = (typeof PASSES)[number];
export const PASS_NAME: Record<Pass, string> = { basic: "基础巡检", standard: "标准巡检" };

/** Both passes as districts, their storeys in the order the patrol came by. Windows are answered commands. */
export function rounds(devices: DeviceCard[]): District[] {
  return PASSES.flatMap((pass) => {
    const seen = devices.filter((d) => d.collect[pass]).sort((a, b) => (a.collect[pass]!.started_at ?? "~").localeCompare(b.collect[pass]!.started_at ?? "~"));
    if (!seen.length) return [];
    return [
      {
        key: pass,
        label: PASS_NAME[pass],
        tail: seen[0].collect[pass]!.started_at?.slice(11, 16),
        storeys: seen.map((d): Storey => {
          const c = d.collect[pass]!;
          const failed = c.success === false;
          return {
            id: d.device_id,
            host: d.hostname ?? d.device_id,
            state: failed ? "dark" : "calm",
            s: failed ? "P1" : "",
            old: false,
            lit: c.commands_total ? c.commands_ok / c.commands_total : 0,
            item: null,
          };
        }),
      },
    ];
  });
}
