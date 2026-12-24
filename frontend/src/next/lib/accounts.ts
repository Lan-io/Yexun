/** LAN-248: accounts and audit of the new cockpit. Pure. Times are Taipei whatever the viewing computer is set to. */
import type { DeviceCard } from "../../api/types";
import { accountState, personText, type AccountRow, type AuditRow } from "../../lib/accounts.ts";
import { codeLabel } from "../../lib/status.ts";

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

/**
 * Who or what an audit line is about. A hold is stored as 「device id + risk code」; it reads as on the
 * risk page. A device or code nobody knows any more is shown as it was stored.
 */
export function auditTarget(row: Pick<AuditRow, "kind" | "target">, devices: readonly DeviceCard[]): string {
  const [, id, code] = (row.kind.startsWith("hold_") && /^(\S+) (\S+)$/.exec(row.target)) || [];
  if (!id) return personText(row.target);
  const device = devices.find((d) => d.device_id === id);
  const name = !device?.hostname ? id : device.management_ip ? `${device.hostname}（${device.management_ip}）` : device.hostname;
  return `${name} ${codeLabel(code)}`;
}
