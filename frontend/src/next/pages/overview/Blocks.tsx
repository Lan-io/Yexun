import { useEffect, type KeyboardEvent, type MutableRefObject, type PointerEvent, type RefObject } from "react";
import { nightCaption, type NightBlocks } from "../../lib/overview";
import { monthDay } from "../../lib/dates";

/**
 * The 30 nights over the band: a column per night, a block per device. Points at a night with the
 * mouse or the arrow keys and opens it with a click or Enter. On a touch screen, where a column is
 * narrow, the first tap only names the night.
 */
export function Blocks({
  nights,
  at,
  box,
  refocus,
  onPoint,
  onOpen,
}: {
  nights: NightBlocks[];
  /** The night pointed at. */
  at: number | null;
  box: RefObject<HTMLDivElement>;
  /** Set when the keyboard opened a night: the new page takes the focus back here. */
  refocus: MutableRefObject<boolean>;
  onPoint: (index: number | null) => void;
  onOpen: (date: string) => void;
}) {
  const last = nights.length - 1;
  const now = at ?? last;
  useEffect(() => {
    if (!refocus.current) return;
    refocus.current = false;
    box.current?.focus();
  }, [box, refocus]);

  const open = (i: number) => {
    if (i !== last && !nights[i].absent) onOpen(nights[i].date);
  };
  const onKeyDown = (event: KeyboardEvent) => {
    const step = { ArrowLeft: now - 1, ArrowRight: now + 1, Home: 0, End: last }[event.key];
    if (step !== undefined) onPoint(Math.max(0, Math.min(last, step)));
    else if (event.key === "Enter" || event.key === " ") {
      refocus.current = now !== last;
      open(now);
    } else return;
    event.preventDefault();
  };
  const onPointerUp = (event: PointerEvent) => {
    const i = columnAt(box.current, event.clientX);
    if (i === null || (event.pointerType === "mouse" && event.button !== 0)) return;
    if (event.pointerType === "touch" && at !== i) onPoint(i);
    else open(i);
  };
  return (
    <div
      ref={box}
      className="blocks"
      role="slider"
      tabIndex={0}
      aria-label="近 30 夜，左右键选一夜，回车打开"
      aria-valuemin={0}
      aria-valuemax={last}
      aria-valuenow={now}
      aria-valuetext={nightCaption(nights[now], monthDay(nights[now].date))}
      onKeyDown={onKeyDown}
      onPointerUp={onPointerUp}
      onBlur={() => onPoint(null)}
    >
      {nights.map((night, i) => (
        <span key={night.date} data-open={(i !== last && !night.absent) || undefined}>
          {night.noReport && <i data-block="no-report" />}
          {night.blocks.map((block, k) => (
            <i key={k} data-block={block} />
          ))}
        </span>
      ))}
    </div>
  );
}

/** The column under ``x``, or null beside the band. */
export function columnAt(box: HTMLElement | null, x: number): number | null {
  if (!box || box.children.length < 2) return null;
  const left = box.children[0].getBoundingClientRect().left;
  const step = box.children[1].getBoundingClientRect().left - left;
  const i = Math.floor((x - left) / step);
  return i >= 0 && i < box.children.length ? i : null;
}
