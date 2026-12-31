import { memo, useEffect, useMemo, useRef, useState, type KeyboardEvent, type MutableRefObject, type PointerEvent, type ReactNode } from "react";
import { useNavigate } from "react-router";
import { monthDay } from "../../lib/dates";
import { activateMatrixCell, describeMatrixCell, type MatrixCellFact, type MatrixPick } from "../../lib/matrixTap";
import { nightText, type Night } from "../../lib/nights";
import { nightCaption, type FleetRow, type NightBlocks } from "../../lib/overview";
import { HOME } from "../../lib/sections";
import { Tip, useTip } from "../../parts/Tip";
import { useSize } from "../../parts/useSize";
import { useNightPick, type NightPick } from "../../parts/useNightPick";
import { useNext } from "../../state";

/** What the cell of the last night says beyond its level: still to be handled, or on hold. */
type Mark = "hot" | "held" | undefined;
const markOf = (row: FleetRow, last: boolean): Mark => (last ? (row.group === "hot" ? "hot" : row.group === "held" ? "held" : undefined) : undefined);

const NARROW = 560;
const NAMES = 184;
/** A night cell stays a square-ish mark. Past this, extra panel width is not turned into a longer brick. */
const STEP_CAP = 32;
/** Room for the longest name in full, up to a third of the panel. */
const nameRoom = (rows: readonly FleetRow[], width: number): number =>
  Math.min(Math.max(NAMES, ...rows.map((row) => row.name.length * 7.2 + 16)), width * 0.34);

