import { useEffect, useMemo, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router";
import { api, useResource } from "../../api/client";
import type { TimelinePayload } from "../../api/types";
import { formatDiffParam } from "../../lib/backups";
import { askedChange, backupHead, backupLines, bandLabel, countOf, FILTER_NAME, FILTERS, filterOf, hasChange, latestChange, SQUARE_LEGEND, SQUARE_TEXT, type BackupFilter, type BackupLine } from "../lib/backups";
import { addDays, monthDay } from "../lib/dates";
import { newcomers } from "../lib/nights";
import { HOME } from "../lib/sections";
import { sizeText } from "../lib/units";
import { Icon } from "../parts/Icon";
import { Loading, Missing } from "../parts/Notes";
import { NightsAxis } from "../parts/Nights";
import { useBackupMonths } from "../parts/useBackupMonths";
import { useEdgeLight } from "../parts/useEdgeLight";
import { useNext } from "../state";
import { Baseline } from "./backups/Baseline";
import { Difference } from "./backups/Difference";

const NIGHTS = 30;

/** LAN-247, on the board since LAN-258: every backup of 30 nights as one wall, one change read beside it, then the baseline. */
export function Backups() {
  const { date } = useNext();
  const dates = useMemo(() => (date ? Array.from({ length: NIGHTS }, (_, i) => addDays(date, i - NIGHTS + 1)) : []), [date]);
  const { months, error, retry } = useBackupMonths(dates);
  const { data: timeline } = useResource<TimelinePayload>(date ? api.timeline(date, NIGHTS) : null);
  const lines = useMemo(() => (months ? backupLines(months, dates, newcomers(timeline?.end === date ? timeline : null)) : null), [months, dates, timeline, date]);
  const page = useRef<HTMLDivElement>(null);
  useEdgeLight(page, lines !== null);
  if (error) return <Missing what="配置备份" error={error} onRetry={retry} />;
  if (!lines || !date) return <Loading what="配置备份" />;
  return (
    <div className="board" ref={page}>
      <Nights dates={dates} lines={lines} />
      <Baseline date={date} />
    </div>
  );
}

function Nights({ dates, lines }: { dates: readonly string[]; lines: readonly BackupLine[] }) {
  const { access, demo, end, link, word } = useNext();
  const [filter, setFilter] = useState<BackupFilter | "">("");
  const [params, setParams] = useSearchParams();
  const list = useRef<HTMLElement>(null);
  const read = useRef<HTMLDivElement>(null);
  const canDownload = access.canDownload && !demo;

  // The change in the address; without one the newest: there is always one to read, as long as there was one.
  const asked = askedChange(params.get("diff"), lines, dates);
  const lost = asked && "why" in asked ? asked.why : "";
  const newest = useMemo(() => latestChange(lines), [lines]);
  const shown = asked === null ? newest : "why" in asked ? null : asked;

  // Where the change stands below the wall, go there.
  const toRead = () => {
    if (read.current && list.current && read.current.offsetTop > list.current.offsetTop) read.current.scrollIntoView({ block: "start" });
  };
  // From 「没有找到」 to a change: it is only there after the next drawing, and the button that was pressed is gone.
  const coming = useRef(false);
  useEffect(() => {
    if (!coming.current || !read.current) return;
    coming.current = false;
    if (document.activeElement === document.body) read.current.focus({ preventScroll: true });
    toRead();
  });

  const choose = (id: string, day: string) => {
    const next = new URLSearchParams(params);
    next.set("diff", formatDiffParam({ deviceId: id, date: day }));
    setParams(next, { replace: true });
    if (read.current) toRead();
    else coming.current = true;
  };
  const latest = () => {
    const next = new URLSearchParams(params);
    next.delete("diff");
    setParams(next, { replace: true });
    coming.current = true;
  };
  const back = () => {
    const square = shown && list.current?.querySelector<HTMLElement>(`[data-square="${CSS.escape(`${shown.line.id}@${dates[shown.at]}`)}"]`);
    if (square) square.focus();
    else list.current?.scrollIntoView({ block: "start" });
  };

  const head = backupHead(lines, word);
  const shownFilter = filter && countOf(lines, filter) ? filter : "";
  const rows = shownFilter ? lines.filter((one) => filterOf(one.last) === shownFilter) : lines;
  const names = FILTERS.filter((name) => countOf(lines, name) > 0);
  const legend = SQUARE_LEGEND.filter(([square]) => lines.some((one) => one.squares.includes(square)));
  return (
    <>
      {lost && (
        <div className="backup-read" data-lost>
          <section className="pane diff-lost" role="status">
            <h2>没有找到这次变化</h2>
            <p>{lost}</p>
            {newest && (
              <button type="button" className="btn" onClick={latest}>
                看最近一次变化
              </button>
            )}
          </section>
        </div>
      )}
      <section className="pane backup-wall" data-alone={(!shown && !lost) || undefined} ref={list} aria-label="近 30 夜的备份">
        <header>
          <h1>
            <span>{head.title}</span>
            <strong className="num">
              {head.figure ? head.figure.done : "—"}
              {head.figure && <small>/{head.figure.total}</small>}
            </strong>
          </h1>
          {names.length > 1 && (
            <div className="segments" role="group" aria-label={`按${word}状态筛选`}>
              <button type="button" aria-pressed={shownFilter === ""} onClick={() => setFilter("")}>
                全部 <span>{lines.length}</span>
              </button>
              {names.map((name) => (
                <button key={name} type="button" aria-pressed={shownFilter === name} onClick={() => setFilter(name)}>
                  {FILTER_NAME[name]} <span>{countOf(lines, name)}</span>
                </button>
              ))}
            </div>
          )}
        </header>
        <div className="backups" data-download={canDownload || undefined}>
          <div className="backup backup-head" aria-hidden="true">
            <span />
            <NightsAxis dates={dates} end={end} />
            <span className="right">大小</span>
            {canDownload && <span />}
          </div>
          <ul>
            {rows.map((one) => (
              <li key={one.id} className="backup">
                <Link className="backup-name" to={link(`${HOME}/device/${one.id}`)} title={one.ip}>
                  {one.name}
                  <span> ({one.ip})</span>
                </Link>
                <div className="squares" role="group" aria-label={bandLabel(one, dates, end)}>
                  {one.squares.map((square, i) => {
                    const title = `${monthDay(dates[i])} ${SQUARE_TEXT[square]}`;
                    if (!hasChange(square)) return <i key={dates[i]} data-square-state={square} title={title} />;
                    return (
                      <button
                        key={dates[i]}
                        type="button"
                        data-square={`${one.id}@${dates[i]}`}
                        data-square-state={square}
                        aria-pressed={one.id === shown?.line.id && i === shown.at}
                        aria-label={`${one.name} ${title}，查看对比`}
                        title={title}
                        onClick={() => choose(one.id, dates[i])}
                      />
                    );
                  })}
                </div>
                {/* A backup that is there has a size; one that is not says so in its place. */}
                <span className="right">{one.last === "missing" || one.last === "none" ? <b>{FILTER_NAME[one.last]}</b> : sizeText(one.cell?.bytes)}</span>
                {canDownload &&
                  (one.cell?.downloadable ? (
                    <a
                      className="download"
                      href={api.backupFile(one.cell.date, one.id)}
                      download={`${one.id}_${one.cell.date}.cfg`}
                      aria-label={`下载 ${one.name} ${monthDay(one.cell.date)} 的配置`}
                      title={`下载 ${monthDay(one.cell.date)} 的配置`}
                    >
                      <Icon name="collect" />
                    </a>
                  ) : (
                    <span />
                  ))}
              </li>
            ))}
          </ul>
        </div>
        <footer>
          <ul className="legend" aria-label="图例">
            {legend.map(([square, text]) => (
              <li key={square}>
                <i data-square-state={square} aria-hidden="true" />
                {text}
              </li>
            ))}
          </ul>
          {demo && access.canDownload && <p className="quiet">演示环境不提供下载</p>}
        </footer>
      </section>
      {shown && (
        <div className="backup-read" ref={read} tabIndex={-1}>
          <Difference
            key={`${shown.line.id}@${dates[shown.at]}`}
            line={shown.line}
            day={dates[shown.at]}
            square={shown.line.squares[shown.at]}
            canDownload={canDownload && Boolean(shown.line.cells[shown.at]?.downloadable)}
            onBack={back}
          />
        </div>
      )}
    </>
  );
}
