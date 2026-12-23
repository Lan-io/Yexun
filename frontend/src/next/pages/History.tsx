import { useMemo, useState, type CSSProperties, type ReactNode } from "react";
import { Link, useSearchParams } from "react-router";
import { api, useResource } from "../../api/client";
import type { TimelinePayload } from "../../api/types";
import { monthDay } from "../lib/dates";
import { linePath } from "../lib/device";
import { EXTRA, filesOf, historyNights, periodText, rateFloor, recordsOf, type HistoryNight } from "../lib/history";
import { HOME } from "../lib/sections";
import { roundDuration } from "../lib/units";
import { Loading, Missing } from "../parts/Notes";
import { Table, type Column } from "../parts/Table";
import { useNightAxis } from "../parts/useNightAxis";
import { useNext } from "../state";

const SPANS = [30, 90];
const FIRST = 10;

/** LAN-247: four figures on one date axis, and a line per night with its two files. */
export function History() {
  const { date, firstDay, fleet, latest } = useNext();
  const [params, setParams] = useSearchParams();
  const span = params.get("days") === "90" ? 90 : 30;
  const loaded = useResource<TimelinePayload>(date ? api.timeline(date, span) : null);
  // The figures of another night or span never stand under this heading.
  const timeline = loaded.data && loaded.data.end === date && loaded.data.series.length === span ? loaded.data : null;
  const nights = useMemo(() => {
    if (!timeline || !fleet.data) return null;
    const { basic, standard } = fleet.data.runs;
    const seconds = [basic?.duration_s, standard?.duration_s].filter((value): value is number => typeof value === "number");
    return historyNights({
      timeline,
      firstDay,
      listed: new Set(fleet.data.devices.filter((card) => card.enabled !== false).map((card) => card.device_id)),
      shownSeconds: seconds.length ? seconds.reduce((sum, value) => sum + value, 0) : null,
    });
  }, [timeline, fleet.data, firstDay]);

  const choose = (days: number) => {
    const next = new URLSearchParams(params);
    if (days === 30) next.delete("days");
    else next.set("days", String(days));
    setParams(next, { replace: true });
  };
  // Another night keeps the span chosen here.
  const open = (day: string) => {
    const next = new URLSearchParams(params);
    if (day === latest) next.delete("date");
    else next.set("date", day);
    setParams(next);
  };
  const failed = loaded.error ? loaded : fleet.error ? fleet : null;
  return (
    <>
      <header className="page-head history-head">
        <div>
          <h1>近 {span} 夜</h1>
          <p>{nights ? periodText(nights) : " "}</p>
        </div>
        <div className="segments" role="group" aria-label="时间范围">
          {SPANS.map((days) => (
            <button key={days} type="button" aria-pressed={days === span} onClick={() => choose(days)}>
              {days} 夜
            </button>
          ))}
        </div>
      </header>
      {failed?.error ? (
        <Missing what="历史" error={failed.error} onRetry={failed.retry} />
      ) : nights ? (
        <>
          <Figures key={`${date}/${span}`} nights={nights} onOpen={open} />
          <Records key={span} nights={nights} />
        </>
      ) : (
        <Loading what="历史" />
      )}
    </>
  );
}

const W = 600;
const H = 88;

