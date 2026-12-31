// Shapes returned by /api/* (src/aion/cockpit/deck.py). Every field may be absent
// on a partial day, so consumers treat values as optional.

export type DisplayStatus =
  | "healthy"
  | "info"
  | "warning"
  | "critical"
  | "collect_failed"
  | "not_run"
  | "no_data"
  | "parse_warning";

export interface DayRow {
  date: string;
  data_present: boolean;
  reports_present: boolean;
  device_count: number;
  has_analysis: boolean;
  has_daily_inspection_html: boolean;
  has_registration_xlsx: boolean;
  /** Exports the field had for this day but a demo deployment does not publish. */
  withheld_exports?: string[];
}

export interface Dataset {
  mode: "local" | "demo";
  /** Demo roots only: "demo" = sanitized field data, "sample" = replayed test fixtures (LAN-178). */
  kind?: "demo" | "sample";
  sanitized: boolean;
  generated_at?: string | null;
  first_day?: string | null;
  last_day?: string | null;
  device_count?: number | null;
}

export interface DaysPayload {
  days: DayRow[];
  latest: string | null;
  dataset?: Dataset;
}

export interface RiskRow {
  device_id: string;
  hostname?: string;
  management_ip?: string;
  vendor?: string;
  role?: string;
  severity?: string;
  code?: string;
  /** Legacy LAN-246 field, retained for backward compatibility with older payloads. */
  night?: RiskNight["state"];
  /** LAN-279, on an unconfirmed trend row: why disappearance could not be confirmed. */
  reason?: "not_collected" | "not_evaluated" | string;
  reason_label?: string;
  problem?: string;
  impact?: string;
  recommendation?: string;
  deduction?: number;
  trend?: string;
  trend_label?: string;
  consecutive_days?: number;
  age_label?: string;
  port?: string | null;
  ports?: string[];
  alarm_kind?: string;
  native_level?: string;
  sample?: string;
  sample_full?: string;
  sample_count?: number;
  repeat_count?: number;
  clock_unreliable?: boolean;
  device_recorded_time?: string;
  status?: string;
  status_label?: string;
}

export interface ParseWarning {
  device_id: string;
  hostname?: string;
  management_ip?: string;
  vendor?: string;
  code?: string;
  file?: string;
  message?: string;
}

export interface ChartItem {
  key: string;
  label: string;
  value: number;
}

export interface ProfileRun {
  eligible?: number;
  succeeded?: number;
  failed?: number;
  skipped?: number;
  started_at?: string;
  finished_at?: string;
  present?: boolean;
  incomplete?: boolean;
  source?: string;
}

export interface TopItem {
  device_id: string;
  hostname?: string;
  management_ip?: string;
  vendor?: string;
  role?: string;
  value?: number;
}

export interface ResourceTrend {
  device_id: string;
  hostname?: string;
  management_ip?: string;
  cpu?: number | null;
  cpu_previous?: number | null;
  cpu_delta?: number | null;
  memory?: number | null;
  memory_previous?: number | null;
  memory_delta?: number | null;
}

export interface AnalysisView {
  date?: string;
  generated_at?: string;
  inventory_total?: number;
  inspected_count?: number;
  profiles?: Record<string, ProfileRun>;
  /** Inspected devices with no P0–P2 risk (LAN-159). */
  healthy_devices?: number | null;
  /** healthy_devices / inspected_count, floored percent; null when nothing was inspected. */
  healthy_rate?: number | null;
  risk_level?: string;
  counts?: Record<string, number>;
  charts?: { outcome?: ChartItem[]; severity?: ChartItem[] };
  backup_summary?: string;
  recommendations?: string[];
  top_cpu?: TopItem[];
  top_memory?: TopItem[];
  trend?: {
    available?: boolean;
    previous_date?: string;
    new?: RiskRow[];
    continuing?: RiskRow[];
    resolved?: RiskRow[];
    unconfirmed?: RiskRow[];
    counts?: Record<string, number>;
    resources?: ResourceTrend[];
  };
  clock_unreliable_note?: string;
  parse_warnings?: ParseWarning[];
  risks?: RiskRow[];
  alarm_lines?: RiskRow[];
}

