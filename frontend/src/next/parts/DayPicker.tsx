import { useCallback, useEffect, useMemo, useRef, useState, type KeyboardEvent } from "react";
import {
  buildCalendarIndex,
  buildDayGrid,
  canNavigateMonth,
  initialFocusDate,
  parseYmd,
  stepDay,
  stepMonth,
} from "../../lib/calendar";
import { dayTitle, neighbours, taipeiToday } from "../lib/dates";
import { useNext } from "../state";
import { Icon } from "./Icon";
import { useDismiss } from "./useDismiss";

const WEEK = ["一", "二", "三", "四", "五", "六", "日"];
const STEP: Record<string, number> = { ArrowLeft: -1, ArrowRight: 1, ArrowUp: -7, ArrowDown: 7 };

/** Previous night, date with a month calendar, next night, and the way back to the newest one. */
export function DayPicker() {
  const { date, latest, days, setDate } = useNext();
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  const button = useRef<HTMLButtonElement>(null);
  const close = useCallback(() => setOpen(false), []);
  useDismiss(open, close, box, button);
  const { older, newer } = useMemo(() => neighbours(days, date ?? ""), [days, date]);

  if (!date) return <div className="day" />;
  return (
    <div className="day" ref={box}>
      <button type="button" className="icon-btn" aria-label="前一天" title="前一天 [" disabled={!older} onClick={() => older && setDate(older)}>
        <Icon name="left" />
      </button>
      <button
        type="button"
        ref={button}
        className="day-now"
        aria-haspopup="dialog"
        aria-expanded={open}
        onClick={() => setOpen((was) => !was)}
      >
        {dayTitle(date)}
      </button>
      <button type="button" className="icon-btn" aria-label="后一天" title="后一天 ]" disabled={!newer} onClick={() => newer && setDate(newer)}>
        <Icon name="right" />
      </button>
      {latest && date < latest && (
        <button type="button" className="btn small day-latest" onClick={() => setDate(latest)}>
          回到最新
        </button>
      )}
      {open && (
        <Month
          value={date}
          onPick={(day) => {
            setDate(day);
            setOpen(false);
            button.current?.focus();
          }}
        />
      )}
    </div>
  );
}

function Month({ value, onPick }: { value: string; onPick: (day: string) => void }) {
  const { days, latest, newest } = useNext();
  const index = useMemo(() => buildCalendarIndex(days), [days]);
  const [cursor, setCursor] = useState(value);
  const grid = useRef<HTMLDivElement>(null);
  const at = parseYmd(cursor) ?? { year: 1970, month: 1, day: 1 };
  const cells = buildDayGrid(at.year, at.month, index, value, latest, taipeiToday());

  useEffect(() => {
    grid.current?.querySelector<HTMLElement>("[tabindex='0']")?.focus();
  }, [cursor]);

  const turn = (delta: number) => {
    const next = stepMonth(cursor, delta, index, newest);
    const p = parseYmd(next);
    setCursor(p ? initialFocusDate(p.year, p.month, value, index) : next);
  };
  const onKeyDown = (event: KeyboardEvent) => {
    if (event.key in STEP) setCursor(stepDay(cursor, STEP[event.key], index, newest));
    else if (event.key === "PageUp") setCursor(stepMonth(cursor, -1, index, newest));
    else if (event.key === "PageDown") setCursor(stepMonth(cursor, 1, index, newest));
    else return;
    event.preventDefault();
  };

  return (
    <div className="month pop" role="dialog" aria-label="选择日期">
      <div className="month-head">
        <button type="button" className="icon-btn" aria-label="上个月" disabled={!canNavigateMonth(at.year, at.month, -1, index, newest)} onClick={() => turn(-1)}>
          <Icon name="left" />
        </button>
        <b aria-live="polite">
          {at.year}年{at.month}月
        </b>
        <button type="button" className="icon-btn" aria-label="下个月" disabled={!canNavigateMonth(at.year, at.month, 1, index, newest)} onClick={() => turn(1)}>
          <Icon name="right" />
        </button>
      </div>
      <div className="month-grid" aria-hidden="true">
        {WEEK.map((day) => (
          <span key={day}>{day}</span>
        ))}
      </div>
      <div className="month-grid" ref={grid} onKeyDown={onKeyDown}>
        {cells.map((cell, i) =>
          cell.inMonth ? (
            <button
              key={cell.ymd}
              type="button"
              tabIndex={cell.ymd === cursor ? 0 : -1}
              aria-label={cell.ariaLabel}
              aria-disabled={!cell.selectable}
              aria-current={cell.isSelected ? "date" : undefined}
              data-state={cell.state}
              onClick={() => cell.selectable && onPick(cell.ymd)}
            >
              {cell.day}
            </button>
          ) : (
            <span key={i} />
          ),
        )}
      </div>
      <p className="month-note">
        <i aria-hidden="true" />
        没有简报
      </p>
    </div>
  );
}
