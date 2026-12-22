import { useEffect, useState } from "react";
import type { KeyboardEvent, ReactNode } from "react";
import { axisTicks } from "../lib/nights";
import { weekday } from "../lib/format";

export interface StripNight {
  date: string;
  /** What the pointer and a screen reader are told. */
  say: string;
  mark: ReactNode;
  off?: boolean;
}

/** A row of nights. One tab stop: arrows move, Enter opens the night. */
export function NightStrip({
  nights,
  current,
  onNight,
  label,
  className = "",
}: {
  nights: StripNight[];
  current: string;
  onNight: (date: string) => void;
  label: string;
  className?: string;
}) {
  const last = nights.findIndex((n) => n.date === current);
  const [focus, setFocus] = useState(last);
  useEffect(() => setFocus(last), [last]);
  const onKey = (e: KeyboardEvent<HTMLDivElement>) => {
    const step = e.key === "ArrowLeft" ? -1 : e.key === "ArrowRight" ? 1 : 0;
    if (!step) return;
    e.preventDefault();
    const next = Math.max(0, Math.min(nights.length - 1, focus + step));
    setFocus(next);
    e.currentTarget.querySelectorAll("button")[next]?.focus();
  };
  const ticks = axisTicks(nights.map((n) => n.date)).filter((_, i, all) => nights.length <= 45 || (all.length - 1 - i) % 2 === 0);
  const cols = { gridTemplateColumns: `repeat(${nights.length}, minmax(0, 1fr))` };
  return (
    <div className={`yx-strip30 ${className}`}>
      <div className="yx-strip30-n" style={cols} role="group" aria-label={`${label}，左右键移动，回车切到那一夜`} onKeyDown={onKey}>
        {nights.map((n, i) => (
          <button
            key={n.date}
            type="button"
            tabIndex={i === (focus < 0 ? nights.length - 1 : focus) ? 0 : -1}
            aria-disabled={n.off || undefined}
            aria-current={n.date === current ? "date" : undefined}
            aria-label={`${n.date} ${weekday(n.date)}，${n.say}`}
            title={`${n.date.slice(5)} ${weekday(n.date)}　${n.say}`}
            onFocus={() => setFocus(i)}
            onClick={() => !n.off && n.date !== current && onNight(n.date)}
          >
            {n.mark}
          </button>
        ))}
      </div>
      <div className="yx-strip30-d" style={cols} aria-hidden="true">
        {ticks.map((t) => (
          <span key={t.i} style={{ gridColumnStart: t.i + 1 }} data-on={nights[t.i].date === current || undefined}>
            {t.label}
          </span>
        ))}
      </div>
    </div>
  );
}
