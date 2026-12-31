import { useMemo, useState } from "react";
import { Link } from "react-router";
import type { DeviceInsights } from "../../api/types";
import { codeLabel } from "../../lib/status";
import { monthDay } from "../lib/dates";
import {
  configCorrelationsForCode,
  domainLabel,
  formatDisclaimer,
  formatTrendSummary,
  HEALTH_METRIC_ORDER,
  insightReasonLabel,
  insightTypeLabel,
  isPortRelatedRisk,
  metricLabel,
  riskRecurrenceForCode,
  signalLabel,
  signalTone,
  transitionLabel,
} from "../lib/insights";
import { riskDetailPath } from "../lib/loop";
import { Loading, Missing } from "./Notes";
import { useNext } from "../state";

/**
 * LAN-288: M8.2 Auxiliary Insights panel for the Device page.
 * Consumes GET /api/device/<id>/trend.insights without rewriting backend logic,
 * without introducing orange (--lamp), and without faking trends on insufficient_history.
 */
export function DeviceInsightsPanel({
  deviceId,
  insights,
  loading,
  error,
  onRetry,
}: {
  deviceId: string;
  insights: DeviceInsights | null | undefined;
  loading: boolean;
  error: Error | null;
  onRetry: () => void;
}) {
  const { link } = useNext();
  const [windowKey, setWindowKey] = useState<"30d" | "90d">("30d");
  const [showAllTimeline, setShowAllTimeline] = useState(false);

  const metrics = useMemo(() => {
    if (!insights?.health_trends) return [];
    return HEALTH_METRIC_ORDER.map((key) => insights.health_trends[key]).filter(Boolean);
  }, [insights]);

  if (error) {
    return (
      <section className="pane ins-pane" aria-label="趋势与历史参考">
        <Missing what="趋势与历史参考" error={error} onRetry={onRetry} />
      </section>
    );
  }
  if (loading && !insights) {
    return (
      <section className="pane ins-pane" aria-label="趋势与历史参考">
        <Loading what="趋势与历史参考" />
      </section>
    );
  }
  if (!insights) {
    return (
      <section className="pane ins-pane" aria-label="趋势与历史参考">
        <header className="ins-head">
          <h2>趋势与历史参考</h2>
          <span className="ins-pill" data-signal="info">
            insufficient_history
          </span>
        </header>
        <p className="quiet">暂无该设备的历史参考数据，不生成趋势或关联判断。</p>
      </section>
    );
  }

  const recurrence = insights.risk_recurrence;
  const ports = insights.ports;
  const corr = insights.config_correlations;
  const timeline = ports?.timeline ?? [];
  const shownTimeline = showAllTimeline ? timeline : timeline.slice(-6).reverse();

  return (
    <section className="pane ins-pane" aria-label="趋势与历史参考">
      <header className="ins-head">
        <div>
          <h2>趋势与历史参考</h2>
          <p className="quiet">仅作趋势与历史参考，不改变正式 P0–P3 风险等级、健康设备率或设备分。</p>
        </div>
        <div className="segments" role="group" aria-label="健康趋势时间窗口">
          <button type="button" aria-pressed={windowKey === "30d"} onClick={() => setWindowKey("30d")}>
            近 30 天
          </button>
          <button type="button" aria-pressed={windowKey === "90d"} onClick={() => setWindowKey("90d")}>
            近 90 天
          </button>
        </div>
      </header>

      <div className="ins-grid">
        {/* 1. Health trends */}
        <div className="ins-block" aria-label="设备健康趋势">
          <h3>设备健康趋势 ({windowKey === "30d" ? "30 天" : "90 天"})</h3>
          {metrics.length > 0 ? (
            <ul className="ins-list">
              {metrics.map((metric) => {
                const win = metric.windows?.[windowKey];
                const tone = signalTone(win?.signal_strength);
                return (
                  <li key={metric.metric} className="ins-row" data-signal={tone}>
                    <div className="ins-row-top">
                      <b>{metricLabel(metric.metric)}</b>
                      <span className="ins-pill" data-signal={tone}>
                        {signalLabel(tone)} · {insightTypeLabel(win?.insight_type)}
                      </span>
                    </div>
                    <p className="ins-row-meta">{formatTrendSummary(win)}</p>
                  </li>
                );
              })}
            </ul>
          ) : (
            <p className="quiet">暂无健康趋势样本 (insufficient_history)。</p>
          )}
        </div>

        {/* 2. Risk recurrence & flapping */}
        <div className="ins-block" aria-label="风险持续与复发">
          <div className="ins-block-head">
            <h3>风险持续与复发 (近 {recurrence?.window_days ?? 30} 天)</h3>
            {recurrence && recurrence.flapping_count > 0 && (
              <span className="ins-pill" data-signal="attention">
                关注 · 闪断 {recurrence.flapping_count} 项
              </span>
            )}
          </div>
          {recurrence && recurrence.items.length > 0 ? (
            <ul className="ins-list">
              {recurrence.items.map((item) => {
                const tone = signalTone(item.signal_strength);
                return (
                  <li key={`${item.code}:${item.port}`} className="ins-row" data-signal={tone}>
                    <div className="ins-row-top">
                      <Link to={link(riskDetailPath(deviceId, item.code))}>
                        <b>{codeLabel(item.code)}</b>
                        {item.port ? <span className="mono"> {item.port}</span> : null}
                      </Link>
                      <span className="ins-pill" data-signal={tone}>
                        {signalLabel(tone)} · {insightTypeLabel(item.insight_type)}
                      </span>
                    </div>
                    <p className="ins-row-meta">
                      活跃 {item.active_days} 天 · 发作 {item.episodes_30d} 次 · 当前连续 {item.streak_days} 天
                      {item.unverified_gap_days > 0 ? ` · 未确认间断 ${item.unverified_gap_days} 天` : ""}
                    </p>
                  </li>
                );
              })}
            </ul>
          ) : (
            <p className="quiet">近 {recurrence?.window_days ?? 30} 天无风险复发或闪断记录。</p>
          )}
        </div>

        {/* 3. Port state transitions & error growth */}
        <div className="ins-block" aria-label="端口变化与错包增长">
          <div className="ins-block-head">
            <h3>端口变化与错包增长 (近 {ports?.window_days ?? 30} 天)</h3>
            {ports && ports.partial_capture_days > 0 && (
              <span className="ins-pill" data-signal="info">
                含 {ports.partial_capture_days} 天部分采集 (仅比交集)
              </span>
            )}
          </div>
          {ports ? (
            <div className="ins-sublist">
              <PortSubLine
                title="最新新增 Down 物理口"
                status={ports.newly_down_ports.status}
                reason={ports.newly_down_ports.reason}
                signal={ports.newly_down_ports.signal_strength}
                count={ports.newly_down_ports.count}
                emptyText="无新增物理口 Down"
                detail={ports.newly_down_ports.items
                  .map((row) => `${row.port} (${monthDay(row.date)})`)
                  .join("、")}
              />
              <PortSubLine
                title="频繁闪断端口"
                status={ports.flapping_ports.status}
                reason={ports.flapping_ports.reason}
                signal={ports.flapping_ports.signal_strength}
                count={ports.flapping_ports.count}
                emptyText={`无闪断端口 (规则 ${ports.flapping_ports.flapping_rule})`}
                detail={ports.flapping_ports.items
                  .map((row) => `${row.port} (${row.transition_count} 次)`)
                  .join("、")}
              />
              <PortSubLine
                title="单口错包增长"
                status={ports.error_growing_ports.status}
                reason={ports.error_growing_ports.reason}
                signal={ports.error_growing_ports.signal_strength}
                count={ports.error_growing_ports.count}
                emptyText="无物理口错包增长"
                detail={ports.error_growing_ports.items
                  .map(
                    (row) =>
                      `${row.port} (+in ${row.total_delta_in_errors} / +out ${row.total_delta_out_errors}，${row.growth_days} 天)`,
                  )
                  .join("、")}
              />
              {timeline.length > 0 && (
                <div className="ins-timeline">
                  <p className="ins-row-meta">近期端口变化事件 (共 {timeline.length} 条)</p>
                  <ul>
                    {shownTimeline.map((ev, idx) => (
                      <li key={`${ev.date}:${ev.port}:${ev.transition_type}:${idx}`}>
                        <span className="mono">{monthDay(ev.date)}</span>
                        <span className="mono">{ev.port}</span>
                        <span>{transitionLabel(ev.transition_type)}</span>
                        {ev.delta_in_errors || ev.delta_out_errors ? (
                          <span className="mono quiet">
                            +{ev.delta_in_errors ?? 0}/+{ev.delta_out_errors ?? 0}
                          </span>
                        ) : null}
                      </li>
                    ))}
                  </ul>
                  {timeline.length > 6 && (
                    <button
                      type="button"
                      className="btn small"
                      onClick={() => setShowAllTimeline((prev) => !prev)}
                    >
                      {showAllTimeline ? "收起事件" : `显示全部 ${timeline.length} 条`}
                    </button>
                  )}
                </div>
              )}
            </div>
          ) : (
            <p className="quiet">暂无端口历史数据 (insufficient_data)。</p>
          )}
        </div>

        {/* 4. Config change domains & 3-day temporal correlation */}
        <div className="ins-block" aria-label="配置变更范围与风险时间关联">
          <div className="ins-block-head">
            <h3>配置变更与风险时间关联 (T..T+{corr?.observation_window_days ?? 3})</h3>
            {corr && (
              <span className="ins-pill" data-signal={signalTone(corr.signal_strength)}>
                {signalLabel(corr.signal_strength)} · {insightTypeLabel(corr.insight_type)}
              </span>
            )}
          </div>
          {corr ? (
            <div className="ins-sublist">
              {corr.status === "insufficient_history" ? (
                <p className="quiet">
                  历史样本偏少 (insufficient_history)：{insightReasonLabel(corr.reason) || corr.reason || "观察窗不完整"}。
                </p>
              ) : corr.items.length > 0 ? (
                <ul className="ins-list">
                  {corr.items.map((item, idx) => (
                    <li
                      key={`${item.change_date}:${item.risk_code}:${item.port}:${idx}`}
                      className="ins-row"
                      data-signal={signalTone(item.signal_strength)}
                    >
                      <div className="ins-row-top">
                        <b>
                          {monthDay(item.change_date)} 变更 -&gt; {monthDay(item.onset_date)} 新增{" "}
                          {codeLabel(item.risk_code)}
                          {item.port ? ` (${item.port})` : ""}
                        </b>
                        <span className="mono quiet">+{item.lag_days} 天</span>
                      </div>
                      <p className="ins-row-meta">
                        变更范围：{item.domains.map(domainLabel).join("、")}
                        {!item.window_complete ? " · T+3 观察窗尚未结束" : ""}
                      </p>
                    </li>
                  ))}
                </ul>
              ) : (
                <p className="quiet">
                  {corr.change_days === 0
                    ? `近 ${corr.window_days} 天可比备份 ${corr.comparable_backup_days} 天，未发现配置变更。`
                    : `近 ${corr.window_days} 天共 ${corr.change_days} 天有配置变更，T..T+${corr.observation_window_days} 内无新增风险时间窗重叠。`}
                </p>
              )}

              {corr.change_events.length > 0 && (
                <ul className="ins-events" aria-label="配置变更范围记录">
                  {corr.change_events.slice(-5).map((ev) => (
                    <li key={ev.change_date}>
                      <span className="mono">{monthDay(ev.change_date)}</span>
                      <span>{ev.domains.map(domainLabel).join("、")}</span>
                      {ev.evaluation_status === "insufficient_history" && (
                        <span className="quiet">({insightReasonLabel(ev.reason) || "观察窗未完整"})</span>
                      )}
                    </li>
                  ))}
                </ul>
              )}
              <p className="ins-disclaimer">{formatDisclaimer(corr.disclaimer)}</p>
            </div>
          ) : (
            <p className="quiet">暂无配置变更关联数据 (insufficient_history)。</p>
          )}
        </div>
      </div>
    </section>
  );
}