export interface CommandStats {
  success?: boolean | null;
  error?: string | null;
  started_at?: string;
  finished_at?: string;
  duration_s?: number | null;
  commands_ok: number;
  commands_total: number;
  bytes: number;
}

export interface TempSummary {
  count?: number | null;
  abnormal?: number | null;
  max_c?: number | null;
  headroom_ratio?: number | null;
  hottest?: {
    chassis?: number | null;
    slot?: number | string | null;
    sensor?: string;
    current_c?: number;
    upper_c?: number;
  } | null;
}

export interface DeviceCard {
  device_id: string;
  hostname?: string;
  management_ip?: string;
  vendor?: string;
  model?: string;
  model_full?: string;
  device_type?: string;
  role?: string;
  site?: string;
  tags: string[];
  enabled?: boolean;
  data_present: boolean;
  status: DisplayStatus;
  risk_level?: string | null;
  /** 100 − this device's deductions (floor 0); null when the day has no analysis. */
  device_score?: number | null;
  basic_status?: string | null;
  standard_status?: string | null;
  parse_warning: boolean;
  risk_count: number;
  risk_codes: string[];
  software_version?: string;
  uptime?: string;
  uptime_minutes?: number | null;
  cpu?: number | null;
  memory?: number | null;
  cpu_delta?: number | null;
  memory_delta?: number | null;
  temperature?: TempSummary | null;
  power?: { count?: number | null; present?: number | null; supplying?: number | null; states: Record<string, number> } | null;
  fans?: { count?: number | null; present?: number | null; states: Record<string, number> } | null;
  interfaces?: {
    total?: number;
    up?: number;
    down?: number;
    admin_down?: number;
    other?: number;
    error_in_sum?: number | null;
    error_out_sum?: number | null;
    /** LAN-242: Ethernet ports only. Nights collected before it do not have them. */
    physical_total?: number | null;
    physical_up?: number | null;
  } | null;
  alarms?: {
    active_count?: number | null;
    max_severity?: string | null;
    trap_count?: number | null;
    log_count?: number | null;
    log_24h?: number | null;
    outcome?: string | null;
  } | null;
  ntp_synchronized?: boolean | null;
  ntp_status?: string | null;
  clock_unreliable?: boolean | null;
  backup: {
    collected?: boolean | null;
    bytes?: number | null;
    status?: string | null;
    label?: string | null;
    change_summary?: string | null;
    previous_date?: string | null;
  };
  stack?: { type?: string | null; members: number } | null;
  collect: { basic: CommandStats | null; standard: CommandStats | null };
}

export interface DaySummary {
  date: string;
  day_status: DisplayStatus;
  data_present: boolean;
  reports_present: boolean;
  has_analysis: boolean;
  exports: { daily_inspection_html: boolean; registration_xlsx: boolean };
  counts: Record<string, number | null>;
  status_counts: Record<string, number>;
  healthy_devices?: number;
  healthy_rate?: number;
  analysis_risk_level?: string;
}

export interface RunSummary {
  profile?: string;
  mode?: string;
  order?: string;
  collection_date?: string;
  started_at?: string;
  finished_at?: string;
  fail_fast?: boolean;
  eligible_count?: number;
  attempted_count?: number;
  succeeded_count?: number;
  failed_count?: number;
  skipped_count?: number;
  not_attempted_count?: number;
  success?: boolean;
  duration_s?: number | null;
  devices: { device_id: string; hostname?: string; vendor?: string; management_ip?: string; status?: string; message?: string }[];
}

/** LAN-223: one entry of config/holds/risk-holds.yaml with its state on the selected day. */
export interface RiskHold {
  device_id: string;
  code: string;
  reason: string;
  note: string;
  since: string;
  until: string;
  by: string;
  state: "active" | "expired" | "ended";
  /** Last 30 days, oldest first: on the report / not / unknown. */
  history: (boolean | null)[];
}

export interface FleetPayload {
  holds?: { items: RiskHold[]; errors: string[]; unread?: boolean };
  date: string;
  day: DaySummary;
  analysis: AnalysisView | null;
  runs: { basic: RunSummary | null; standard: RunSummary | null };
  devices: DeviceCard[];
}

export interface CommandRow {
  name?: string;
  command?: string;
  ok?: boolean;
  required?: boolean;
  bytes?: number;
  nonblank?: boolean;
  error?: string | null;
}

