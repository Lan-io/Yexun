import type { FleetPayload } from "../../api/types";
import { nightlyChain } from "../../lib/chain";
import { type FleetTotals, riskDeviceCount } from "../../lib/fleet";
import { bytes, duration, num, timeOf } from "../../lib/format";
import { DAY_RISK_LABEL } from "../../lib/status";
import type { useDeck } from "../../state";
import { MODULES } from "../Shell";

type Deck = ReturnType<typeof useDeck>;

/** Live readouts for the selected component, all from the selected day's files. */
export function nodeFacts(id: string, fleet: FleetPayload | null, t: FleetTotals | null, deck: Deck): [string, string][] {
  const a = fleet?.analysis;
  const dash = "—";
  const reportDays = deck.days.filter((d) => d.has_analysis).length;
  const chain = nightlyChain(fleet, deck.dayRow);
  const profileCmds = (k: "basic" | "standard") =>
    fleet ? num(fleet.devices.reduce((s, d) => s + (d.collect[k]?.commands_total ?? 0), 0)) : dash;
  switch (id) {
    case "devices":
      return [
        ["设备", t ? `${t.devices}` : dash],
        ["厂商", t ? `${t.vendors.length}` : dash],
        ["接口", t ? num(t.ifTotal) : dash],
      ];
    case "inventory":
      return [
        ["登记", `${fleet?.day.counts.inventory_total ?? dash}`],
        ["已巡检", `${fleet?.day.counts.inspected ?? dash}`],
        ["角色", t ? `${t.roles.length}` : dash],
      ];
    case "scheduler":
      return [
        ["阶段", "4"],
        ["已完成", `${chain.filter((c) => c.done).length}/4`],
        ["首段", chain[0].actual ?? chain[0].at],
      ];
    case "lock":
      return [
        ["等不到锁", "退出码 3"],
        ["然后", "跳过这一段"],
        ["共用", "4 段"],
      ];
    case "ssh":
      return [
        ["命令", t ? num(t.cmdTotal) : dash],
        ["成功", t ? num(t.cmdOk) : dash],
        ["原始输出", t ? bytes(t.rawBytes) : dash],
      ];
    case "collect": {
      const b = fleet?.runs.basic;
      const s = fleet?.runs.standard;
      return [
        ["基础巡检", b ? `${b.succeeded_count}/${b.eligible_count} 台，${duration(b.duration_s)}` : dash],
        ["标准巡检", s ? `${s.succeeded_count}/${s.eligible_count} 台，${duration(s.duration_s)}` : dash],
      ];
    }
    case "vendors":
      return t ? t.vendors.map(([v, n]) => [v, `${n} 台`] as [string, string]) : [["厂商", dash]];
    case "profiles":
      return [
        ["基础巡检命令", profileCmds("basic")],
        ["标准巡检命令", profileCmds("standard")],
      ];
    case "parsers":
      return [
        ["接口", t ? num(t.ifTotal) : dash],
        ["温度", t ? `${t.sensors}` : dash],
        ["电源和风扇", t ? `${t.psuCount} 和 ${t.fanCount}` : dash],
        ["待确认", `${a?.counts?.parse_warning_devices ?? 0}`],
      ];
    case "storage":
      return [
        ["原始输出", t ? bytes(t.rawBytes) : dash],
        ["配置备份", t ? bytes(t.backupBytes) : dash],
        ["日期目录", `${deck.days.filter((d) => d.data_present).length}`],
      ];
    case "report":
      return [
        ["生成", a ? timeOf(a.generated_at) : dash],
        ["风险", `${a?.risks?.length ?? dash}`],
        ["建议", `${a?.recommendations?.length ?? dash}`],
      ];
    case "analysis": {
      const riskDevs = fleet ? riskDeviceCount(fleet) : null;
      return [
        ["健康设备率", typeof a?.healthy_rate === "number" ? `${a.healthy_rate}%` : dash],
        ["等级", a?.risk_level ? DAY_RISK_LABEL[a.risk_level] ?? a.risk_level : dash],
        ["风险设备", riskDevs !== null ? `${riskDevs}` : dash],
      ];
    }
    case "registration":
      return [["当天", deck.dayRow?.has_registration_xlsx ? "已生成" : deck.dayRow?.withheld_exports?.includes("registration.xlsx") ? "演示不发布" : "未生成"]];
    case "index":
      return [
        ["拂晓简报天数", `${reportDays}`],
        ["最早", deck.days.length ? deck.days[deck.days.length - 1].date.slice(5) : dash],
        ["最新", deck.latest?.slice(5) ?? dash],
      ];
    case "api":
      return [
        ["绑定", "127.0.0.1"],
        ["方法", "GET"],
        ["数据", deck.dataset.mode === "demo" ? (deck.dataset.kind === "sample" ? "示例" : "脱敏演示") : "本机"],
      ];
    case "spa":
      return [
        ["页面", `${MODULES.length} 个`],
        ["外网", "不访问"],
      ];
    case "entry":
      return [
        ["输错密码", "1 小时内 5 次，锁 15 分钟"],
        ["登录有效", "最长 8 小时，闲置 2 小时"],
        ["端口", "443"],
      ];
    case "demo":
      return [
        ["模式", deck.dataset.mode === "demo" ? (deck.dataset.kind === "sample" ? "示例" : "已脱敏") : "这台机器没有启用"],
        ["截至", deck.dataset.last_day ?? dash],
      ];
    case "gate":
      return [
        ["输错门禁码", "2 次锁定地址，由运维人员解开"],
        ["有效", "8 小时"],
      ];
    case "cloud":
      return [
        ["设备", `${deck.dataset.device_count ?? dash}`],
        ["采集", "没有"],
      ];
    case "llm":
      return [
        ["级别", "摘要、日志"],
        ["配置级", "不收"],
        ["访问", "凭令牌，只对 aiom"],
      ];
    case "assist":
      return [
        ["时段", "每天 13:00 一轮"],
        ["日批", "不参与"],
      ];
    case "queue":
      return [
        ["重试", "最多 3 次"],
        ["过期", "7 天"],
      ];
    case "briefing":
      return [
        ["风险等级", "不改"],
        ["显示", "纯文本"],
      ];
    case "faultcard":
      return [
        ["每天", "最多 10 条"],
        ["命令", "只读，由人执行"],
      ];
    case "qa":
      return [
        ["范围", "平台、设计、设备"],
        ["谁能用", "按账号开通"],
        ["查不到", "回“无数据”"],
      ];
    default:
      return [];
  }
}