function Figures({ nights, onOpen }: { nights: readonly HistoryNight[]; onOpen: (day: string) => void }) {
  const { end } = useNext();
  const last = nights.length - 1;
  const { axis, at, area } = useNightAxis(nights.length, (i) => {
    if (i !== last && !nights[i].before) onOpen(nights[i].date);
  });
  const shown = nights[at ?? last];
  const named = at !== null && at !== last ? at : null;
  const floor = rateFloor(nights);
  const rates = nights.map((night) => night.rate);
  const known = rates.filter((rate): rate is number => rate !== null);
  const topRisky = Math.max(1, ...nights.map((night) => night.risky ?? 0));
  const topTotal = Math.max(1, ...nights.map((night) => night.collected?.total ?? 0));
  const topSeconds = Math.max(1, ...nights.map((night) => night.seconds ?? 0));
  const [minutes, unit] = shown.seconds === null ? ["—", ""] : roundDuration(shown.seconds);
  // Dates near the pointed one would run into it.
  const room = Math.ceil(nights.length / 5);
  const ticks = [0, Math.floor(nights.length / 2), last];
  return (
    <div className="history" data-dense={nights.length > 30 || undefined} style={{ "--n": nights.length } as CSSProperties}>
      <div className="history-area" {...area}>
        {at !== null && <i className="history-beam" style={{ "--at": at } as CSSProperties} aria-hidden="true" />}
        <Row name="健康设备率" value={shown.rate} unit="%">
          <div
            className="plot"
            role="img"
            aria-label={known.length ? `健康设备率近 ${nights.length} 夜最低 ${Math.min(...known)}%，最高 ${Math.max(...known)}%` : "健康设备率没有数据"}
          >
            <svg viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="none" aria-hidden="true">
              <path className="base" d={`M0 4H${W}M0 ${H - 4}H${W}`} />
              <path className="value" d={linePath(rates.map((rate) => (rate === null ? null : rate - floor)), 100 - floor, W, H)} />
            </svg>
            <span className="scale">100%</span>
            <span className="scale">{floor}%</span>
          </div>
        </Row>
        <Row name="有 P0–P2 风险的设备" value={shown.risky} unit=" 台">
          <Bars
            nights={nights}
            label={`有 P0–P2 风险的设备，${end} ${nights[last].risky ?? "没有简报"}${nights[last].risky === null ? "" : " 台"}，最多 ${topRisky} 台`}
            draw={({ levels }) =>
              levels?.map((count, i) => count > 0 && <u key={i} data-level={`p${i}`} style={{ height: `${(count / topRisky) * 90}%` }} />)
            }
            known={(night) => night.levels !== null}
          />
        </Row>
        <Row name="采集成功" value={shown.collected?.ok ?? null} unit={shown.collected ? `/${shown.collected.total}` : ""} low>
          <Bars
            nights={nights}
            label={`采集成功，不满的夜晚：${shortNights(nights)}`}
            draw={({ collected }) =>
              collected && (
                <>
                  <u style={{ height: `${(collected.ok / topTotal) * 84}%` }} />
                  {collected.ok < collected.total && <u data-miss="" style={{ height: `max(5px, ${((collected.total - collected.ok) / topTotal) * 84}%)` }} />}
                </>
              )
            }
            known={(night) => night.collected !== null}
          />
        </Row>
        <Row name="巡检用时" value={shown.seconds === null ? null : minutes} unit={` ${unit}`} low>
          <Bars
            nights={nights}
            dark
            label={`巡检用时，${end} ${minutes} ${unit}`}
            draw={({ seconds }) => seconds !== null && <u style={{ height: `${Math.max(3, (seconds / topSeconds) * 94)}%` }} />}
            known={(night) => night.seconds !== null}
          />
        </Row>
        <div className="history-row history-foot" aria-hidden="true">
          <span />
          <div ref={axis} className="history-axis">
            {ticks.map((i) => (
              <span key={i} style={{ left: `${((i + 0.5) / nights.length) * 100}%` }} data-at={i === 0 ? "start" : i === last ? "end" : undefined} hidden={named !== null && Math.abs(named - i) < room}>
                {i === last ? end : monthDay(nights[i].date)}
              </span>
            ))}
            {named !== null && <b style={{ left: `clamp(24px, ${((named + 0.5) / nights.length) * 100}%, calc(100% - 24px))` }}>{monthDay(shown.date)}</b>}
          </div>
        </div>
      </div>
      <p className="sr" role="status">
        {named !== null ? `${monthDay(shown.date)}，健康设备率 ${shown.rate ?? "—"}%` : ""}
      </p>
      <details className="history-more">
        <summary>更多数字：风险条目、告警、配置和时钟</summary>
        <div>
          {EXTRA.map(({ name, value }) => {
            const values = nights.map((night) => (night.hasReport ? (value(night.point) ?? null) : null));
            const top = Math.max(1, ...values.map((v) => v ?? 0));
            return (
              <Row key={name} name={name} value={values[last]} unit="" small>
                <Bars
                  nights={nights}
                  dark
                  label={`${name}，${end} ${values[last] ?? "没有简报"}，最多 ${top}`}
                  draw={(night, i) => values[i] !== null && <u title={`${monthDay(night.date)} ${values[i]}`} style={{ height: `${values[i] ? Math.max(6, ((values[i] ?? 0) / top) * 94) : 0}%` }} />}
                  known={(_, i) => values[i] !== null}
                />
              </Row>
            );
          })}
          <p className="history-why">没有列每夜恢复数：简报把当夜没读到的项目也算作恢复，而风险页写「未确认」。</p>
        </div>
      </details>
    </div>
  );
}