export interface MetaDetail {
  profile?: string;
  collection_date?: string;
  started_at?: string;
  finished_at?: string;
  success?: boolean;
  error?: string | null;
  duration_s?: number | null;
  commands: CommandRow[];
}

export interface PowerItem {
  chassis?: number | null;
  id?: string;
  online?: string | null;
  mode?: string | null;
  state?: string | null;
  role?: string | null;
}

export interface FanItem {
  chassis?: number | null;
  id?: string;
  online?: string | null;
  speed?: string | number | null;
  mode?: string | null;
  state?: string | null;
}

export interface TempItem {
  chassis?: number | null;
  slot?: number | string | null;
  sensor?: string;
  status?: string;
  current_c?: number | null;
  lower_c?: number | null;
  upper_c?: number | null;
}

export interface MemorySlot {
  total_kb?: number;
  used_kb?: number;
  free_kb?: number;
  free_ratio_percent?: number;
  using_percent?: number;
  raw?: string;
}

export interface DevicePayload {
  date: string;
  card: DeviceCard;
  inventory: Record<string, unknown> | null;
  day_item: Record<string, unknown>;
  identity: Record<string, unknown> | null;
  clock: { device_time?: string; timezone?: string; ntp_synchronized?: boolean | null; ntp_detail?: string; inputs?: Record<string, string[]> } | null;
  resources: {
    cpu?: { system_cpu_usage_percent?: number; details?: unknown[]; raw_summary?: string };
    memory?: { memory_using_percent?: number; total?: string; used?: string; free?: string; raw_summary?: string; slots?: MemorySlot[] };
  } | null;
  stack: { stack_type?: string | null; members?: Record<string, unknown>[]; raw_source?: string | null } | null;
  environment: {
    power?: { present?: number; supplying?: number; count?: number; items?: PowerItem[]; source?: string };
    fans?: { present?: number; count?: number; items?: FanItem[]; source?: string };
    temperature?: { source?: string; count?: number; abnormal?: number; max_c?: number; items?: TempItem[] };
    inputs?: Record<string, string[]>;
  } | null;
  interfaces: { totals: DeviceCard["interfaces"]; sample: { name?: string; state?: string; line?: string }[] } | null;
  alarms: {
    active_count?: number | null;
    max_severity?: string | null;
    active_sample: string[];
    trap_count?: number | null;
    log_count?: number | null;
    recent_log_count?: number | null;
    recent_log_last_24h_count?: number | null;
    time_filter?: string | null;
    outcome?: string | null;
    events: string[];
    inputs?: Record<string, string[]>;
  } | null;
  config_backup: { collected?: boolean | null; bytes?: number | null } | null;
  commands: { basic: MetaDetail | null; standard: MetaDetail | null };
  analysis: {
    present: boolean;
    generated_at?: string;
    inspected?: Record<string, unknown> | null;
    risks?: RiskRow[];
    alarm_lines?: RiskRow[];
    parse_warnings?: ParseWarning[];
    trend?: {
      available?: boolean;
      previous_date?: string;
      new: RiskRow[];
      continuing: RiskRow[];
      resolved: RiskRow[];
      unconfirmed?: RiskRow[];
      resources?: ResourceTrend | null;
    };
    recommendations?: string[];
    cpu_rank?: number | null;
    memory_rank?: number | null;
  };
}

export interface TrendPoint {
  date: string;
  present: boolean;
  cpu: number | null;
  memory: number | null;
  temp_max: number | null;
  if_up: number | null;
  if_down: number | null;
  if_total: number | null;
  alarms_active: number | null;
  logs_24h: number | null;
  backup_bytes: number | null;
  status?: string | null;
  risk_level?: string | null;
  device_score?: number | null;
}

export interface DeviceTrendPayload {
  device_id: string;
  end: string;
  points: TrendPoint[];
  /** LAN-283/284/285: deterministic Auxiliary Insights (never changes P0–P3). */
  insights?: DeviceInsights;
}

export type InsightSignalStrength = "info" | "attention";