function PortSubLine({
  title,
  status,
  reason,
  signal,
  count,
  emptyText,
  detail,
}: {
  title: string;
  status: string;
  reason: string | null;
  signal: string;
  count: number;
  emptyText: string;
  detail: string;
}) {
  const tone = signalTone(signal);
  const unavailable = status === "insufficient_data" || status === "counter_unavailable";
  return (
    <div className="ins-row" data-signal={tone}>
      <div className="ins-row-top">
        <b>{title}</b>
        <span className="ins-pill" data-signal={tone}>
          {unavailable
            ? insightTypeLabel(status)
            : count > 0
              ? `${signalLabel(tone)} · ${count} 个`
              : "常规 · 0"}
        </span>
      </div>
      <p className="ins-row-meta">
        {unavailable
          ? `${insightReasonLabel(reason) || reason || status} (${status})`
          : count > 0
            ? detail
            : emptyText}
      </p>
    </div>
  );
}

/**
 * LAN-288: Compact M8.2 Auxiliary Insights panel for the Risks Detail page.
 * Focuses on the selected risk's recurrence/flapping, config temporal correlation,
 * and port-history context without modifying formal P0–P3 severity or Todo order.
 */
export function RiskInsightsPanel({
  deviceId,
  code,
  insights,
  loading,
  error,
  onRetry,
}: {
  deviceId: string;
  code: string;
  insights: DeviceInsights | null | undefined;
  loading: boolean;
  error: Error | null;
  onRetry: () => void;
}) {
  const { link } = useNext();
  const recurrenceItems = useMemo(() => riskRecurrenceForCode(insights, code), [insights, code]);
  const corrItems = useMemo(() => configCorrelationsForCode(insights, code), [insights, code]);

  if (error) {
    return (
      <section className="pane ins-pane" aria-label="风险历史与关联参考">
        <Missing what="风险历史与关联参考" error={error} onRetry={onRetry} />
      </section>
    );
  }
  if (loading && !insights) {
    return (
      <section className="pane ins-pane" aria-label="风险历史与关联参考">
        <Loading what="风险历史与关联参考" />
      </section>
    );
  }
  if (!insights) {
    return (
      <section className="pane ins-pane" aria-label="风险历史与关联参考">
        <header className="ins-head">
          <h2>风险历史与关联参考</h2>
          <span className="ins-pill" data-signal="info">
            insufficient_history
          </span>
        </header>
        <p className="quiet">暂无该设备的历史参考数据。</p>
      </section>
    );
  }

  const corr = insights.config_correlations;
  const ports = insights.ports;
  const showPorts =
    isPortRelatedRisk(code) ||
    (ports?.newly_down_ports.count ?? 0) > 0 ||
    (ports?.flapping_ports.count ?? 0) > 0 ||
    (ports?.error_growing_ports.count ?? 0) > 0;

  return (
    <section className="pane ins-pane" aria-label="风险历史与关联参考">
      <header className="ins-head">
        <div>
          <h2>风险历史与关联参考</h2>
          <p className="quiet">参考信号 (info / attention)，不改变正式 P0–P3 风险等级与排序。</p>
        </div>
        <Link className="btn small" to={link(`/deck/device/${encodeURIComponent(deviceId)}`)}>
          设备完整趋势
        </Link>
      </header>

      <div className="ins-risk-grid">
        <div className="ins-block">
          <h3>复发与闪断 (近 {insights.risk_recurrence?.window_days ?? 30} 天)</h3>
          {recurrenceItems.length > 0 ? (
            <ul className="ins-list">
              {recurrenceItems.map((item) => {
                const tone = signalTone(item.signal_strength);
                return (
                  <li key={`${item.code}:${item.port}`} className="ins-row" data-signal={tone}>
                    <div className="ins-row-top">
                      <b>{item.port ? `端口 ${item.port}` : codeLabel(item.code)}</b>
                      <span className="ins-pill" data-signal={tone}>
                        {signalLabel(tone)} · {insightTypeLabel(item.insight_type)}
                      </span>
                    </div>
                    <p className="ins-row-meta">
                      活跃 {item.active_days} 天 · 30 日发作 {item.episodes_30d} 次 · 当前连续 {item.streak_days} 天
                      {item.unverified_gap_days > 0 ? ` · 未确认间断 ${item.unverified_gap_days} 天` : ""}
                    </p>
                  </li>
                );
              })}
            </ul>
          ) : (
            <p className="quiet">近 30 天未检出该风险的复发或闪断记录。</p>
          )}
        </div>

        <div className="ins-block">
          <div className="ins-block-head">
            <h3>配置变更时间关联 (T..T+{corr?.observation_window_days ?? 3})</h3>
            {corr && (
              <span className="ins-pill" data-signal={signalTone(corrItems.length > 0 ? "attention" : "info")}>
                {corrItems.length > 0
                  ? `关注 · 命中 ${corrItems.length} 项`
                  : insightTypeLabel(corr.insight_type)}
              </span>
            )}
          </div>
          {corr ? (
            <>
              {corrItems.length > 0 ? (
                <ul className="ins-list">
                  {corrItems.map((item, idx) => (
                    <li key={`${item.change_date}:${item.onset_date}:${idx}`} className="ins-row" data-signal="attention">
                      <div className="ins-row-top">
                        <b>
                          {monthDay(item.change_date)} 变更 -&gt; {monthDay(item.onset_date)} 新增 (+{item.lag_days} 天)
                        </b>
                      </div>
                      <p className="ins-row-meta">变更范围：{item.domains.map(domainLabel).join("、")}</p>
                    </li>
                  ))}
                </ul>
              ) : corr.status === "insufficient_history" ? (
                <p className="quiet">
                  历史样本偏少 (insufficient_history)：{insightReasonLabel(corr.reason) || corr.reason}。
                </p>
              ) : (
                <p className="quiet">该风险在近 {corr.window_days} 天内未与设备配置变更出现 T..T+{corr.observation_window_days} 时间窗重叠。</p>
              )}
              <p className="ins-disclaimer">{formatDisclaimer(corr.disclaimer)}</p>
            </>
          ) : (
            <p className="quiet">暂无配置关联样本 (insufficient_history)。</p>
          )}
        </div>

        {showPorts && ports && (
          <div className="ins-block">
            <h3>关联端口历史 (近 {ports.window_days} 天)</h3>
            <div className="ins-sublist">
              <PortSubLine
                title="新增 Down"
                status={ports.newly_down_ports.status}
                reason={ports.newly_down_ports.reason}
                signal={ports.newly_down_ports.signal_strength}
                count={ports.newly_down_ports.count}
                emptyText="无新增物理口 Down"
                detail={ports.newly_down_ports.items.map((r) => r.port).join("、")}
              />
              <PortSubLine
                title="端口闪断"
                status={ports.flapping_ports.status}
                reason={ports.flapping_ports.reason}
                signal={ports.flapping_ports.signal_strength}
                count={ports.flapping_ports.count}
                emptyText="无端口闪断"
                detail={ports.flapping_ports.items.map((r) => `${r.port}(${r.transition_count}次)`).join("、")}
              />
              <PortSubLine
                title="错包增长"
                status={ports.error_growing_ports.status}
                reason={ports.error_growing_ports.reason}
                signal={ports.error_growing_ports.signal_strength}
                count={ports.error_growing_ports.count}
                emptyText="无错包增长"
                detail={ports.error_growing_ports.items
                  .map((r) => `${r.port}(+${r.total_delta_in_errors}/+${r.total_delta_out_errors})`)
                  .join("、")}
              />
            </div>
          </div>
        )}
      </div>
    </section>
  );
}