/** Every device over 30 nights. The axis opens a night, a line puts its device on the stage. */
export function Matrix({
  rows,
  nights,
  dates,
  captions,
  end,
  word,
  chosen,
  pick,
  refocus,
  filters,
  onDevice,
}: {
  rows: FleetRow[];
  nights: ReadonlyMap<string, readonly Night[]>;
  dates: readonly string[];
  captions: NightBlocks[];
  end: string;
  word: string;
  chosen: string | undefined;
  pick: NightPick;
  /** Set when the keyboard opened a night: the new page takes the focus back to the axis. */
  refocus: MutableRefObject<boolean>;
  filters: ReactNode;
  onDevice: (id: string) => void;
}) {
  const box = useRef<HTMLDivElement>(null);
  const pointing = useRef<"mouse" | "hit">("mouse");
  const navigate = useNavigate();
  const { link } = useNext();
  const [width] = useSize(box);
  const [over, setOver] = useState<number | null>(null);
  const [selection, setSelection] = useState<MatrixPick | null>(null);
  /** The one cell in the tab order. Null until the keyboard moves; the latest night of the first row starts. */
  const [cursor, setCursor] = useState<{ row: number; night: number } | null>(null);
  /** Phone: which device the large night keys belong to. The tiny cells are not the touch path. */
  const [hand, setHand] = useState<string | null>(null);
  const [tip, show] = useTip();
  const narrow = width < NARROW;
  const left = narrow ? 0 : nameRoom(rows, width);
  const rawStep = (width - left) / Math.max(1, dates.length);
  const step = Math.min(rawStep, STEP_CAP);
  const line = narrow ? 34 : Math.max(19, Math.min(22, step * 0.86));
  const cell = narrow ? 15 : line - 3;
  const { at, onPoint } = pick;
  const factOf = (row: FleetRow, i: number): MatrixCellFact => {
    const night = nights.get(row.id)?.[i] ?? null;
    return {
      deviceId: row.id,
      deviceName: row.name,
      dateLabel: i === dates.length - 1 ? end : monthDay(dates[i]),
      nightIndex: i,
      night: night === "absent" ? null : night,
      held: markOf(row, i === dates.length - 1) === "held",
    };
  };
  const selectedRow = selection ? rows.find((row) => row.id === selection.deviceId) : undefined;
  const selected =
    selectedRow && selection !== null && selection.nightIndex >= 0 && selection.nightIndex < dates.length
      ? describeMatrixCell(factOf(selectedRow, selection.nightIndex))
      : null;
  const selectedPick = selected ? selection : null;
  const focusAt = cursor ?? { row: 0, night: Math.max(0, dates.length - 1) };
  const handRow = rows.find((row) => row.id === hand) ?? rows[0];

  const cellAt = (event: PointerEvent): [row: number, night: number] => {
    const area = event.currentTarget.getBoundingClientRect();
    return [
      Math.max(0, Math.min(rows.length - 1, Math.floor((event.clientY - area.top) / line))),
      Math.max(0, Math.min(dates.length - 1, Math.floor((event.clientX - area.left) / step))),
    ];
  };
  const onMove = (event: PointerEvent) => {
    if (event.pointerType === "touch") return;
    const [j, i] = cellAt(event);
    const row = rows[j];
    const described = describeMatrixCell(factOf(row, i));
    setOver(j);
    onPoint(i);
    show(event, described.device, `${described.date}，${described.status}${factOf(row, i).held ? "，已挂起" : ""}`);
  };
  const onLeave = (event: PointerEvent) => {
    if (event.pointerType === "touch") return;
    setOver(null);
    onPoint(null);
    show(null);
  };
  const openNight = (row: FleetRow, i: number, how: "touch" | "key" | "mouse") => {
    // A mouse click still opens the device on the board in one press. Touch and the keyboard
    // select the night first; the same cell again opens the device page.
    if (how === "mouse") {
      onDevice(row.id);
      return;
    }
    const at = rows.findIndex((item) => item.id === row.id);
    if (at >= 0) setCursor({ row: at, night: i });
    const result = activateMatrixCell(selectedPick, factOf(row, i));
    setSelection(result.pick);
    onPoint(i);
    if (result.openDevice) navigate(link(`${HOME}/device/${encodeURIComponent(row.id)}`));
  };
  const onHitKey = (event: KeyboardEvent<HTMLButtonElement>, j: number, i: number) => {
    const last = dates.length - 1;
    const go = (row: number, night: number) => {
      event.preventDefault();
      const nextRow = Math.max(0, Math.min(rows.length - 1, row));
      const nextNight = Math.max(0, Math.min(last, night));
      setCursor({ row: nextRow, night: nextNight });
      const hit = event.currentTarget.parentElement?.querySelector(`[data-row="${nextRow}"][data-night="${nextNight}"]`);
      if (hit instanceof HTMLButtonElement) hit.focus();
    };
    if (event.key === "ArrowLeft") return go(j, i - 1);
    if (event.key === "ArrowRight") return go(j, i + 1);
    if (event.key === "ArrowUp") return go(j - 1, i);
    if (event.key === "ArrowDown") return go(j + 1, i);
    if (event.key === "Home") return go(j, 0);
    if (event.key === "End") return go(j, last);
    if (event.key !== "Enter" && event.key !== " ") return;
    event.preventDefault();
    pointing.current = "hit";
    openNight(rows[j], i, "key");
  };
  return (
    <section className="pane matrix" aria-label="近 30 夜">
      <header>
        <h2>近 30 夜</h2>
        {filters}
      </header>
      <div className="matrix-body" ref={box} data-narrow={narrow || undefined}>
        {width > 0 && dates.length > 0 && (
          <>
            <Axis captions={captions} dates={dates} end={end} left={left} step={step} pick={pick} refocus={refocus} />
            <div className="matrix-rows" style={{ height: rows.length * line }}>
              {at !== null && <div className="matrix-beam" style={{ left: left + at * step - 1.5, width: step }} />}
              <ul>
                {rows.map((row, j) => (
                  <li key={row.id} style={{ height: line }}>
                    <button
                      type="button"
                      data-group={row.group}
                      data-over={over === j || undefined}
                      aria-current={row.id === chosen || undefined}
                      style={{ width: narrow ? "100%" : left - 10 }}
                      title={row.name}
                      onClick={() => onDevice(row.id)}
                    >
                      {row.name}
                      <span className="sr">{bandWords(nights.get(row.id), end, row.group === "held")}</span>
                    </button>
                  </li>
                ))}
              </ul>
              <div className="matrix-cells" style={{ left, width: step * dates.length }}>
                <Cells rows={rows} nights={nights} count={dates.length} step={step} line={line} cell={cell} top={narrow ? 17 : 1.5} over={over} />
                {!narrow && (
                  <div className="matrix-hits" onPointerMove={onMove} onPointerLeave={onLeave}>
                    {rows.map((row, j) =>
                      dates.map((date, i) => {
                        const described = describeMatrixCell(factOf(row, i));
                        const pressed = selectedPick?.deviceId === row.id && selectedPick.nightIndex === i;
                        return (
                          <button
                            key={`${row.id}/${date}`}
                            type="button"
                            className="matrix-hit"
                            data-row={j}
                            data-night={i}
                            tabIndex={j === focusAt.row && i === focusAt.night ? 0 : -1}
                            aria-pressed={pressed || undefined}
                            aria-label={described.summary}
                            style={{ left: i * step, top: j * line, width: step, height: line }}
                            onPointerUp={(event) => {
                              if (event.pointerType === "mouse" && event.button !== 0) return;
                              pointing.current = "hit";
                              openNight(row, i, event.pointerType === "touch" ? "touch" : "mouse");
                            }}
                            onKeyDown={(event) => onHitKey(event, j, i)}
                            onClick={() => {
                              if (pointing.current === "hit") {
                                pointing.current = "mouse";
                                return;
                              }
                              openNight(row, i, "touch");
                            }}
                          />
                        );
                      }),
                    )}
                  </div>
                )}
              </div>
            </div>
          </>
        )}
      </div>
      {narrow && width > 0 && handRow && (
        <div className="matrix-hand">
          <div className="matrix-hand-devices" role="group" aria-label="选择设备">
            {rows.map((row) => (
              <button key={row.id} type="button" aria-pressed={row.id === handRow.id || undefined} onClick={() => setHand(row.id)}>
                {row.name}
              </button>
            ))}
          </div>
          <div className="matrix-finger" role="group" aria-label="选择一夜">
            {dates.map((date, i) => {
              const described = describeMatrixCell(factOf(handRow, i));
              const pressed = selectedPick?.deviceId === handRow.id && selectedPick.nightIndex === i;
              const text = i === dates.length - 1 ? end : date.split("-").slice(1).map(Number).join("/");
              return (
                <button key={date} type="button" aria-pressed={pressed || undefined} aria-label={described.summary} onClick={() => openNight(handRow, i, "touch")}>
                  {text}
                </button>
              );
            })}
          </div>
        </div>
      )}
      {selected && (
        <p className="matrix-pick" role="status">
          {selected.summary}
        </p>
      )}
      <Tip tip={tip} />
      <Legend word={word} />
    </section>
  );
}

