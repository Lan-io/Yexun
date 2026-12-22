import type { TimelinePayload } from "../api/types";
import { buildTrend } from "./model";

const FLOORS = 20;
const PANES = 5;

/** Fourteen nights as fourteen towers with a hundred windows: a lit one is a hundredth of the devices. */
export function TrendScene({ timeline, date }: { timeline: TimelinePayload; date: string }) {
  const t = buildTrend(timeline, date);
  const rate = (v: number | null) => (v === null ? "—" : `${v}%`);
  return (
    <div className="wall-trend">
      <dl className="wall-rates">
        <div>
          <dt>今夜健康设备率</dt>
          <dd>{rate(t.now)}</dd>
        </div>
        <div>
          <dt>14 夜平均</dt>
          <dd>{rate(t.mean)}</dd>
        </div>
        <div>
          <dt>14 夜最低</dt>
          <dd>{rate(t.low)}</dd>
        </div>
        <div>
          <dt>有 P0 的夜</dt>
          <dd>{t.p0}</dd>
        </div>
      </dl>
      <ol className="wall-nights">
        {t.nights.map((n) => (
          <li key={n.date} data-current={n.current || undefined}>
            <b>{n.open === null ? "" : n.open}</b>
            <Tower rate={n.rate} />
            <span>{n.short}</span>
          </li>
        ))}
      </ol>
      <p className="wall-key">
        <span>一扇窗是百分之一的设备，亮着的是健康设备</span>
        <span>楼顶的数字是要处理的台数</span>
      </p>
    </div>
  );
}

function Tower({ rate }: { rate: number | null }) {
  const [w, h, up] = [14, 14, 21];
  const height = FLOORS * up + 9;
  if (rate === null)
    return (
      <svg width="98" height={height} aria-label="没有简报">
        <rect className="wall-tower-none" x="1" y="1" width="96" height={height - 1} />
      </svg>
    );
  const at = (k: number) => `M${8 + (k % PANES) * 17} ${height - (Math.floor(k / PANES) + 1) * up}h${w}v${h}h-${w}z`;
  const lit = Array.from({ length: Math.round(rate) }, (_, k) => at(k)).join("");
  const dark = Array.from({ length: 100 - Math.round(rate) }, (_, k) => at(k + Math.round(rate))).join("");
  return (
    <svg width="98" height={height} role="img" aria-label={`健康设备率 ${rate}%`}>
      <rect className="wall-tower" width="98" height={height} />
      <path className="wall-pane-dark" d={dark} />
      <path className="wall-pane" d={lit} />
    </svg>
  );
}
