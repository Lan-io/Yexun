import { useMemo, type ReactNode } from "react";
import type { DevicePayload, TrendPoint } from "../../../api/types";
import { monthDay } from "../../lib/dates";
import { backupMarks, MARK_TEXT, riskNights, topOf, type BackupMark } from "../../lib/device";
import { NIGHT_TEXT, type Night } from "../../lib/nights";
import { Curve, Figure, rangeText } from "../../parts/Figure";
import { Nights } from "../../parts/Nights";
import { Roll } from "../../parts/Roll";
import { useBackupMonths } from "../../parts/useBackupMonths";
import { useNightPick, type NightPick } from "../../parts/useNightPick";

interface Line {
  name: string;
  unit: string;
  value: (point: TrendPoint) => number | null | undefined;
  /** Top of the scale; a quarter over the highest value when left out. */
  max?: number;
  /** Where the report starts to call it P2. */
  limit?: number;
}

const MAIN: Line[] = [
  { name: "设备分", unit: "", value: (p) => p.device_score, max: 100 },
  { name: "CPU", unit: "%", value: (p) => p.cpu, max: 100, limit: 90 },
  { name: "内存", unit: "%", value: (p) => p.memory, max: 100, limit: 90 },
  { name: "最高温度", unit: "°C", value: (p) => p.temp_max },
];
const MORE: Line[] = [
  { name: "Up 接口", unit: "", value: (p) => p.if_up },
  { name: "活跃告警", unit: "", value: (p) => p.alarms_active },
  { name: "24 小时日志", unit: "", value: (p) => p.logs_24h },
  { name: "配置大小", unit: " KB", value: (p) => (typeof p.backup_bytes === "number" ? p.backup_bytes / 1024 : null) },
];

const LOST = "近 30 夜未取到";

/** Figures of the night with their 30 nights on one axis: pointing at a night reads all of them, a click opens it. */
export function Tiles({
  device,
  nights,
  points,
  lost,
  held,
  end,
  hot,
  pick,
}: {
  device: DevicePayload;
  nights: readonly Night[];
  points: readonly TrendPoint[];
  /** Which of the two reads of the 30 nights failed. */
  lost: { curves: boolean; nights: boolean };
  held: boolean;
  end: string;
  /** Names of the figures a risk of the night is about. */
  hot: ReadonlySet<string>;
  pick: NightPick;
}) {
  const dates = useMemo(() => points.map((point) => point.date), [points]);
  const { months } = useBackupMonths(dates);
  const marks = useMemo(
    () => months && backupMarks(dates, months.flatMap((month) => month.devices.find((item) => item.device_id === device.card.device_id)?.days ?? [])),
    [months, dates, device],
  );
  const score = device.card.device_score;
  const past = pick.at !== null && pick.at !== points.length - 1 ? pick.at : null;
  const { risky, judged } = riskNights(nights);
  return (
    <>
      {MAIN.map((line) => (
        <Tile
          key={line.name}
          line={line}
          points={points}
          now={line.name === "设备分" ? score : line.name === "CPU" ? device.card.cpu : line.name === "内存" ? device.card.memory : device.environment?.temperature?.max_c}
          none={lost.curves ? LOST : ""}
          hot={hot.has(line.name)}
          pick={pick}
          note={line.name === "设备分" && typeof score === "number" && score < 100 ? `扣 ${100 - score} 分` : line.limit ? `阈值 ${line.limit}${line.unit}` : ""}
        />
      ))}
      <Figure
        name="有风险的夜"
        value={
          lost.nights || !judged ? (
            "—"
          ) : (
            <>
              <Roll value={risky} />
              <i>/{judged}</i>
            </>
          )
        }
        note={past !== null ? [monthDay(dates[past]), nights[past] ? NIGHT_TEXT[nights[past]] : "", marks ? MARK_TEXT[marks[past]] : ""].filter(Boolean).join("，") : nights.length > judged ? judged ? `另 ${nights.length - judged} 夜没有评定` : `近 ${nights.length} 夜都没有评定` : ""}
      >
        <Bands nights={nights} marks={marks} dates={dates} none={lost.nights ? LOST : ""} held={held} end={end} pick={pick} />
      </Figure>
    </>
  );
}

function Tile({ line, points, now, none, note, hot, pick }: { line: Line; points: readonly TrendPoint[]; now?: number | null; none: string; note: ReactNode; hot: boolean; pick: NightPick }) {
  const values = useMemo(() => points.map((point) => line.value(point) ?? null), [points, line]);
  const past = pick.at !== null && pick.at !== points.length - 1 ? pick.at : null;
  const value = past === null ? now : values[past];
  const top = line.max ?? topOf(values);
  return (
    <Figure
      name={line.name}
      value={
        typeof value === "number" ? (
          <>
            <Roll value={Math.round(value)} quick={pick.at !== null} />
            <small>{line.unit}</small>
          </>
        ) : (
          "—"
        )
      }
      hot={hot && past === null}
      note={past === null ? note : monthDay(points[past].date)}
    >
      <Curve values={values} none={none} pick={pick} label={rangeText(values, line.unit)} range={[0, top]} limit={line.limit} />
    </Figure>
  );
}

function Bands({
  nights,
  marks,
  dates,
  none,
  held,
  end,
  pick,
}: {
  nights: readonly Night[];
  marks: readonly BackupMark[] | null;
  dates: readonly string[];
  none: string;
  held: boolean;
  end: string;
  pick: NightPick;
}) {
  const handlers = useNightPick(pick, 14, 14);
  if (none)
    return (
      <div className="figure-plot">
        <p>{none}</p>
      </div>
    );
  const changed = marks ? dates.filter((_, i) => marks[i] === "changed").map(monthDay) : [];
  return (
    <div className="figure-plot tile-bands" {...handlers}>
      <span>风险</span>
      <Nights nights={nights} dates={dates} end={end} held={held} />
      <span>配置变更</span>
      {marks ? (
        <div className="marks" role="img" aria-label={changed.length ? `配置有变化的夜晚：${changed.join("、")}` : `近 ${dates.length} 夜配置没有变化`}>
          {marks.map((mark, i) => (
            <i key={dates[i]} data-mark={mark} title={`${monthDay(dates[i])} ${MARK_TEXT[mark]}`} />
          ))}
        </div>
      ) : (
        <span>未取到</span>
      )}
      {pick.at !== null && <i className="tile-beam" style={{ left: `calc(14px + (100% - 28px) * ${(pick.at + 0.5) / Math.max(1, dates.length)})` }} aria-hidden="true" />}
    </div>
  );
}

/** What is looked at less often. */
export function MoreTiles({ points, pick }: { points: readonly TrendPoint[]; pick: NightPick }) {
  return (
    <div className="more-tiles">
      {MORE.map((line) => (
        <Tile key={line.name} line={line} points={points} now={points.length ? line.value(points[points.length - 1]) : null} none={points.length ? "" : LOST} note="" hot={false} pick={pick} />
      ))}
    </div>
  );
}