export interface HealthTrendWindow {
  metric: string;
  unit: string;
  slope_unit: string;
  window_days: number;
  window_start: string;
  window_end: string;
  valid_days: number;
  missing_days: number;
  min_required_days: number;
  latest: number | null;
  latest_date: string | null;
  status: "evaluated" | "insufficient_history";
  insight_type: "sustained_drift_up" | "sustained_drift_down" | "spike_only" | "stable" | "insufficient_history" | string;
  signal_strength: InsightSignalStrength;
  median: number | null;
  mad: number | null;
  theil_sen_slope: number | null;
  estimated_change: number | null;
  kendall_tau: number | null;
  spike_days: number;
  spike_dates: string[];
}

export interface HealthTrendMetric {
  metric: string;
  unit: string;
  concern_direction: "up" | "down";
  windows: Record<string, HealthTrendWindow>;
}

export interface RiskRecurrenceItem {
  device_id: string;
  code: string;
  port: string;
  window_days: number;
  window_start: string;
  window_end: string;
  active_days: number;
  episodes_30d: number;
  episodes_in_window: number;
  streak_days: number;
  streak_span_days: number;
  unverified_gap_days: number;
  is_flapping: boolean;
  flapping_rule: string;
  current_state: "active" | "resolved" | "unconfirmed" | string;
  latest_severity: string | null;
  first_active_date: string | null;
  last_active_date: string | null;
  insight_type: "risk_flapping" | "risk_recurrent" | "risk_persistent" | "risk_single_episode" | string;
  signal_strength: InsightSignalStrength;
}

export interface RiskRecurrencePayload {
  window_days: number;
  window_start: string;
  window_end: string;
  total_risks: number;
  flapping_count: number;
  flapping_rule: string;
  items: RiskRecurrenceItem[];
}

export interface PortNewlyDownItem {
  port: string;
  date: string;
  prev_day: string | null;
  prev_state: string;
  curr_state: string;
  is_physical: boolean;
  partial_port_capture: boolean;
  insight_type: string;
  signal_strength: InsightSignalStrength;
}

export interface PortFlappingItem {
  port: string;
  transition_count: number;
  up_to_down_count: number;
  down_to_up_count: number;
  first_transition_date: string;
  last_transition_date: string;
  latest_state: string;
  has_partial_capture: boolean;
  flapping_rule: string;
  insight_type: string;
  signal_strength: InsightSignalStrength;
}

export interface PortErrorGrowthItem {
  port: string;
  growth_days: number;
  total_delta_in_errors: number;
  total_delta_out_errors: number;
  latest_in_errors: number | null;
  latest_out_errors: number | null;
  first_growth_date: string;
  last_growth_date: string;
  counter_reset_count: number;
  has_partial_capture: boolean;
  insight_type: string;
  signal_strength: InsightSignalStrength;
}

export interface PortTimelineItem {
  device_id: string;
  port: string;
  date: string;
  prev_day: string | null;
  transition_type: string;
  is_physical: boolean;
  prev_state: string | null;
  curr_state: string | null;
  partial_port_capture: boolean;
  delta_in_errors: number | null;
  delta_out_errors: number | null;
  counter_reset: boolean;
  insight_type: string;
  signal_strength: InsightSignalStrength;
}

export interface PortInsightsPayload {
  device_id: string;
  window_days: number;
  window_start: string;
  window_end: string;
  valid_basic_days: number | null;
  latest_valid_day: string | null;
  partial_capture_days: number;
  flapping_rule: string;
  newly_down_ports: {
    status: "evaluated" | "insufficient_data" | string;
    reason: string | null;
    as_of_date: string | null;
    count: number;
    insight_type: string;
    signal_strength: InsightSignalStrength;
    items: PortNewlyDownItem[];
  };
  flapping_ports: {
    status: "evaluated" | "insufficient_data" | string;
    reason: string | null;
    flapping_rule: string;
    count: number;
    insight_type: string;
    signal_strength: InsightSignalStrength;
    items: PortFlappingItem[];
  };
  error_growing_ports: {
    status: "evaluated" | "insufficient_data" | "counter_unavailable" | string;
    reason: string | null;
    count: number;
    counter_reset_events: number;
    insight_type: string;
    signal_strength: InsightSignalStrength;
    items: PortErrorGrowthItem[];
  };
  timeline: PortTimelineItem[];
}

