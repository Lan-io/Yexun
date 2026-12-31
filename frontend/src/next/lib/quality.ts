/**
 * LAN-288: pure presentation helpers for LAN-282 7-dimension parse quality.
 * Never alters formulas, denominators, exclusions, or formal risk grades.
 */
import type {
  DeviceCard,
  QualityDeviceRow,
  QualityDimKey,
  QualityDimension,
  QualityGroupRow,
  QualityPayload,
  QualityProfileKey,
} from "../../api/types";

export const QUALITY_PROFILES: readonly QualityProfileKey[] = ["basic", "standard"];

export const PROFILE_LABEL: Record<QualityProfileKey, string> = {
  basic: "基础巡检 (basic)",
  standard: "标准巡检 (standard)",
};

export const QUALITY_DIMS: readonly { key: QualityDimKey; name: string; lowerIsBetter?: boolean }[] = [
  { key: "collection_success", name: "采集成功" },
  { key: "command_success", name: "命令成功" },
  { key: "output_completeness", name: "输出完整" },
  { key: "parse_success", name: "解析成功" },
  { key: "field_coverage", name: "字段覆盖" },
  { key: "unknown_content", name: "未识别行占比", lowerIsBetter: true },
  { key: "capability_coverage", name: "能力覆盖" },
];

const REASON_LABELS: Record<string, string> = {
  skipped: "已跳过",
  not_attempted: "未尝试采集",
  disabled: "设备已停用",
  profile_not_applicable: "该类型不适用此巡检",
  no_collection_evidence: "无采集记录",
  meta_corrupt: "采集概要文件损坏",
  confirmed_unsupported: "已确认机型不支持",
  no_command_records: "无命令记录",
  meta_missing: "缺少采集概要文件",
  all_commands_excluded: "全部命令已排除",
  raw_expired: "原始输出已过期 (raw_expired)",
  no_successful_commands: "无成功命令",
  meta_bytes_missing: "缺少字节数记录",
  command_name_missing: "缺少命令名",
  raw_file_missing: "原始输出文件缺失",
  size_mismatch: "原始文件大小不一致",
  truncated: "输出被截断",
  command_failed: "命令执行失败",
  diagnostics_missing: "缺少解析详情 (diagnostics_missing)",
  diagnostics_corrupt: "解析详情文件损坏",
  all_sections_not_evaluated: "全部分节未评估",
  section_not_evaluated: "分节未评估",
  upstream_not_collected: "上游未采集或失败",
  not_collected: "未采集",
  rejected_unconfirmed: "命令被拒 (待确认)",
  blank_output: "空输出",
  no_alarm_command_for_vendor: "该厂商无活跃告警命令",
  other_not_evaluated: "其他未评估原因",
  field_contract_unavailable: "缺少字段定义",
  no_evaluated_sections: "无已评估分节",
  no_candidate_lines: "无候选解析行",
  capability_contract_unavailable: "缺少能力定义",
  all_capabilities_excluded: "全部能力已排除",
  quality_missing: "当日无质量评估数据",
};

const SECTION_LABELS: Record<string, string> = {
  identity: "身份",
  cpu: "CPU",
  memory: "内存",
  interfaces: "接口",
  stack: "堆叠/集群",
  power: "电源",
  fans: "风扇",
  temperature: "温度",
  alarms: "活跃告警",
  traps: "Trap",
  logs: "日志",
  clock: "时钟",
  ntp: "NTP",
};

export function qualityReasonLabel(reason: string | null | undefined): string {
  if (!reason) return "";
  return Object.hasOwn(REASON_LABELS, reason) ? REASON_LABELS[reason] : reason;
}

export function qualitySectionLabel(section: string): string {
  return Object.hasOwn(SECTION_LABELS, section) ? SECTION_LABELS[section] : section;
}

export type QualityDimState = "evaluated" | "raw_expired" | "not_evaluated";

/**
 * Classify a dimension strictly by its API status/reason.
 * Never turns ``not_evaluated`` or ``raw_expired`` into success or failure.
 */
