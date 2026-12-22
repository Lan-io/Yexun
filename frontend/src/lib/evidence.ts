import type { RiskRow } from "../api/types";

/**
 * The one fact that matters in a risk row, short enough for one line. The full sentence from
 * the report is always in the detail; whatever is not recognised is shown as the report wrote it.
 */

const PORTS: [RegExp, string][] = [
  [/\bHundredGigE/g, "100GE"],
  [/\bFortyGigE/g, "40GE"],
  [/\bTwenty-FiveGigE/g, "25GE"],
  [/\bTen-GigabitEthernet/g, "XGE"],
  [/\bM-GigabitEthernet/g, "MGE"],
  [/\bXGigabitEthernet/g, "XGE"],
  [/\bGigabitEthernet/g, "GE"],
];

/** Interface names in the short form the vendors' own CLIs accept. */
export function shortPort(text: string): string {
  return PORTS.reduce((out, [from, to]) => out.replace(from, to), text);
}

const pick = (text: string, re: RegExp) => re.exec(text)?.[1]?.trim() ?? "";

export function evidence(row: Pick<RiskRow, "code" | "problem" | "port" | "ports">): string {
  const text = (row.problem ?? "").trim();
  const ports = row.ports?.length ? row.ports : row.port ? [row.port] : [];
  if (ports.length > 1) return `${shortPort(ports[0])} 等 ${ports.length} 口`;
  if (ports.length === 1) return shortPort(ports[0]);
  let found = "";
  switch (row.code) {
    case "collect_fail":
      found = pick(text, /：(.+?)(?:；|）$)/);
      break;
    case "cpu_critical":
    case "cpu_high":
    case "mem_critical":
    case "mem_high":
    case "memory_high":
      found = pick(text, /(\d+(?:\.\d+)?%)/);
      break;
    case "temperature_abnormal":
    case "temp_abnormal":
      found = pick(text, /(最高 [^，]+)$/);
      break;
    case "ntp_unsync":
      found = pick(text, /(stratum=\d+)/).replace("=", " ");
      break;
    case "env_fan_fault":
    case "env_power_fault":
      found = pick(text, /：(.+)$/);
      break;
    case "backup_missing":
      return text.startsWith("关键设备") ? "关键设备" : "";
  }
  return found || shortPort(text);
}
