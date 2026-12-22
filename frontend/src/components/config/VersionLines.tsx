import { useMemo, useRef, useState } from "react";
import type { CSSProperties, KeyboardEvent } from "react";
import { Link } from "react-router";
import type { BackupDevice } from "../../api/types";
import { computeRowModel, formatDelta, monthDayZh, moveFocus, statusText, type GridKey } from "../../lib/backups";
import { weekday } from "../../lib/format";
import { splitHost } from "../../lib/ledger";
import { useMore } from "../More";

const KEYS = new Set(["ArrowLeft", "ArrowRight", "ArrowUp", "ArrowDown", "Home", "End"]);

/** One line per device: it runs on while the configuration stays the same and breaks where it changed. */
export function VersionLines({
  dates,
  today,
  current,
  devices: all,
  selected,
  onSelect,
  to,
}: {
  dates: string[];
  today: string;
  current: string;
  devices: BackupDevice[];
  /** "<id>@<date>" */
  selected: string | null;
  onSelect: (deviceId: string, date: string) => void;
  to: (id: string) => string;
}) {
  const ref = useRef<HTMLDivElement>(null);
  const [n, more] = useMore(all.length, 40, "台", all.findIndex((d) => d.device_id === selected?.split("@")[0]));
  const devices = useMemo(() => all.slice(0, n), [all, n]);
  const [focus, setFocus] = useState({ row: 0, col: Math.max(0, dates.indexOf(current)) });
  const models = useMemo(() => devices.map((d) => computeRowModel(d.days)), [devices]);
  const at = { row: Math.min(focus.row, devices.length - 1), col: Math.min(focus.col, dates.length - 1) };
  // The night a picked change could go back to.
  const [pickedId, pickedDate] = (selected ?? "@").split("@");
  const picked = devices.find((d) => d.device_id === pickedId)?.days.find((c) => c.date === pickedDate);
  const back = picked?.status === "changed" ? picked.previous_date : null;
  const onKey = (e: KeyboardEvent<HTMLDivElement>) => {
    if (!KEYS.has(e.key) || !(e.target as HTMLElement).dataset.pos) return;
    e.preventDefault();
    const next = moveFocus(at, e.key as GridKey, devices.length, dates.length);
    setFocus(next);
    ref.current?.querySelector<HTMLElement>(`[data-pos="${next.row}-${next.col}"]`)?.focus();
  };
  return (
    <>
    <div className="yx-lines" ref={ref} role="grid" aria-label="每台设备每夜的配置，方向键移动，回车查看" style={{ "--n": dates.length } as CSSProperties} onKeyDown={onKey}>
      <div role="row" className="yx-lrow yx-lhead">
        <span role="columnheader">设备</span>
        <div className="yx-lcells" role="presentation">
          {dates.map((d) => (
            <span key={d} role="columnheader" data-on={d === current || undefined} title={`${d} ${weekday(d)}`}>
              {Number(d.slice(8))}
            </span>
          ))}
        </div>
        <span role="columnheader" className="yx-n">
          改动
        </span>
      </div>
      {devices.map((dev, r) => {
        const { lead, tail } = splitHost(dev.hostname ?? dev.device_id);
        return (
          <div role="row" className="yx-lrow" key={dev.device_id}>
            <span role="rowheader">
              <Link className="yx-host" to={to(dev.device_id)}>
                <span>{lead}</span>
                <b>{tail}</b>
              </Link>
            </span>
            <div className="yx-lcells" role="presentation">
              {dev.days.map((cell, c) => {
                const id = `${dev.device_id}@${cell.date}`;
                const said = statusText(cell, today);
                return (
                  <span role="gridcell" key={cell.date}>
                    <button
                      type="button"
                      data-pos={`${r}-${c}`}
                      data-k={cell.status}
                      data-weak={cell.basis === "bytes" || undefined}
                      data-left={models[r][c].linkLeft || undefined}
                      data-right={models[r][c].linkRight || undefined}
                      data-back={(dev.device_id === pickedId && cell.date === back) || undefined}
                      tabIndex={at.row === r && at.col === c ? 0 : -1}
                      aria-pressed={selected === id}
                      aria-disabled={cell.status === "none" || undefined}
                      aria-label={`${dev.hostname ?? dev.device_id} ${monthDayZh(cell.date)} ${said}`}
                      title={`${monthDayZh(cell.date)} ${weekday(cell.date)}　${said}${cell.status === "changed" && cell.delta_bytes !== null ? `，${formatDelta(cell.delta_bytes)}` : ""}`}
                      onFocus={() => setFocus({ row: r, col: c })}
                      onClick={() => cell.status !== "none" && onSelect(dev.device_id, cell.date)}
                    >
                      <i />
                    </button>
                  </span>
                );
              })}
            </div>
            <span role="gridcell" className="yx-n" data-zero={!dev.month_changes || undefined}>
              {dev.month_changes}
            </span>
          </div>
        );
      })}
    </div>
    {more}
    </>
  );
}