export interface ConfigChangeEvent {
  change_date: string;
  domains: string[];
  observation_end: string;
  window_complete: boolean;
  prior_day_confirmed: boolean;
  evaluation_status: "evaluated" | "insufficient_history" | string;
  reason: string | null;
  unconfirmed_days_in_window: number;
  matched_count: number;
}

export interface ConfigCorrelationItem {
  change_date: string;
  domains: string[];
  risk_code: string;
  port: string;
  severity: string | null;
  onset_date: string;
  prior_absent_date: string;
  lag_days: number;
  relation_type: string;
  observation_window_days: number;
  observation_end: string;
  window_complete: boolean;
  insight_type: string;
  signal_strength: InsightSignalStrength;
  disclaimer: string;
}

export interface ConfigCorrelationsPayload {
  window_days: number;
  window_start: string;
  window_end: string;
  observation_window_days: number;
  relation_type: string;
  comparable_backup_days: number;
  change_days: number;
  status: "evaluated" | "insufficient_history" | string;
  reason: string | null;
  evaluated_change_days: number;
  unconfirmed_change_days: number;
  correlation_count: number;
  insight_type: "temporal_overlap" | "no_temporal_overlap" | "no_config_change" | "insufficient_history" | string;
  signal_strength: InsightSignalStrength;
  disclaimer: string;
  change_events: ConfigChangeEvent[];
  items: ConfigCorrelationItem[];
}

export interface DeviceInsights {
  kind: "auxiliary_insights" | string;
  disclaimer: string;
  source?: { engine?: string };
  windows?: Record<string, { days: number; start: string; end: string }>;
  health_trends: Record<string, HealthTrendMetric>;
  risk_recurrence: RiskRecurrencePayload;
  ports: PortInsightsPayload;
  config_correlations: ConfigCorrelationsPayload;
}

// GET /api/quality?date=YYYY-MM-DD (LAN-282 / LAN-288)
export type QualityProfileKey = "basic" | "standard";
export type QualityDimKey =
  | "collection_success"
  | "command_success"
  | "output_completeness"
  | "parse_success"
  | "field_coverage"
  | "unknown_content"
  | "capability_coverage";

export interface QualityDimension {
  status: "evaluated" | "not_evaluated" | string;
  numerator: number;
  denominator: number;
  rate: number | null;
  excluded_count?: number;
  excluded_reasons?: Record<string, number>;
  not_evaluated_reason?: string | null;
  raw_expired_count?: number;
  ok_count?: number;
  field_missing_count?: number;
  parse_partial_count?: number;
  parse_failed_count?: number;
  not_evaluated_count?: number;
  partial_sections?: string[];
  failed_sections?: string[];
  missing_fields?: string[];
  inventory_fallback_fields?: string[];
  command_fallback_fields?: string[];
  candidate_line_count?: number;
  unknown_line_count?: number;
  unknown_line_rate?: number | null;
  unknown_tokens?: string[];
  unknown_tokens_by_section?: Record<string, string[]>;
  uncovered_sections?: string[];
}

export interface QualityProfileBlock {
  device_count: number;
  dimensions: Record<QualityDimKey, QualityDimension>;
}

export interface QualityGroupRow {
  profile: QualityProfileKey;
  vendor: string;
  model: string;
  software_version: string;
  device_count: number;
  dimensions: Record<QualityDimKey, QualityDimension>;
}

export interface QualityDeviceRow {
  device_id: string;
  profile: QualityProfileKey;
  vendor: string;
  model: string;
  software_version: string;
  device_type: string;
  dimensions: Record<QualityDimKey, QualityDimension>;
}

export interface QualityFreshness {
  quality_generated_at: string | null;
  analysis_generated_at: string | null;
  basic_finished_at: string | null;
  standard_finished_at: string | null;
  raw_present: boolean | null;
}

export interface QualityPayload {
  schema_version: number;
  date: string;
  available: boolean;
  reason: string | null;
  generated_at: string | null;
  source?: { engine?: string };
  freshness?: QualityFreshness;
  profiles: Record<QualityProfileKey, QualityProfileBlock> | null;
  groups: QualityGroupRow[];
  devices: QualityDeviceRow[];
}

