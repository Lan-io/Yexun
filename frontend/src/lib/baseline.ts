// LAN-194: view helpers for the configuration baseline section (pure, tested).
import type { BaselineDevice, BaselinePayload } from "../api/types";

export const BASELINE_STATUS_TEXT: Record<BaselineDevice["status"], string> = {
  checked: "",
  no_backup: "近 31 天没有备份",
  not_covered: "该厂商暂无基线规则",
};

export interface BaselineRow {
  device: BaselineDevice;
  /** Short note when the device was not checked; empty when it was. */
  note: string;
}

/** Devices with hits first (most hits first), then clean, then unchecked; stable by id. */
export function baselineRows(data: BaselinePayload | null, hitsOnly: boolean): BaselineRow[] {
  if (!data) return [];
  const rank = (d: BaselineDevice) => (d.status !== "checked" ? 2 : d.hits.length > 0 ? 0 : 1);
  return data.devices
    .filter((d) => !hitsOnly || d.hits.length > 0)
    .slice()
    .sort(
      (a, b) =>
        rank(a) - rank(b) || b.hits.length - a.hits.length || a.device_id.localeCompare(b.device_id),
    )
    .map((device) => ({ device, note: BASELINE_STATUS_TEXT[device.status] }));
}

/** Per-rule hit counts in rule order, rules with no hit kept (count 0). */
export function ruleCounts(data: BaselinePayload | null): { id: string; title: string; category: string; count: number }[] {
  if (!data) return [];
  const counts = new Map<string, number>();
  for (const d of data.devices) for (const h of d.hits) counts.set(h.rule_id, (counts.get(h.rule_id) ?? 0) + 1);
  return data.rules.map((r) => ({ id: r.id, title: r.title, category: r.category, count: counts.get(r.id) ?? 0 }));
}

export function baselineSummaryText(data: BaselinePayload): string {
  const s = data.summary;
  const parts = [`已检查 ${s.checked} 台`, `${s.with_hits} 台有不合规项（共 ${s.hits} 项）`];
  if (s.no_backup) parts.push(`${s.no_backup} 台无备份`);
  if (s.not_covered) parts.push(`${s.not_covered} 台厂商暂无规则`);
  return parts.join("，");
}

export function lineRef(lineNos: number[]): string {
  return lineNos.length ? `第 ${lineNos.join("、")} 行` : "缺少该配置";
}