function bandWords(nights: readonly Night[] | undefined, end: string, held: boolean): string {
  const last = nights?.[nights.length - 1];
  return last ? `，${end}${nightText(last)}${held ? "，已挂起" : ""}` : "";
}

const Cells = memo(function Cells({
  rows,
  nights,
  count,
  step,
  line,
  cell,
  top,
  over,
}: {
  rows: FleetRow[];
  nights: ReadonlyMap<string, readonly Night[]>;
  count: number;
  step: number;
  line: number;
  cell: number;
  top: number;
  over: number | null;
}) {
  const gap = Math.max(1.5, Math.min(3.2, step * 0.15));
  const wide = step - gap;
  const round = Math.min(2.5, cell * 0.2);
  return (
    <svg width={step * count} height={rows.length * line} aria-hidden="true">
      <defs>
        <Stripes />
      </defs>
      {Array.from({ length: count }, (_, i) => (
        <g key={i} className="matrix-night" style={{ animationDelay: `${150 + i * 26}ms` }}>
          {rows.map((row, j) => {
            const night = nights.get(row.id)?.[i] ?? "absent";
            const y = j * line + top;
            if (night === "absent") return <path key={row.id} className="cell-absent" d={`M${i * step + 1.5} ${y + cell / 2}h${wide - 3}`} />;
            return (
              <Cell key={row.id} night={night} mark={markOf(row, i === count - 1)} dim={over !== null && over !== j} x={i * step} y={y} w={wide} h={cell} round={round} />
            );
          })}
        </g>
      ))}
    </svg>
  );
});

/** P0 carries a notch, so that it is not only a matter of the row. */
function Cell({ night, mark, dim, x, y, w, h, round }: { night: Night; mark: Mark; dim: boolean; x: number; y: number; w: number; h: number; round: number }) {
  const outline = night === "failed" || night === "failed-p0" || night === "no-report";
  const inset = outline ? 0.7 : 0;
  return (
    <g data-dim={dim || undefined}>
      <rect className="cell" data-night={night} data-mark={mark} x={x + inset} y={y + inset} width={w - inset * 2} height={h - inset * 2} rx={round} />
      {(night === "p0" || night === "failed-p0") && <circle className="cell-worst" data-mark={mark} data-night={night} cx={x + w / 2} cy={y + h / 2} r={Math.min(w, h) * 0.19} />}
    </g>
  );
}