function shortNights(nights: readonly HistoryNight[]): string {
  const short = nights.filter((night) => night.collected && night.collected.ok < night.collected.total);
  return short.length ? short.map((night) => `${monthDay(night.date)} ${night.collected?.ok}/${night.collected?.total}`).join("、") : "无";
}

function Row({ name, value, unit, low, small, children }: { name: string; value: number | string | null; unit: string; low?: boolean; small?: boolean; children: ReactNode }) {
  return (
    <div className="history-row" data-low={low || undefined} data-small={small || undefined}>
      <div>
        <strong>
          {value ?? "—"}
          {value !== null && unit && <small>{unit}</small>}
        </strong>
        <span>{name}</span>
      </div>
      {children}
    </div>
  );
}

/** One column per night. A night the figure is not known for is dotted; before the first data it stays blank. */
function Bars({
  nights,
  draw,
  known,
  label,
  dark,
}: {
  nights: readonly HistoryNight[];
  draw: (night: HistoryNight, i: number) => ReactNode;
  known: (night: HistoryNight, i: number) => boolean;
  label: string;
  dark?: boolean;
}) {
  return (
    <div className="plot bars" role="img" aria-label={label} data-dark={dark || undefined}>
      {nights.map((night, i) => (
        <span key={night.date}>{known(night, i) ? draw(night, i) : !night.before && <u data-unknown="" />}</span>
      ))}
    </div>
  );
}

function Records({ nights }: { nights: readonly HistoryNight[] }) {
  const { access, days, latest } = useNext();
  const [all, setAll] = useState(false);
  const records = useMemo(() => recordsOf(nights), [nights]);
  const byDate = useMemo(() => new Map(days.map((day) => [day.date, day])), [days]);
  const columns: Column<HistoryNight>[] = [
    {
      key: "date",
      head: "日期",
      cell: (night) => (
        <Link className="record-date" to={`${HOME}${night.date === latest ? "" : `?date=${night.date}`}`} title="打开这一夜的总览">
          {monthDay(night.date)}
        </Link>
      ),
    },
    { key: "rate", head: "健康设备率", label: "健康设备率", right: true, cell: (night) => (night.rate === null ? "—" : `${night.rate}%`) },
    { key: "risky", head: "P0–P2 设备", label: "P0–P2 设备", right: true, cell: (night) => night.risky ?? "—" },
    { key: "ok", head: "采集成功", label: "采集成功", right: true, cell: (night) => (night.collected ? `${night.collected.ok}/${night.collected.total}` : "—") },
    { key: "time", head: "用时", label: "用时", right: true, cell: (night) => (night.seconds === null ? "—" : roundDuration(night.seconds).join(" ")) },
    {
      key: "files",
      head: access.canDownload ? "下载" : "简报",
      label: access.canDownload ? "下载" : "简报",
      right: true,
      cell: (night) => <Files date={night.date} canDownload={access.canDownload} files={filesOf(byDate.get(night.date))} />,
    },
  ];
  const rest = records.length > FIRST && !all;
  return (
    <section>
      <h2 className="section-title">每夜记录</h2>
      <Table caption="每夜记录" columns={columns} rows={rest ? records.slice(0, FIRST) : records} rowKey={(night) => night.date} />
      {rest && (
        <p className="record-more">
          <button type="button" className="btn" onClick={() => setAll(true)}>
            显示全部 {records.length} 夜
          </button>
        </p>
      )}
    </section>
  );
}

function Files({ date, canDownload, files }: { date: string; canDownload: boolean; files: ReturnType<typeof filesOf> }) {
  if (!canDownload) return <span className="quiet">{files.report ? "已生成" : "未生成"}</span>;
  return (
    <span className="downloads">
      {files.report ? (
        <a href={api.export("daily_inspection.html", date)} aria-label={`下载 ${monthDay(date)} 拂晓简报`}>
          拂晓简报
        </a>
      ) : (
        <span className="quiet">简报未生成</span>
      )}
      {files.register === "yes" ? (
        <a href={api.export("registration.xlsx", date)} aria-label={`下载 ${monthDay(date)} 登记表`}>
          登记表
        </a>
      ) : (
        <span className="quiet">{files.register === "withheld" ? "登记表不发布" : "无登记表"}</span>
      )}
    </span>
  );
}
