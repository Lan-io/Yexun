/** LAN-248: accounts and audit of the new cockpit. Pure. Times are Taipei whatever the viewing computer is set to. */
import type { DeviceCard } from "../../api/types";
import { accountState, personText, type AccountRow, type AuditRow } from "../../lib/accounts.ts";
import { codeLabel } from "../../lib/status.ts";
import { monthDay } from "./dates.ts";
import { words } from "../../lib/words.ts";

const two = (n: number) => String(n).padStart(2, "0");

function taipei(at: number) {
  const d = new Date(at * 1000 + 8 * 3600_000);
  return {
    year: d.getUTCFullYear(),
    month: d.getUTCMonth() + 1,
    day: d.getUTCDate(),
    clock: `${two(d.getUTCHours())}:${two(d.getUTCMinutes())}`,
    seconds: two(d.getUTCSeconds()),
  };
}

/** Audit time, to the second: 「12-23 13:20:11」, with the year when it is not this one. */
export function auditTime(at: number, now = Date.now() / 1000): string {
  const t = taipei(at);
  const year = t.year === taipei(now).year ? "" : `${t.year}-`;
  return `${year}${two(t.month)}-${two(t.day)} ${t.clock}:${t.seconds}`;
}

/** 「12月23日 08:41」, with the year when it is not this one. */
export function loginTime(at: number | null, now = Date.now() / 1000): string {
  if (at === null) return "从未";
  const t = taipei(at);
  const year = t.year === taipei(now).year ? "" : `${t.year}年`;
  return `${year}${t.month}月${t.day}日 ${t.clock}`;
}

/** Account state and how it stands out: 「bad」 needs somebody, 「end」 is out of use. */
export function stateOf(account: AccountRow): { text: string; tone?: "bad" | "end" } {
  const { text } = accountState(account);
  if (!account.enabled) return { text, tone: "end" };
  return text === "已锁定" || text === "待改密码" ? { text, tone: "bad" } : { text };
}

/** Accounts whose name or user name contains the words typed. */
export function matching(accounts: readonly AccountRow[], typed: string): AccountRow[] {
  const words = typed.trim().toLowerCase();
  return accounts.filter((a) => a.username.toLowerCase().includes(words) || a.display_name.toLowerCase().includes(words));
}

function deviceName(id: string, devices: readonly DeviceCard[]): string {
  const device = devices.find((d) => d.device_id === id);
  if (!device?.hostname) return id;
  return device.management_ip ? `${device.hostname}（${device.management_ip}）` : device.hostname;
}

const FILE_NAME = words({ "daily_inspection.html": "拂晓简报", "registration.xlsx": "登记表" });

/** A download is stored as its address. The day is in it since LAN-234; older lines say that it was not kept. */
function downloadText(row: Pick<AuditRow, "target" | "detail">, devices: readonly DeviceCard[], now: number): string {
  const dayText = (day: string) => (day.startsWith(String(taipei(now).year)) ? "" : `${day.slice(0, 4)}年`) + monthDay(day);
  const backup = /^\/export\/backup\/(\d{4}-\d{2}-\d{2})\/([\w-]+)\.cfg$/.exec(row.target);
  if (backup) return `${deviceName(backup[2], devices)} 配置备份 ${dayText(backup[1])}`;
  const file = /^\/export\/([\w.]+)(?:\?date=(\d{4}-\d{2}-\d{2}))?$/.exec(row.target);
  const name = file && FILE_NAME[file[1]];
  if (!name) return row.target;
  return file[2] ? `${name} ${dayText(file[2])}` : `${name}，${row.detail.bad_date ? "日期不对" : "没有记日期"}`;
}

/**
 * Who or what an audit line is about. A hold is stored as 「device id + risk code」; it reads as on the
 * risk page. A device, code or file nobody knows any more is shown as it was stored.
 */
export function auditTarget(row: Pick<AuditRow, "kind" | "target" | "detail">, devices: readonly DeviceCard[], now = Date.now() / 1000): string {
  if (row.kind === "assist_run" && row.target) return `计划任务 ${row.target}`;
  if (row.kind.startsWith("export")) return downloadText(row, devices, now);
  const [, id, code] = (row.kind.startsWith("hold_") && /^(\S+) (\S+)$/.exec(row.target)) || [];
  return id ? `${deviceName(id, devices)} ${codeLabel(code)}` : personText(row.target);
}
