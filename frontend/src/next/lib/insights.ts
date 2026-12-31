/**
 * LAN-288: pure presentation helpers for M8.2 Auxiliary Insights
 * (LAN-283 trends/recurrence, LAN-284 ports, LAN-285 config correlations).
 *
 * Strictly preserves insight_type + signal_strength(info|attention) semantics,
 * never creates formal P0-P3 grades, and never presents temporal overlap as causality.
 */
import type {
  ConfigCorrelationItem,
  DeviceInsights,
  HealthTrendWindow,
  InsightSignalStrength,
  RiskRecurrenceItem,
} from "../../api/types";

export const CORRELATION_DISCLAIMER_FALLBACK =
  "时间关联不代表因果关系 (temporal_overlap 仅为时间窗重叠，不构成因果关系)。";

export function formatDisclaimer(text: string | null | undefined): string {
  if (!text) return CORRELATION_DISCLAIMER_FALLBACK;
  return text.replace(/（/g, "(").replace(/）/g, ")").replace(/结论/g, "关系");
}

export const HEALTH_METRIC_ORDER: readonly string[] = [
  "device_score",
  "cpu_percent",
  "memory_percent",
  "temp_max_c",
];

const METRIC_LABELS: Record<string, string> = {
  device_score: "设备分",
  cpu_percent: "CPU 使用率",
  memory_percent: "内存使用率",
  temp_max_c: "最高温度",
};

const SIGNAL_LABELS: Record<InsightSignalStrength, string> = {
  info: "常规",
  attention: "关注",
};

const INSIGHT_TYPE_LABELS: Record<string, string> = {
  sustained_drift_up: "持续上升",
  sustained_drift_down: "持续下降",
  spike_only: "单日突升",
  stable: "平稳",
  insufficient_history: "历史样本偏少 (insufficient_history)",
  risk_flapping: "频繁闪断",
  risk_recurrent: "多次复发",
  risk_persistent: "持续未恢复",
  risk_single_episode: "单次出现",
  port_newly_down: "新增 Down",
  port_flapping: "端口闪断",
  port_error_growth: "错包增长",
  port_transition: "端口状态变化",
  port_counter_reset: "错包计数清零",
  port_no_anomaly: "无异常变化",
  counter_unavailable: "单口错包计数不可用 (counter_unavailable)",
  insufficient_data: "样本偏少 (insufficient_data)",
  temporal_overlap: "配置变更时间窗重叠",
  no_temporal_overlap: "无时间窗重叠",
  no_config_change: "近 30 日无配置变更",
};

const DOMAIN_LABELS: Record<string, string> = {
  aaa: "AAA 认证",
  acl: "ACL 策略",
  interface: "接口配置",
  ntp: "NTP 时钟",
  routing: "路由协议",
  snmp: "SNMP 监控",
  stp: "STP 环路保护",
  vlan: "VLAN 划分",
  other: "其他配置",
};

const REASON_LABELS: Record<string, string> = {
  no_comparable_config_backups: "近 30 日无两份可比配置备份",
  observation_window_incomplete: "变更后 T..T+3 观察窗尚未走完",
  incomplete_observation_window: "T-1..T+3 存在缺采或未评估日期",
  no_evaluable_observation_window: "观察窗内无可评估日期",
  fewer_than_two_valid_basic_days: "有效基础巡检少于 2 天",
  no_comparable_per_port_counter_pair: "缺少同端口同方向的跨日错包对",
  per_port_counters_unavailable: "当前厂商/命令未提供单口错包计数",
};

const TRANSITION_LABELS: Record<string, string> = {
  up_to_down: "Up -> Down",
  down_to_up: "Down -> Up",
  state_change: "状态变化",
  new_port: "新增接口",
  missing_port: "接口消失",
  error_growth: "错包增长",
  counter_reset: "计数清零",
};

export function metricLabel(metric: string): string {
  return Object.hasOwn(METRIC_LABELS, metric) ? METRIC_LABELS[metric] : metric;
}

export function signalLabel(signal: string | null | undefined): string {
  return signal === "attention" ? SIGNAL_LABELS.attention : SIGNAL_LABELS.info;
}

export function signalTone(signal: string | null | undefined): InsightSignalStrength {
  return signal === "attention" ? "attention" : "info";
}

export function insightTypeLabel(kind: string | null | undefined): string {
  if (!kind) return "—";
  return Object.hasOwn(INSIGHT_TYPE_LABELS, kind) ? INSIGHT_TYPE_LABELS[kind] : kind;
}

export function domainLabel(domain: string): string {
  return Object.hasOwn(DOMAIN_LABELS, domain) ? `${DOMAIN_LABELS[domain]} (${domain})` : domain;
}

export function insightReasonLabel(reason: string | null | undefined): string {
  if (!reason) return "";
  return Object.hasOwn(REASON_LABELS, reason) ? REASON_LABELS[reason] : reason;
}

export function transitionLabel(kind: string): string {
  return Object.hasOwn(TRANSITION_LABELS, kind) ? TRANSITION_LABELS[kind] : kind;
}

export function formatTrendSummary(win: HealthTrendWindow | null | undefined): string {
  if (!win) return "无趋势数据";
  if (win.status === "insufficient_history") {
    return `历史样本偏少 (insufficient_history，有效 ${win.valid_days}/${win.min_required_days} 天)`;
  }
  const unit = win.unit === "score" ? " 分" : win.unit;
  const parts: string[] = [];
  if (typeof win.median === "number") parts.push(`中位 ${Number(win.median.toFixed(1))}${unit}`);
  if (typeof win.estimated_change === "number") {
    const sign = win.estimated_change > 0 ? "+" : "";
    parts.push(`估计变化 ${sign}${Number(win.estimated_change.toFixed(1))}${unit}`);
  }
  if (typeof win.kendall_tau === "number") {
    parts.push(`τ ${win.kendall_tau.toFixed(2)}`);
  }
  if (win.spike_days > 0) {
    parts.push(`突升 ${win.spike_days} 天`);
  }
  return parts.join(" · ") || "平稳";
}

export function riskRecurrenceForCode(
  insights: DeviceInsights | null | undefined,
  code: string,
): RiskRecurrenceItem[] {
  if (!insights?.risk_recurrence?.items) return [];
  return insights.risk_recurrence.items.filter((item) => item.code === code);
}

export function configCorrelationsForCode(
  insights: DeviceInsights | null | undefined,
  code: string,
): ConfigCorrelationItem[] {
  if (!insights?.config_correlations?.items) return [];
  return insights.config_correlations.items.filter((item) => item.risk_code === code);
}

export function isPortRelatedRisk(code: string): boolean {
  return /^(?:port_|if_|interface_|alarm_link|alarm_optical|alarm_eth)/.test(code);
}
