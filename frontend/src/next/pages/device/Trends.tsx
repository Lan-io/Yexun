import { useMemo, useRef, useState, type PointerEvent } from "react";
import { api, useResource } from "../../../api/client";
import type { BackupsPayload, DevicePayload, TrendPoint } from "../../../api/types";
import { monthDay } from "../../lib/dates";
import { backupMarks, linePath, MARK_TEXT, monthsOf, type BackupMark } from "../../lib/device";
import { NIGHT_TEXT, type Night } from "../../lib/nights";
import { Nights } from "../../parts/Nights";
import { useNext } from "../../state";

interface Line {
  name: string;
  unit: string;
  value: (point: TrendPoint) => number | null | undefined;
  /** Top of the scale; the highest value when left out. */
  max?: number;
  /** Where the report starts to call it P2. */
  limit?: number;
}

const MAIN: Line[] = [
  { name: "CPU", unit: "%", value: (p) => p.cpu, max: 100, limit: 90 },
  { name: "内存", unit: "%", value: (p) => p.memory, max: 100, limit: 90 },
  { name: "最高温度", unit: "°C", value: (p) => p.temp_max },
];
const MORE: Line[] = [
  { name: "设备分", unit: "", value: (p) => p.device_score, max: 100 },
  { name: "Up 接口", unit: "", value: (p) => p.if_up },
  { name: "活跃告警", unit: "", value: (p) => p.alarms_active },
  { name: "24 小时日志", unit: "", value: (p) => p.logs_24h },
  { name: "配置大小", unit: " KB", value: (p) => (typeof p.backup_bytes === "number" ? p.backup_bytes / 1024 : null) },
];

const W = 600;
const H = 64;
/** Nights next to an end of the axis whose date would run into the label there. */
const NAME_ROOM = 7;

/** One date axis for the levels, the configuration changes and every line. Pointing at a night reads all of them. */
export function Trends({
  device,
  nights,
  points,
  held,
  end,
}: {
  device: DevicePayload;
  nights: readonly Night[];
  points: readonly TrendPoint[];
  held: boolean;
  end: string;
}) {
  const { setDate } = useNext();
  const dates = useMemo(() => points.map((point) => point.date), [points]);
  const marks = useMarks(device.card.device_id, dates);
  const [at, setAt] = useState<number | null>(null);
  const axis = useRef<HTMLDivElement>(null);
  const last = points.length - 1;
  if (last < 0) return null;

  const columnOf = (event: PointerEvent): number | null => {
    const box = axis.current?.getBoundingClientRect();
    if (!box || !box.width) return null;
    const i = Math.floor(((event.clientX - box.left) / box.width) * points.length);
    return i >= 0 && i <= last ? i : null;
  };
  // Same as the blocks of the overview: a mouse opens the night it points at, a finger first names it.
  const onPointerUp = (event: PointerEvent) => {
    const i = columnOf(event);
    if (i === null || (event.pointerType === "mouse" && event.button !== 0)) return;
    if (event.pointerType === "touch" && at !== i) setAt(i);
    else if (i !== last && nights[i] !== "absent") setDate(points[i].date);
  };
  const shown = at ?? last;
  const named = at !== null && at !== last ? at : null;
  const point = points[shown];
  return (
    <div className="trends">
      <div
        className="trend-area"
        onPointerMove={(event) => event.pointerType !== "touch" && setAt(columnOf(event))}
        onPointerLeave={(event) => event.pointerType !== "touch" && setAt(null)}
        onPointerUp={onPointerUp}
      >
        {at !== null && <i className="trend-beam" style={{ "--at": at } as React.CSSProperties} aria-hidden="true" />}
        {nights.length > 0 && (
          <div className="trend">
            <span>风险</span>
            <Nights nights={nights} dates={dates} end={end} held={held} />
            <span className="trend-now">{at !== null && nights[at] ? NIGHT_TEXT[nights[at]] : ""}</span>
          </div>
        )}
        <div className="trend">
          <span>配置变更</span>
          {marks ? (
            <div className="marks" role="img" aria-label={marksText(marks, dates)}>
              {marks.map((mark, i) => (
                <i key={dates[i]} data-mark={mark} title={`${monthDay(dates[i])} ${MARK_TEXT[mark]}`} />
              ))}
            </div>
          ) : (
            <span className="quiet">未取到</span>
          )}
          <span className="trend-now">{at !== null && marks ? MARK_TEXT[marks[at]] : ""}</span>
        </div>
        {MAIN.map((line) => (
          <Chart key={line.name} line={line} points={points} now={point} />
        ))}
        <div className="trend">
          <span />
          <div ref={axis} className="nights-axis" aria-hidden="true">
            <span hidden={named !== null && named < NAME_ROOM}>{monthDay(dates[0])}</span>
            {named !== null && <b style={{ left: `${((named + 0.5) / points.length) * 100}%` }}>{monthDay(point.date)}</b>}
            <span hidden={named !== null && named > last - NAME_ROOM}>{end}</span>
          </div>
          <span />
        </div>
      </div>
      <details className="trend-more">
        <summary>更多趋势：设备分、接口、告警、日志、配置大小</summary>
        <div>
          {MORE.map((line) => (
            <Chart key={line.name} line={line} points={points} now={points[last]} small />
          ))}
        </div>
      </details>
    </div>
  );
}