export function qualityDimState(dim: QualityDimension | null | undefined): QualityDimState {
  if (!dim) return "not_evaluated";
  if (dim.status !== "evaluated") {
    if (dim.not_evaluated_reason === "raw_expired" || (dim.raw_expired_count ?? 0) > 0) {
      return "raw_expired";
    }
    return "not_evaluated";
  }
  return "evaluated";
}

export function formatQualityRate(dim: QualityDimension | null | undefined): string {
  const state = qualityDimState(dim);
  if (state === "raw_expired") return "已过期";
  if (state === "not_evaluated" || !dim || typeof dim.rate !== "number") return "未评估";
  const pct = dim.rate * 100;
  if (pct === 0) return "0%";
  if (pct === 100) return "100%";
  return `${pct.toFixed(1)}%`;
}

export function formatQualityRatio(dim: QualityDimension | null | undefined): string {
  if (!dim) return "—";
  if (dim.status !== "evaluated" && dim.denominator === 0) return "0/0";
  return `${dim.numerator}/${dim.denominator}`;
}

export function qualityDimNote(dim: QualityDimension | null | undefined): string {
  if (!dim) return "未评估";
  const notes: string[] = [];
  if (dim.status !== "evaluated") {
    const why = qualityReasonLabel(dim.not_evaluated_reason);
    notes.push(why || "未评估 (not_evaluated)");
  }
  if ((dim.raw_expired_count ?? 0) > 0 && dim.not_evaluated_reason !== "raw_expired") {
    notes.push(`原始输出过期 ${dim.raw_expired_count} 台 (raw_expired)`);
  }
  if ((dim.excluded_count ?? 0) > 0) {
    const reasons = Object.entries(dim.excluded_reasons ?? {})
      .filter(([, count]) => count > 0)
      .map(([key, count]) => `${qualityReasonLabel(key)} ${count}`)
      .join("，");
    notes.push(reasons ? `排除 ${dim.excluded_count} (${reasons})` : `排除 ${dim.excluded_count}`);
  }
  if ((dim.parse_partial_count ?? 0) > 0 || (dim.parse_failed_count ?? 0) > 0) {
    const parts = [
      (dim.parse_partial_count ?? 0) > 0 ? `部分解析 ${dim.parse_partial_count}` : "",
      (dim.parse_failed_count ?? 0) > 0 ? `解析失败 ${dim.parse_failed_count}` : "",
      (dim.not_evaluated_count ?? 0) > 0 ? `未评估 ${dim.not_evaluated_count}` : "",
    ].filter(Boolean);
    if (parts.length) notes.push(parts.join("，"));
  }
  if (dim.unknown_tokens && dim.unknown_tokens.length > 0) {
    notes.push(`未识别标记：${dim.unknown_tokens.slice(0, 4).join("、")}`);
  }
  return notes.join(" · ");
}

export interface FreshnessItem {
  label: string;
  value: string;
  muted?: boolean;
}

const shortStamp = (stamp: string | null | undefined): string => {
  if (!stamp) return "未记录";
  const match = /\d{2}:\d{2}(?::\d{2})?/.exec(stamp);
  return match ? stamp.replace("T", " ").slice(0, 19) : stamp;
};

export function freshnessItems(payload: QualityPayload): FreshnessItem[] {
  const f = payload.freshness;
  const basicOut = payload.profiles?.basic?.dimensions.output_completeness;
  const stdOut = payload.profiles?.standard?.dimensions.output_completeness;
  const anyExpired =
    qualityDimState(basicOut) === "raw_expired" ||
    qualityDimState(stdOut) === "raw_expired" ||
    (basicOut?.raw_expired_count ?? 0) > 0 ||
    (stdOut?.raw_expired_count ?? 0) > 0;
  const rawLabel = f
    ? f.raw_present === true
      ? "当日 raw/ 仍在本地"
      : anyExpired
        ? "raw/ 已过期 (raw_expired)"
        : f.raw_present === null
          ? "只读服务不读 raw/"
          : "无本地 raw/"
    : anyExpired
      ? "raw/ 已过期 (raw_expired)"
      : "—";

  return [
    { label: "质量评估", value: shortStamp(f?.quality_generated_at ?? payload.generated_at) },
    { label: "拂晓简报", value: shortStamp(f?.analysis_generated_at), muted: !f?.analysis_generated_at },
    { label: "基础巡检", value: shortStamp(f?.basic_finished_at), muted: !f?.basic_finished_at },
    { label: "标准巡检", value: shortStamp(f?.standard_finished_at), muted: !f?.standard_finished_at },
    { label: "原始输出", value: rawLabel, muted: f?.raw_present !== true },
  ];
}