/** LAN-253: GET /api/device/{id}/risks. */
export interface RiskNight {
  date: string;
  /** absent: collected and not on the report. The last three: nobody knows. */
  state: "present" | "absent" | "not_collected" | "not_evaluated" | "no_report";
  severity: string | null;
  /** The ports it was about that night, spelled one way. Empty for a risk that is not about a port. */
  ports: string[];
}

export interface RiskNightsPayload {
  end: string;
  device_id: string;
  risks: { code: string; nights: RiskNight[] }[];
}

export interface TimelinePoint {
  date: string;
  data_present: boolean;
  reports_present: boolean;
  has_analysis: boolean;
  healthy_devices?: number | null;
  healthy_rate?: number | null;
  risk_level?: string;
  inspected?: number | null;
  counts?: Record<string, number>;
  severity?: Record<string, number | null>;
  risk_rows?: number;
  alarm_lines?: number;
  trend_counts?: Record<string, number>;
  /** New since the night before, one per device and problem like the risk rows; null without a report to compare with. */
  new_risks?: number | null;
  runs?: Record<string, { succeeded?: number | null; failed?: number | null; duration_s?: number | null }>;
}

export interface MatrixCell {
  date: string;
  status: string;
  parse_warning: boolean;
  risk_level?: string;
  device_score?: number;
}

export interface TimelinePayload {
  end: string;
  series: TimelinePoint[];
  matrix: {
    end: string;
    days: string[];
    devices: { device_id: string; hostname?: string; vendor?: string; role?: string; site?: string; cells: MatrixCell[]; seen_before?: boolean }[];
  };
}

// GET /api/backups?month=YYYY-MM (LAN-170)
export type BackupStatus = "changed" | "unchanged" | "first" | "missing" | "none";

export interface BackupCell {
  date: string;
  present: boolean;
  bytes: number | null;
  status: BackupStatus;
  basis: "analysis" | "bytes" | null;
  previous_date: string | null;
  delta_bytes: number | null;
  change_summary: string | null;
  downloadable: boolean;
}

export interface BackupDevice {
  device_id: string;
  hostname: string | null;
  management_ip: string | null;
  vendor: string | null;
  model: string | null;
  device_type: string | null;
  role: string | null;
  site: string | null;
  enabled: boolean;
  month_changes: number;
  last_change: string | null;
  days: BackupCell[];
}

export interface BackupsPayload {
  month: string;
  today: string;
  days_in_month: number;
  dates: string[];
  dataset: Dataset;
  summary: {
    device_total: number;
    changed_devices: number;
    changed_events: number;
    missing_events: number;
  };
  devices: BackupDevice[];
}

// GET /api/backups/diff?device=<id>&date=YYYY-MM-DD (LAN-189). Redacted on the server.
export interface BackupDiffLine {
  op: " " | "+" | "-";
  text: string;
  old_no: number | null;
  new_no: number | null;
}

export interface BackupDiffHunk {
  old_start: number | null;
  new_start: number | null;
  lines: BackupDiffLine[];
}

export interface BackupDiff {
  added: number;
  removed: number;
  hunks: BackupDiffHunk[];
  shown_lines: number;
  total_lines: number;
  truncated: boolean;
  redacted_lines: number;
}

export interface BackupDiffPayload {
  device_id: string;
  date: string;
  previous_date: string | null;
  dataset: Dataset;
  status: "changed" | "unchanged" | "first" | "missing";
  diff: BackupDiff | null;
}

/** LAN-110: /api/pipeline, tonight's four wrapper stages (read-only, per request). */
export type PipelineStageState =
  | "complete"
  | "pending"
  | "running"
  | "skipped"
  | "failed"
  | "blocked"
  | "missing"
  | "ambiguous"
  | "waiting";

export interface PipelineStage {
  stage: "basic" | "standard" | "report" | "registration";
  due: string;
  state: PipelineStageState;
  reason: string;
  started_at: string | null;
  finished_at: string | null;
  exit_code: number | null;
  skip_count: number;
  last_skip_at: string | null;
  /** LAN-186: seconds the last run waited for the pipeline lock; null when it did not wait. */
  lock_wait_s: number | null;
  /** LAN-186: when the current lock wait began (state "waiting" only). */
  wait_started_at: string | null;
}

