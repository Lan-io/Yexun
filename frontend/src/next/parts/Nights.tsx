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