function Chart({ line, points, now, small }: { line: Line; points: readonly TrendPoint[]; now: TrendPoint; small?: boolean }) {
  const values = points.map((point) => {
    const value = line.value(point);
    return typeof value === "number" ? value : null;
  });
  const known = values.filter((value): value is number => value !== null);
  const top = line.max ?? Math.max(1, ...known) * 1.25;
  const y = (value: number) => H - 4 - (value / top) * (H - 8);
  const current = line.value(now);
  const say = (value: number) => `${Math.round(value).toLocaleString("zh-CN")}${line.unit}`;
  const text = known.length ? `近 ${points.length} 夜最低 ${say(Math.min(...known))}，最高 ${say(Math.max(...known))}` : "没有数据";
  return (
    <div className="trend" data-small={small || undefined}>
      <div>
        <span>{line.name}</span>
        <strong>
          {typeof current === "number" ? (
            <>
              {Math.round(current).toLocaleString("zh-CN")}
              <small>{line.unit}</small>
            </>
          ) : (
            "—"
          )}
        </strong>
      </div>
      <svg viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="none" role="img" aria-label={`${line.name}，${text}`}>
        <title>{`${line.name}，${text}`}</title>
        <path className="base" d={`M0 ${y(0)}H${W}`} />
        {line.limit && <path className="limit" d={`M0 ${y(line.limit)}H${W}`} />}
        <path className="value" d={linePath(values, top, W, H)} />
      </svg>
      <span className="trend-limit">{line.limit ? `${line.limit}${line.unit}` : ""}</span>
    </div>
  );
}

function marksText(marks: readonly BackupMark[], dates: readonly string[]): string {
  const changed = dates.filter((_, i) => marks[i] === "changed").map(monthDay);
  return changed.length ? `配置有变化的夜晚：${changed.join("、")}` : `近 ${dates.length} 夜配置没有变化`;
}

/** Changes come from the backup calendar, month by month; 30 nights touch at most three. */
function useMarks(id: string, dates: readonly string[]): BackupMark[] | null {
  const [first, second, third] = monthsOf(dates);
  const a = useResource<BackupsPayload>(first ? api.backups(first) : null);
  const b = useResource<BackupsPayload>(second ? api.backups(second) : null);
  const c = useResource<BackupsPayload>(third ? api.backups(third) : null);
  return useMemo(() => {
    const months = [first && a.data, second && b.data, third && c.data].filter((month) => month !== undefined && month !== "");
    if (!months.length || months.some((month) => !month)) return null;
    const cells = (months as BackupsPayload[]).flatMap((month) => month.devices.find((device) => device.device_id === id)?.days ?? []);
    return backupMarks(dates, cells);
  }, [first, second, third, a.data, b.data, c.data, dates, id]);
}