export interface PipelinePayload {
  day: string;
  now: string;
  runbook: string;
  total: number;
  available: boolean;
  reason: "demo_root" | "no_logs" | "logs_unreadable" | null;
  level: "ok" | "pending" | "alert" | "unavailable";
  complete_count: number | null;
  stages: PipelineStage[];
  /** LAN-196: "sequential" when run_nightly.ps1 ran today or yesterday; null when unavailable. Older servers omit it. */
  mode?: "sequential" | "fixed" | null;
  /** LAN-196: today's sequential run, if any. */
  nightly?: { started_at: string; ended_at: string | null; open: boolean } | null;
}

/** LAN-192: model side-commentary, read from files the model task wrote. Plain text only. */
export type AssistState = "none" | "queued" | "done" | "failed" | "expired";

export interface AssistBriefing {
  state: AssistState;
  last_error: string | null;
  summary?: string;
  focus?: { device_id: string; hostname: string; note: string }[];
  commands?: { device_id: string; hostname: string; command: string }[];
  model?: string | null;
  finished_at?: string | null;
  prompt_version?: string | null;
}

/** LAN-193: log triage suggestions. Examples are the program's own log lines, not model text. */
export interface AssistLogGroup {
  label: string;
  keywords: string[];
  why: string | null;
  devices: string[];
  examples: { device_id: string; hostname: string; count: number | null; text: string }[];
}

export interface AssistLogs {
  state: AssistState;
  last_error: string | null;
  summary?: string;
  groups?: AssistLogGroup[];
  line_total?: number | null;
  model?: string | null;
  finished_at?: string | null;
  prompt_version?: string | null;
}

/** LAN-195: config change explanation for one device and day (config level). */
export interface AssistConfigChange {
  state: AssistState;
  last_error: string | null;
  summary?: string;
  /** Sections are copied from the diff by the program, not written by the model. */
  changes?: { what: string; impact: string | null; sections: string[] }[];
  previous_date?: string | null;
  model?: string | null;
  finished_at?: string | null;
  prompt_version?: string | null;
}

/** LAN-195: why baseline hits matter (config level). Compliance itself is decided by the rules. */
export interface AssistBaseline {
  state: AssistState;
  last_error: string | null;
  summary?: string;
  rules?: { rule_id: string; title: string | null; explanation: string }[];
  model?: string | null;
  finished_at?: string | null;
  prompt_version?: string | null;
}

/**
 * LAN-199: fault guidance card for one risk row (summary level). Causes and steps are
 * model text shown as plain text; commands passed the read-only check. ``from_day`` is
 * the day the card was made: an unchanged risk keeps its first card.
 */
export interface AssistFaultGuide {
  state: AssistState;
  last_error: string | null;
  from_day: string;
  causes?: string[];
  steps?: string[];
  commands?: { device_id: string; hostname: string; command: string }[];
  model?: string | null;
  finished_at?: string | null;
  prompt_version?: string | null;
}

export interface AssistPayload {
  day: string;
  label: string;
  /** False when the model task never ran on this data root (no assist/status.json). */
  configured: boolean;
  briefing: AssistBriefing;
  logs?: AssistLogs;
  /** By device id; only devices that had a config change item that day. */
  config_changes?: Record<string, AssistConfigChange>;
  baseline?: AssistBaseline;
  /** LAN-199: by ``<device_id>::<code>`` of the day's risk rows; only risks that were queued. */
  fault_guides?: Record<string, AssistFaultGuide>;
}

// GET /api/backups/baseline?date=YYYY-MM-DD (LAN-194). Deterministic rules on the newest
// stored backup per device; lines redacted on the server. Display only: not in P0–P3.
export interface BaselineRule {
  id: string;
  title: string;
  category: string;
  why: string;
  vendors: string[];
}

export interface BaselineHit {
  rule_id: string;
  title: string;
  category: string;
  line_nos: number[];
  lines: string[];
}

export interface BaselineDevice {
  device_id: string;
  hostname: string;
  management_ip: string;
  vendor: string;
  status: "checked" | "no_backup" | "not_covered";
  backup_date: string | null;
  hits: BaselineHit[];
}

export interface BaselinePayload {
  date: string;
  dataset: Dataset;
  rules: BaselineRule[];
  devices: BaselineDevice[];
  summary: { checked: number; with_hits: number; hits: number; no_backup: number; not_covered: number };
  error: string | null;
}
