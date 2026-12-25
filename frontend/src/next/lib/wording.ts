/**
 * LAN-244: the short title of a risk, 「部位 + 故障」 (docs/cockpit-content.md「文案」). Pure.
 * Every word comes from the nightly report (`src/aion/analysis/`); only the order changes. A sentence
 * this file does not know is shown as the report wrote it.
 */
import { TOO_MANY } from "../../lib/words.ts";
import type { RiskRow } from "../../api/types";
import { codeLabel } from "../../lib/status.ts";

type Row = Pick<RiskRow, "code" | "problem" | "port" | "ports">;

const PROFILE: Record<string, string> = { basic: "基础巡检", standard: "标准巡检" };
const SHOWN = 3;

/** What the number of a refused or failed request means. The services answer in English or with a code. */
export function statusText(status: number): string {
  if (status === 429) return TOO_MANY;
  if (status === 403) return "这个账号不能查看";
  if (status === 404) return "没有这项数据";
  if (status === 502 || status === 503 || status === 504) return "驾驶舱服务没有运行或正忙";
  return status >= 500 ? "驾驶舱服务出错" : "请求没有被接受";
}

export function placesOf(places: string[]): string {
  const shown = places.slice(0, SHOWN).join("、");
  return places.length > SHOWN ? `${shown} 等 ${places.length} 个` : shown;
}

/** 「basic：SSH connect timed out；standard：…」. The same reason twice is said once. */
export function failReason(detail: string): string {
  const parts = detail.split("；").map((part) => {
    const at = part.indexOf("：");
    return at < 0 ? { run: "", why: part.trim() } : { run: part.slice(0, at).trim(), why: part.slice(at + 1).trim() };
  });
  if (new Set(parts.map((part) => part.why)).size === 1) return parts[0].why;
  return parts.map(({ run, why }) => `${PROFILE[run] ?? run} ${why}`.trim()).join("；");
}

/** The faulty parts named in 「风扇故障（环境表）：1/FAN1、2/FAN1」. */
export function faultyParts(problem: string | undefined): string[] {
  const found = /（环境表）：(.+)$/.exec(problem ?? "");
  return found ? found[1].split("、").filter(Boolean) : [];
}

/** Where on the device it is, 「0/FAN0」 or 「CPU」: for a drawing beside the title that says the rest. Empty when it has no place. */
export function faultPlace(row: Row): string {
  const parts = faultyParts(row.problem);
  if (parts.length) return placesOf(parts);
  const ports = row.ports?.length ? row.ports : row.port ? [row.port] : [];
  if (ports.length) return placesOf(ports);
  return /^cpu/.test(row.code ?? "") ? "CPU" : /^mem/.test(row.code ?? "") ? "内存" : /^temp/.test(row.code ?? "") ? "温度" : "";
}

export function faultText(row: Row): string {
  const problem = (row.problem ?? "").trim();
  if (!problem) return codeLabel(row.code);

  const parts = faultyParts(problem);
  if (parts.length) return `${placesOf(parts)} ${problem.slice(0, problem.indexOf("（环境表）"))}`;

  const limit = /^(.+?) ([\d.]+%)（≥([\d.]+%)）$/.exec(problem);
  if (limit) return `${limit[1]} ${limit[2]}，阈值 ${limit[3]}`;

  const failed = /^采集失败（(.+)）$/.exec(problem);
  if (failed) {
    const why = failReason(failed[1]);
    return why === "采集失败" ? why : `采集失败，${why}`;
  }

  const ntp = /^NTP 未同步（(.+)）$/.exec(problem);
  if (ntp) return `NTP 未同步，${/stratum=\d+/.exec(ntp[1])?.[0] ?? ntp[1]}`;

  const places = row.ports?.length ? row.ports : row.port ? [row.port] : [];
  if (row.code?.startsWith("alarm_") && places.length) {
    const fault = problem.split(/（|，| ×/)[0].replace("端口近期 Down", "端口 Down");
    return `${placesOf(places)} ${fault}`;
  }
  return problem;
}