export interface CapabilityMatrixRow {
  deviceId: string;
  hostname: string;
  ip: string;
  vendor: string;
  model: string;
  softwareVersion: string;
  capability: QualityDimension;
  parse: QualityDimension;
  field: QualityDimension;
  output: QualityDimension;
  notes: string[];
  hasAttention: boolean;
}

export function capabilityMatrixRows(
  payload: QualityPayload,
  profile: QualityProfileKey,
  cards: readonly DeviceCard[],
): CapabilityMatrixRow[] {
  const byId = new Map(cards.map((card) => [card.device_id, card]));
  return payload.devices
    .filter((row) => row.profile === profile)
    .map((row: QualityDeviceRow) => {
      const card = byId.get(row.device_id);
      const cap = row.dimensions.capability_coverage;
      const parse = row.dimensions.parse_success;
      const field = row.dimensions.field_coverage;
      const output = row.dimensions.output_completeness;
      const unknown = row.dimensions.unknown_content;
      const notes: string[] = [];

      if (cap.uncovered_sections?.length) {
        notes.push(`未覆盖：${cap.uncovered_sections.map(qualitySectionLabel).join("、")}`);
      }
      if (parse.failed_sections?.length) {
        notes.push(`解析失败：${parse.failed_sections.map(qualitySectionLabel).join("、")}`);
      }
      if (parse.partial_sections?.length) {
        notes.push(`部分解析：${parse.partial_sections.map(qualitySectionLabel).join("、")}`);
      }
      if (field.inventory_fallback_fields?.length) {
        notes.push(`清单回退：${field.inventory_fallback_fields.join("、")}`);
      }
      if (unknown.unknown_tokens?.length) {
        notes.push(`未识别标记：${unknown.unknown_tokens.join("、")}`);
      }
      for (const dimKey of ["capability_coverage", "parse_success", "output_completeness"] as const) {
        const d = row.dimensions[dimKey];
        if (d.status !== "evaluated" && d.not_evaluated_reason) {
          const text = qualityReasonLabel(d.not_evaluated_reason);
          if (text && !notes.includes(text)) notes.push(text);
        }
      }

      const hasNonEvaluated = (["capability_coverage", "parse_success", "output_completeness"] as const).some(
        (dimKey) => row.dimensions[dimKey].status !== "evaluated",
      );
      const hasAttention =
        hasNonEvaluated ||
        Boolean(parse.failed_sections?.length) ||
        Boolean(parse.partial_sections?.length) ||
        Boolean(cap.uncovered_sections?.length) ||
        Boolean(unknown.unknown_tokens?.length) ||
        (cap.status === "evaluated" && typeof cap.rate === "number" && cap.rate < 1) ||
        (parse.status === "evaluated" && typeof parse.rate === "number" && parse.rate < 1);

      return {
        deviceId: row.device_id,
        hostname: card?.hostname ?? row.device_id,
        ip: card?.management_ip ?? "",
        vendor: row.vendor,
        model: row.model,
        softwareVersion: row.software_version,
        capability: cap,
        parse,
        field,
        output,
        notes,
        hasAttention,
      };
    })
    .sort((a, b) => Number(b.hasAttention) - Number(a.hasAttention) || a.hostname.localeCompare(b.hostname, "zh-CN"));
}

export function groupsForProfile(payload: QualityPayload, profile: QualityProfileKey): QualityGroupRow[] {
  return payload.groups.filter((group) => group.profile === profile);
}
