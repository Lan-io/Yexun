import { useMemo, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router";
import { api } from "../../api/client";
import { formatDiffParam, parseDiffParam } from "../../lib/backups";
import { bandLabel, backupHead, backupLines, countOf, FILTER_NAME, FILTERS, filterOf, hasChange, SQUARE_LEGEND, SQUARE_TEXT, type BackupFilter, type BackupLine } from "../lib/backups";
import { addDays, monthDay } from "../lib/dates";
import { HOME } from "../lib/sections";
import { sizeText } from "../lib/units";
import { Loading, Missing } from "../parts/Notes";
import { NightsAxis } from "../parts/Nights";
import { useBackupMonths } from "../parts/useBackupMonths";
import { useNext } from "../state";
import { Baseline } from "./backups/Baseline";
import { Difference } from "./backups/Difference";

const NIGHTS = 30;

/** LAN-247: who was backed up, what changed on which night, and the baseline check. */
export function Backups() {
  const { date } = useNext();
  const dates = useMemo(() => (date ? Array.from({ length: NIGHTS }, (_, i) => addDays(date, i - NIGHTS + 1)) : []), [date]);
  const { months, error, retry } = useBackupMonths(dates);
  if (error) return <Missing what="配置备份" error={error} onRetry={retry} />;
  if (!months || !date) return <Loading what="配置备份" />;
  return (
    <>
      <Night dates={dates} lines={backupLines(months, dates)} />
      <Baseline date={date} />
    </>
  );
}

function Night({ dates, lines }: { dates: readonly string[]; lines: readonly BackupLine[] }) {
  const { access, demo, end, link, word } = useNext();
  const [filter, setFilter] = useState<BackupFilter | "">("");
  const [params, setParams] = useSearchParams();
  const list = useRef<HTMLDivElement>(null);
  const open = parseDiffParam(params.get("diff"));
  const canDownload = access.canDownload && !demo;
  const choose = (id: string, day: string | null) => {
    const next = new URLSearchParams(params);
    if (day) next.set("diff", formatDiffParam({ deviceId: id, date: day }));
    else next.delete("diff");
    setParams(next, { replace: true });
  };
  const close = (id: string, day: string) => {
    choose(id, null);
    requestAnimationFrame(() => list.current?.querySelector<HTMLElement>(`[data-square="${CSS.escape(`${id}@${day}`)}"]`)?.focus());
  };

  const head = backupHead(lines, word);
  const shownFilter = filter && countOf(lines, filter) ? filter : "";
  const rows = shownFilter ? lines.filter((line) => filterOf(line.last) === shownFilter) : lines;
  const names = FILTERS.filter((name) => name === "missing" || name === "changed" || name === "same" || countOf(lines, name) > 0);
  const anyChange = lines.some((line) => line.squares.some(hasChange));
  return (
    <>
      <header className="page-head">
        <h1>{head.title}</h1>
        {head.text && <p>{head.text}</p>}
      </header>
      <div className="filters backup-filters">
        <div className="segments" role="group" aria-label={`按${word}状态筛选`}>
          <button type="button" aria-pressed={shownFilter === ""} onClick={() => setFilter("")}>
            全部 <span>{lines.length}</span>
          </button>
          {names.map((name) => (
            <button key={name} type="button" aria-pressed={shownFilter === name} disabled={countOf(lines, name) === 0} onClick={() => setFilter(name)}>
              {FILTER_NAME[name]} <span>{countOf(lines, name)}</span>
            </button>
          ))}
        </div>
        <p className="quiet">
          {[anyChange && "点有变化的格子看改了什么", demo && access.canDownload && "演示环境不提供下载"].filter(Boolean).join("。")}
        </p>
      </div>
      <div ref={list} className="backups" data-download={canDownload || undefined}>
        <div className="backup backup-head" aria-hidden="true">
          <span>设备</span>
          <NightsAxis dates={dates} end={end} />
          <span>状态</span>
          <span className="right backup-size">大小</span>
          {canDownload && <span />}
        </div>
        <ul>
          {rows.map((line) => {
            const at = open?.deviceId === line.id ? dates.indexOf(open.date) : -1;
            return (
              <li key={line.id}>
                <div className="backup">
                  <Link className="backup-name device-name" to={link(`${HOME}/device/${line.id}`)}>
                    <b>{line.name}</b>
                    <span>{line.ip}</span>
                  </Link>
                  <div className="squares" role="group" aria-label={bandLabel(line, dates, end)}>
                    {line.squares.map((square, i) => {
                      const title = `${monthDay(dates[i])} ${SQUARE_TEXT[square]}`;
                      if (!hasChange(square)) return <i key={dates[i]} data-square-state={square} title={title} />;
                      return (
                        <button
                          key={dates[i]}
                          type="button"
                          data-square={`${line.id}@${dates[i]}`}
                          data-square-state={square}
                          aria-expanded={i === at}
                          aria-label={`${line.name} ${title}，查看对比`}
                          title={title}
                          onClick={() => choose(line.id, i === at ? null : dates[i])}
                        />
                      );
                    })}
                  </div>
                  <span className="backup-state" data-state={filterOf(line.last)}>
                    {SQUARE_TEXT[line.last]}
                  </span>
                  <span className="right quiet backup-size">{sizeText(line.cell?.bytes)}</span>
                  {canDownload && (
                    <span className="right">
                      {line.cell?.downloadable && (
                        <a className="download" href={api.backupFile(line.cell.date, line.id)} download={`${line.id}_${line.cell.date}.cfg`} aria-label={`下载 ${line.name} ${monthDay(line.cell.date)} 的配置`}>
                          下载
                        </a>
                      )}
                    </span>
                  )}
                </div>
                {at >= 0 && <Difference key={dates[at]} line={line} day={dates[at]} square={line.squares[at]} canDownload={canDownload && Boolean(line.cells[at]?.downloadable)} onClose={() => close(line.id, dates[at])} />}
              </li>
            );
          })}
        </ul>
      </div>
      <ul className="legend" aria-label="图例">
        {SQUARE_LEGEND.map(([square, text]) => (
          <li key={square}>
            <i data-square-state={square} aria-hidden="true" />
            {text}
          </li>
        ))}
      </ul>
    </>
  );
}
