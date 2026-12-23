/** LAN-243: the pages of the new cockpit and who sees them. Pure. */
import type { Dataset } from "../../api/types";
import type { Access, GateMode } from "../../lib/access";

export const HOME = "/next";

export type SectionKey =
  | "overview"
  | "risks"
  | "history"
  | "collect"
  | "backups"
  | "ask"
  | "arch"
  | "holds"
  | "accounts";

export interface Section {
  key: SectionKey;
  name: string;
  path: string;
  /** The page of the current cockpit that does this job until the new one is built. */
  current: string;
  adminOnly?: boolean;
}

export const MAIN: Section[] = [
  { key: "overview", name: "总览", path: HOME, current: "/deck" },
  { key: "risks", name: "风险", path: `${HOME}/risks`, current: "/deck/risks" },
  { key: "history", name: "历史", path: `${HOME}/history`, current: "/deck/timeline" },
  { key: "collect", name: "采集", path: `${HOME}/collect`, current: "/deck/ops" },
  { key: "backups", name: "备份", path: `${HOME}/backups`, current: "/deck/backups" },
];

export const OTHER: Section[] = [
  { key: "ask", name: "问答", path: `${HOME}/ask`, current: "/deck/ask" },
  { key: "arch", name: "架构", path: `${HOME}/arch`, current: "/deck/arch" },
  { key: "holds", name: "挂起", path: `${HOME}/holds`, current: "/deck/holds", adminOnly: true },
  { key: "accounts", name: "账号", path: `${HOME}/accounts`, current: "/deck/accounts", adminOnly: true },
];

export function visible(sections: readonly Section[], admin: boolean): Section[] {
  return sections.filter((section) => admin || !section.adminOnly);
}

/** The menu entry an address belongs to. Device pages are reached from the overview. */
export function sectionOf(pathname: string): SectionKey | null {
  const path = pathname.replace(/\/+$/, "") || "/";
  if (path === HOME || path.startsWith(`${HOME}/device/`)) return "overview";
  return [...MAIN, ...OTHER].find((s) => s.key !== "overview" && (path === s.path || path.startsWith(`${s.path}/`)))?.key ?? null;
}

/** The same for every address inside one page: a chosen risk or a tab is not another page, another device is. */
export function pageOf(pathname: string): string {
  const path = pathname.replace(/\/+$/, "") || "/";
  return path.startsWith(`${HOME}/device/`) ? path : (sectionOf(path) ?? path);
}

/** What a demo shows: sanitized field data, or replayed test samples (LAN-178). */
export function demoData(dataset: Dataset): string {
  return dataset.kind === "sample" ? "示例数据" : "脱敏数据";
}

/** The two lines at the foot of the menu. ``asked``: how far the question who is signed in has got. */
export function identity(
  access: Access,
  mode: GateMode,
  dataset: Dataset,
  asked: "loading" | "failed" | "done",
): { name: string; role: string } {
  if (access.me) return { name: access.me.display_name, role: access.me.role === "admin" ? "管理员" : "只读" };
  if (asked !== "done") return { name: "账号", role: asked === "failed" ? "未取到" : "正在读取" };
  if (dataset.mode === "demo") return { name: "演示访客", role: demoData(dataset) };
  if (mode === "1") return { name: "门禁码登录", role: "共用" };
  return { name: "本机", role: "未启用登录" };
}
