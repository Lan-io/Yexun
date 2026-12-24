import { useMemo, useRef, type PointerEvent, type ReactNode } from "react";
import { changedCount, changeText, curveRange, lengthOf, openRound, roundText, type Bar, type Trend } from "../../lib/board";
import { monthDay } from "../../lib/dates";
import type { HistoryNight } from "../../lib/history";
import type { Overview } from "../../lib/overview";
import { Roll } from "../../parts/Roll";
import { Tip, useTip } from "../../parts/Tip";
import { useSize } from "../../parts/useSize";
import { useNightPick, type NightPick } from "./useNightPick";

const PAD = 14;

function Figure({ name, value, note, hot, children }: { name: string; value: ReactNode; note: ReactNode; hot?: boolean; children: ReactNode }) {
  return (
    <section className="pane figure" aria-label={name}>
      <header>
        <p>{name}</p>
        <strong className="num">{value}</strong>
        <p data-hot={hot || undefined}>{note}</p>
      </header>
      {children}
    </section>
  );
}

/** The four figures of the night; pointing at an earlier night puts its figures here. */
export function Figures({
  view,
  length,
  open,
  running,
  trend,
  nights,
  bars,
  names,
  pick,
  onDevice,
}: {
  view: Overview;
  length: ReturnType<typeof lengthOf>;
  /** The round that did not finish; empty when both did. */
  open: ReturnType<typeof openRound>;
  running: boolean;
  trend: Trend;
  /** Empty until the nights are here, and when they could not be read. */
  nights: HistoryNight[];
  /** Sessions of the night on screen. */
  bars: Bar[];
  /** Devices whose configuration changed on the night on screen. */
  names: string[];
  pick: NightPick;
  onDevice: (id: string) => void;
}) {
  const last = nights.length - 1;
  const past = pick.at !== null && pick.at !== last;
  const night = nights[pick.at ?? last];
  const before = past ? undefined : nights[last - 1];
  const day = past && night ? monthDay(night.date) : "";
  const quick = pick.at !== null;

  const rate = past ? night?.rate : view.rate;
  const collected = past ? night?.collected : { ok: view.collected, total: view.total };
  const changed = past ? changedCount(night) : view.changed;
  const seconds = past ? (night?.seconds ?? null) : length.seconds;
  const none = trend === "missing" ? "近 30 夜未取到" : "";
  const failed = view.rows.filter((row) => row.failed);
  const missed = view.total - view.collected - failed.length;
  const number = (value: number | null | undefined, unit: ReactNode) =>
    typeof value === "number" ? (
      <>
        <Roll value={value} quick={quick} />
        {unit}
      </>
    ) : (
      "—"
    );
  const whole = Math.round(seconds ?? 0);
  return (
    <>
      <Figure name="健康设备率" value={number(rate, "%")} note={day || changeText(rate, before?.rate, " 个百分点") || (rate === null ? "没有简报" : "")}>
        <Curve none={none} values={nights.map((item) => item.rate)} pick={pick} label={rangeText(nights.map((item) => item.rate), "%")} />
      </Figure>
      <Figure
        name="采集成功"
        value={
          collected ? (
            <>
              <Roll value={collected.ok} quick={quick} />
              <i>/{collected.total}</i>
            </>
          ) : (
            "—"
          )
        }
        hot={!past && failed.length > 0}
        note={
          day ||
          [failed.length === 1 ? `${failed[0].name} 失败` : failed.length ? `${failed.length} 台失败` : "", missed > 0 ? `${missed} 台${running ? "还没有采到" : "未采集"}` : ""].filter(Boolean).join("，") ||
          (view.total ? open || "全部成功" : "没有设备")
        }
      >
        <Sessions bars={bars} dim={past} onDevice={onDevice} />
      </Figure>
      <Figure name="配置有变化" value={number(changed, <small>台</small>)} note={day || (names.length ? (names.length > 2 ? [names[0], `等 ${names.length} 台`] : names).map((name) => <span key={name}>{name}</span>) : changed === null ? "没有比较" : "")}>
        <Blocks none={none} values={nights.map(changedCount)} pick={pick} />
      </Figure>
      <Figure
        name="巡检用时"
        value={
          seconds === null ? (
            "—"
          ) : (
            <>
              {whole >= 60 && (
                <>
                  <Roll value={Math.floor(whole / 60)} quick={quick} />
                  <small>分</small>
                </>
              )}
              {whole >= 60 ? String(whole % 60).padStart(2, "0") : whole}
              <small>秒</small>
            </>
          )
        }
        note={past ? [day, seconds === null ? "没有用时记录" : ""].filter(Boolean).join("，") : length.note || changeText(seconds, before?.seconds, " 秒")}
      >
        <Curve none={none} dashed values={nights.map((item) => item.seconds)} pick={pick} label={rangeText(nights.map((item) => item.seconds), " 秒")} />
      </Figure>
    </>
  );
}

function rangeText(values: (number | null)[], unit: string): string {
  const known = values.filter((value): value is number => value !== null).map(Math.round);
  return known.length ? `近 ${values.length} 夜，最低 ${Math.min(...known)}${unit}，最高 ${Math.max(...known)}${unit}` : "没有数据";
}

