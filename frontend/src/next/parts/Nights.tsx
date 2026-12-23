import { bandText, nightText, type Night } from "../lib/nights";
import { monthDay } from "../lib/dates";

/** 30-night band: one column per night, the newest on the right. Colour and height both carry the level. */
export function Nights({
  nights,
  dates,
  end,
  held = false,
  single = false,
}: {
  nights: readonly Night[];
  dates: readonly string[];
  /** 「昨夜」 or the date of the newest column. */
  end: string;
  /** All P0–P2 risks of the device are on hold: the newest column is hatched. */
  held?: boolean;
  /** The band is about one risk, not the device: a night without it is not 「正常」. */
  single?: boolean;
}) {
  return (
    <div className="nights" role="img" aria-label={bandText(nights, end, held, single)} data-held={held || undefined}>
      {nights.map((night, i) => (
        <i key={dates[i]} data-night={night} title={`${monthDay(dates[i])} ${nightText(night, single)}`} />
      ))}
    </div>
  );
}

/** First and last night over a band. */
export function NightsAxis({ dates, end }: { dates: readonly string[]; end: string }) {
  return (
    <span className="nights-axis">
      <span>{dates.length ? monthDay(dates[0]) : ""}</span>
      <span>{end}</span>
    </span>
  );
}

const LEGEND: [Night, string, boolean?][] = [
  ["p0", "P0"],
  ["p1", "P1"],
  ["p2", "P2"],
  ["p3", "P3"],
  ["failed", "采集失败"],
  ["p1", "已挂起", true],
  ["unrated", "未评估"],
  ["no-report", "没有简报"],
  ["ok", "正常"],
];

/** Always at the foot of a table with bands. */
export function NightsLegend() {
  return (
    <ul className="legend" aria-label="图例">
      {LEGEND.map(([night, text, held]) => (
        <li key={text}>
          <span className="nights" data-held={held || undefined} aria-hidden="true">
            <i data-night={night} />
          </span>
          {text}
        </li>
      ))}
    </ul>
  );
}