function Stripes() {
  return (
    <>
      <pattern id="cell-p2" width="5" height="5" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
        <rect className="stripe-ground" width="5" height="5" />
        <rect className="stripe-line" width="2.2" height="5" />
      </pattern>
      <pattern id="cell-unrated" width="4" height="4" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
        <rect className="faint-ground" width="4" height="4" />
        <rect className="faint-line" width="1.1" height="4" />
      </pattern>
    </>
  );
}

/** Dates over the nights: a slider for the keyboard, a click opens the night. */
function Axis({
  captions,
  dates,
  end,
  left,
  step,
  pick,
  refocus,
}: {
  captions: NightBlocks[];
  dates: readonly string[];
  end: string;
  left: number;
  step: number;
  pick: NightPick;
  refocus: MutableRefObject<boolean>;
}) {
  const box = useRef<HTMLDivElement>(null);
  const handlers = useNightPick(pick);
  const { at, onPoint, onOpen } = pick;
  const last = dates.length - 1;
  const now = at ?? last;
  useEffect(() => {
    if (!refocus.current) return;
    refocus.current = false;
    box.current?.focus({ preventScroll: true });
  }, [refocus]);
  const labels = useMemo(() => dates.flatMap((_, i) => (i % 7 === 0 && last - i > 3 ? [i] : [])).concat(last), [dates, last]);
  const short = (i: number) => (i === last ? end : dates[i].split("-").slice(1).map(Number).join("/"));
  const onKeyDown = (event: KeyboardEvent) => {
    const to = { ArrowLeft: now - 1, ArrowRight: now + 1, Home: 0, End: last }[event.key];
    if (to !== undefined) onPoint(Math.max(0, Math.min(last, to)));
    else if (event.key === "Enter" || event.key === " ") {
      refocus.current = now !== last && !captions[now]?.absent;
      onOpen(now);
    } else return;
    event.preventDefault();
  };
  const place = (i: number) => (i === last ? { right: 0 } : i < 2 ? { left: i * step } : { left: (i + 0.5) * step, transform: "translateX(-50%)" });
  const caption = captions[now];
  return (
    <div
      ref={box}
      className="matrix-axis"
      role="slider"
      tabIndex={0}
      aria-label="近 30 夜，左右键选一夜，回车打开"
      aria-valuemin={0}
      aria-valuemax={last}
      aria-valuenow={now}
      aria-valuetext={caption ? nightCaption(caption, monthDay(caption.date)) : monthDay(dates[now])}
      style={{ marginLeft: left }}
      onKeyDown={onKeyDown}
      onBlur={() => onPoint(null)}
      {...handlers}
    >
      {labels.map((i) => (
        <span key={i} data-off={(at !== null && Math.abs(at - i) < 3) || undefined} style={place(i)}>
          {short(i)}
        </span>
      ))}
      {at !== null && (
        <b style={at > last - 2 ? { right: 0 } : place(at)}>{short(at)}</b>
      )}
    </div>
  );
}

const LEGEND: [text: string, night: Night, mark?: Mark][] = [
  ["待处理", "p1", "hot"],
  ["已挂起", "p1", "held"],
  ["P0", "p0"],
  ["P1", "p1"],
  ["P2", "p2"],
  ["P3", "p3"],
  ["采集失败", "failed"],
  ["未评估", "unrated"],
  ["没有简报", "no-report"],
  ["正常", "ok"],
  ["没有数据", "absent"],
];

function Legend({ word }: { word: string }) {
  return (
    <ul className="matrix-key" aria-label="图例">
      {LEGEND.map(([text, night, mark]) => (
        <li key={text}>
          <svg width="13" height="13" aria-hidden="true">
            {night === "absent" ? <path className="cell-absent" d="M0 6.5h13" /> : <Cell night={night} mark={mark} dim={false} x={0.5} y={0.5} w={12} h={12} round={2.4} />}
          </svg>
          {mark === "hot" ? word + text : text}
        </li>
      ))}
    </ul>
  );
}