/** A value a night as a line over fine strokes. It breaks where a night has no value. */
function Curve({ values, none, dashed, pick, label }: { values: (number | null)[]; none: string; dashed?: boolean; pick: NightPick; label: string }) {
  const box = useRef<HTMLDivElement>(null);
  const [width, height] = useSize(box);
  const handlers = useNightPick(pick);
  const id = dashed ? "curve-b" : "curve-a";
  const { line, strokes, points } = useMemo(() => {
    const [low, high] = curveRange(values);
    const step = width / Math.max(1, values.length);
    const at = values.map((value, i) => (value === null ? null : ([(i + 0.5) * step, 10 + (1 - (value - low) / (high - low)) * (height - 16)] as const)));
    let path = "";
    let fine = "";
    at.forEach((point, i) => {
      if (!point) return;
      const [x, y] = point;
      const next = at[i + 1];
      const [first, final] = [!at[i - 1], !next];
      // The first and the last night reach the edge of the panel.
      path += `${first ? `M${(i ? x : 0).toFixed(1)} ${y.toFixed(1)}L` : "L"}${x.toFixed(1)} ${y.toFixed(1)}`;
      if (final) path += `L${(i === at.length - 1 ? width : x + 0.1).toFixed(1)} ${y.toFixed(1)}`;
      for (const part of [0, 0.5]) {
        const y2 = next ? y + (next[1] - y) * part : y;
        if (!part || next) fine += `M${(x + step * part).toFixed(1)} ${y2.toFixed(1)}V${height}`;
      }
    });
    return { line: path, strokes: fine, points: at };
  }, [values, width, height]);
  const point = pick.at === null ? null : points[pick.at];
  return (
    <div className="figure-plot" ref={box} role="img" aria-label={none || label} {...handlers}>
      {none && <p>{none}</p>}
      {width > 0 && values.length > 0 && (
        <svg width={width} height={height}>
          <defs>
            <linearGradient id={id} gradientUnits="userSpaceOnUse" x1="0" y1="8" x2="0" y2={height}>
              <stop className="fade-from" />
              <stop className="fade-to" offset=".96" />
            </linearGradient>
          </defs>
          <g className="wipe">
            <path d={strokes} stroke={`url(#${id})`} strokeWidth="1.15" />
            <path className="curve" d={line} data-dashed={dashed || undefined} />
          </g>
          {pick.at !== null && (
            <g className="curve-at" transform={`translate(${((pick.at + 0.5) * width) / values.length} 0)`}>
              <path d={`M0 0V${height}`} />
              {point && <circle r="3.6" cy={point[1]} />}
            </g>
          )}
        </svg>
      )}
    </div>
  );
}

/** Length of both sessions of every device that night; a failed one is only an outline. */
function Sessions({ bars, dim, onDevice }: { bars: Bar[]; dim: boolean; onDevice: (id: string) => void }) {
  const [tip, show] = useTip();
  const devices = useMemo(() => {
    const all = new Map<string, { id: string; name: string; seconds: number; failed: boolean; text: string }>();
    for (const bar of bars) {
      const own = all.get(bar.id) ?? { id: bar.id, name: bar.name, seconds: 0, failed: false, text: "" };
      all.set(bar.id, { ...own, seconds: own.seconds + bar.seconds, failed: own.failed || bar.failed, text: own.text ? `两次会话 ${Math.round(own.seconds + bar.seconds)} 秒` : roundText(bar) });
    }
    return [...all.values()].sort((a, b) => a.id.localeCompare(b.id));
  }, [bars]);
  const most = Math.max(1, ...devices.map((device) => device.seconds));
  return (
    <div className="figure-plot figure-bars" data-dim={dim || undefined} role="img" aria-label={`${devices.length} 台设备的会话时长`} onPointerLeave={() => show(null)}>
      {devices.map((device, i) => (
        <span
          key={device.id}
          onPointerMove={(event: PointerEvent) => show(event, device.name, device.failed ? "采集失败" : device.text)}
          onClick={() => onDevice(device.id)}
        >
          <i data-failed={device.failed || undefined} style={{ height: `${Math.max(4, (device.seconds / most) * 100)}%`, animationDelay: `${350 + i * 22}ms` }} />
        </span>
      ))}
      <Tip tip={tip} />
    </div>
  );
}

/** A block for each device whose configuration changed; a night without a comparison stays empty. */
function Blocks({ values, none, pick }: { values: (number | null)[]; none: string; pick: NightPick }) {
  const handlers = useNightPick(pick, PAD, PAD);
  const rows = Math.max(3, ...values.map((value) => value ?? 0));
  const now = pick.at ?? values.length - 1;
  const known = values.filter((value): value is number => value !== null);
  return (
    <div
      className="figure-plot figure-blocks"
      data-fine={rows > 8 || undefined}
      role="img"
      aria-label={none || (known.length ? `近 ${values.length} 夜，每夜 ${Math.min(...known)} 到 ${Math.max(...known)} 台` : "没有数据")}
      {...handlers}
    >
      {none && <p>{none}</p>}
      {values.map((value, i) => (
        <span key={i} data-now={i === now || undefined} data-none={value === null || undefined} style={{ gridTemplateRows: `repeat(${rows}, minmax(0, 1fr))` }}>
          {Array.from({ length: rows }, (_, k) => (
            <i key={k} data-on={(value ?? 0) >= rows - k || undefined} />
          ))}
        </span>
      ))}
    </div>
  );
}
