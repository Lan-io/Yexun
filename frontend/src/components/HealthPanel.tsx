import { useMemo } from "react";
import type { DeviceCard, RiskRow, TimelinePoint } from "../api/types";
import { RATE_STEPS, cellRank, healthCalendar, healthGroups } from "../lib/health";
import type { HealthCell } from "../lib/health";
import { weekday } from "../lib/format";
import { STATUS_LABEL, codeLabel } from "../lib/status";
import { useTip } from "./charts/hooks";

const cellText = (c: HealthCell) => (c.severity ? `有 ${c.severity} 风险` : STATUS_LABEL[c.status]);

/* LAN-221: one cell per device; opens the device drawer. */
export function HealthCells({
  devices,
  risks,
  held,
  onInspect,
}: {
  devices: DeviceCard[];
  risks: RiskRow[];
  held: RiskRow[];
  onInspect: (id: string) => void;
}) {
  const tip = useTip();
  const groups = useMemo(() => healthGroups(devices, risks, held), [devices, risks, held]);
  const legend = new Map<string, { s: string; n: number }>();
  const ranked = groups.flatMap((g) => g.cells).sort((a, b) => cellRank(a) - cellRank(b));
  for (const c of ranked) {
    const key = c.severity ?? STATUS_LABEL[c.status];
    const row = legend.get(key) ?? { s: c.severity ?? c.status, n: 0 };
    legend.set(key, { ...row, n: row.n + 1 });
  }
  const problems = (id: string) =>
    risks.filter((r) => r.device_id === id && r.severity !== "P3").map((r) => `${r.severity} ${codeLabel(r.code)}`);
  return (
    <div className="hc">
      <span className="label">设备健康格 · 每格一台</span>
      {groups.map((g) => (
        <div key={g.key} className="hc-row" role="group" aria-label={g.label}>
          <span className="hc-k">{g.label}</span>
          <div className="hc-cells">
            {g.cells.map((c) => {
              const host = c.card.hostname ?? c.card.device_id;
              const text = `${host} · ${problems(c.card.device_id).join("、") || cellText(c)}${c.held ? " · 已挂起" : ""}`;
              return (
                <button
                  key={c.card.device_id}
                  type="button"
                  className="hc-cell"
                  data-s={c.severity ?? c.status}
                  data-held={c.held || undefined}
                  aria-label={text}
                  onClick={() => onInspect(c.card.device_id)}
                  onPointerMove={(e) => tip.show(e, text)}
                  onPointerLeave={tip.hide}
                >
                  {c.severity}
                </button>
              );
            })}
          </div>
        </div>
      ))}
      <div className="rg-legend hc-legend">
        {[...legend].map(([label, { s, n }]) => (
          <span key={label}>
            <i data-s={s} aria-hidden="true" />
            {label} <b className="num">{n}</b>
          </span>
        ))}
        {groups.some((g) => g.cells.some((c) => c.held)) && (
          <span>
            <i data-kind="held" aria-hidden="true" />
            已挂起
          </span>
        )}
      </div>
      {tip.node}
    </div>
  );
}

/* LAN-221: healthy-device rate, one cell per day; picks the day. */
export function HealthCalendar({
  series,
  date,
  onPick,
}: {
  series: TimelinePoint[];
  date: string;
  onPick: (d: string) => void;
}) {
  const tip = useTip();
  const cal = useMemo(() => healthCalendar(series), [series]);
  if (!cal.days.length) return null;
  return (
    <div className="hcal">
      <div className="hcal-hd">
        <span className="label">近 30 日 · 每格一天</span>
        {cal.min !== null && (
          <span>
            最低 <b className="num">{cal.min}%</b> · 平均 <b className="num">{cal.avg}%</b>
          </span>
        )}
      </div>
      <div className="hcal-grid" role="group" aria-label="近 30 日健康设备率">
        {["一", "二", "三", "四", "五", "六", "日"].map((w) => (
          <span key={w} className="hcal-w" aria-hidden="true">
            {w}
          </span>
        ))}
        {Array.from({ length: cal.lead }, (_, i) => (
          <span key={`lead-${i}`} aria-hidden="true" />
        ))}
        {cal.days.map((d) => {
          const value = d.rate === null ? (d.selectable ? "无拂晓简报" : "无数据") : `健康设备率 ${d.rate}%`;
          const text = `${d.date} ${weekday(d.date)} · ${value}`;
          return (
            <button
              key={d.date}
              type="button"
              className="hcal-d"
              data-step={d.step ?? undefined}
              aria-current={d.date === date ? "date" : undefined}
              aria-label={text}
              disabled={!d.selectable}
              onClick={() => onPick(d.date)}
              onPointerMove={(e) => tip.show(e, text)}
              onPointerLeave={tip.hide}
            >
              {d.day}
            </button>
          );
        })}
      </div>
      <div className="rg-legend hcal-legend">
        {RATE_STEPS.map((s) => (
          <span key={s.step}>
            <i data-step={s.step} aria-hidden="true" />
            {s.label}
          </span>
        ))}
      </div>
      {tip.node}
    </div>
  );
}
