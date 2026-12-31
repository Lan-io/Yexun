import { useCallback, useEffect, useMemo, useRef, useState, type CSSProperties, type KeyboardEvent as ReactKey, type ReactNode } from "react";
import { Link, useSearchParams } from "react-router";
import { api, useResource } from "../../api/client";
import type { TimelinePayload } from "../../api/types";
import { monthDay } from "../lib/dates";
import { EXTRA, filesOf, heldLevels, historyNights, periodText, rateFloor, recordsOf, type HistoryNight } from "../lib/history";
import { historyShortcut, shortcutState, showFocus } from "../lib/keys";
import { deviceDetailPath, deviceParam } from "../lib/loop";
import { buildOverview } from "../lib/overview";
import { HOME } from "../lib/sections";
import { durationText } from "../lib/units";
import { Duration } from "../parts/Duration";
import { Curve } from "../parts/Figure";
import { Loading, Missing } from "../parts/Notes";
import { Table, type Column } from "../parts/Table";
import { useEdgeLight } from "../parts/useEdgeLight";
import { useNightPick, type NightPick } from "../parts/useNightPick";
import { useNext } from "../state";

const SPANS = [30, 90];
const FIRST = 10;

/** LAN-247: four figures on one date axis, and a line per night with its two files. */
export function History() {
  const { date, firstDay, fleet, latest, link, setHistoryDays, word } = useNext();
  const [params, setParams] = useSearchParams();
  const deviceId = deviceParam(params.get("device"));
  const named = deviceId ? fleet.data?.devices.find((card) => card.device_id === deviceId) : undefined;
  const jump = useRef<HTMLAnchorElement>(null);
  const askedDevice = useRef("");
  const restore = useRef(false);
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
    if (days === 30) {
      next.delete("days");
      setHistoryDays(30);
    } else {
      next.set("days", String(days));
      setHistoryDays(90);
    }
    setParams(next, { replace: true });
  };
  // Another night keeps the span chosen here.
  const open = useCallback(
    (day: string) => {
      const next = new URLSearchParams(params);
      if (day === latest) next.delete("date");
      else next.set("date", day);
      setParams(next);
    },
    [params, latest, setParams],
  );
  const held = useMemo(() => (fleet.data && date === latest ? heldLevels(buildOverview(fleet.data, word).rows) : NONE), [fleet.data, date, latest, word]);
  const page = useRef<HTMLDivElement>(null);
  useEdgeLight(page);
  useEffect(() => {
    if (!deviceId || !jump.current || askedDevice.current === deviceId) return;
    askedDevice.current = deviceId;
    showFocus(jump.current);
  }, [deviceId, named]);
  const failed = loaded.error ? loaded : fleet.error ? fleet : null;
  return (
    <div className="board history" data-dense={span > 30 || undefined} style={{ "--n": span } as CSSProperties} ref={page}>
      <h1 className="sr">近 {span} 夜</h1>
      {deviceId && (
        <p className="history-device">
          {named ? (
            <Link className="btn small" ref={jump} to={link(deviceDetailPath(deviceId))}>
              查看 {named.hostname || deviceId}
            </Link>
          ) : (
            <span>清单里没有设备 {deviceId}</span>
          )}
        </p>
      )}
      {!failed && nights ? (
        <Nights key={`${date}/${span}`} nights={nights} held={held} onOpen={open} restore={restore} spans={<Spans span={span} onChoose={choose} />} />
      ) : (
        <section className="pane history-none">
          <Spans span={span} onChoose={choose} />
          {failed?.error ? <Missing what="历史" error={failed.error} onRetry={failed.retry} /> : <Loading what="历史" />}
        </section>
      )}
    </div>
  );
}

const NONE = [0, 0, 0];

function Spans({ span, onChoose }: { span: number; onChoose: (days: number) => void }) {
  return (
    <div className="segments" role="group" aria-label="时间范围">
      {SPANS.map((days) => (
        <button key={days} type="button" aria-pressed={days === span} onClick={() => onChoose(days)}>
          {days} 夜
        </button>
      ))}
    </div>
  );
}

/** Everything of the nights. A night pointed at in one of the figures is read in all of them. */
function Nights({ nights, held, onOpen, restore, spans }: { nights: readonly HistoryNight[]; held: readonly number[]; onOpen: (day: string) => void; restore: { current: boolean }; spans: ReactNode }) {
  const last = nights.length - 1;
  const [at, setAt] = useState<number | null>(null);
  const pick = useMemo<NightPick>(
    () => ({
      at,
      count: nights.length,
      onPoint: setAt,
      onOpen: (i) => {
        if (i !== last && !nights[i].before) onOpen(nights[i].date);
      },
    }),
    [at, nights, last, onOpen],
  );
  return (
    <>
      <Figures nights={nights} held={held} pick={pick} restore={restore} spans={spans} />
      <Records nights={nights} />
      <Extras nights={nights} at={at ?? last} />
    </>
  );
}

function Figures({ nights, held, pick, restore, spans }: { nights: readonly HistoryNight[]; held: readonly number[]; pick: NightPick; restore: { current: boolean }; spans: ReactNode }) {
  const { end } = useNext();
  const { at } = pick;
  const chart = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!restore.current) return;
    restore.current = false;
    showFocus(chart.current);
  });
  const onKeyDown = (event: ReactKey<HTMLDivElement>) => {
    if (event.target !== event.currentTarget) return;
    const action = historyShortcut(shortcutState(event.nativeEvent), "cell", at ?? -1, nights.length, event.key);
    if (action.kind !== "cell") return;
    event.preventDefault();
    if (action.open) {
      const night = nights[action.index];
      if (night && action.index !== nights.length - 1 && !night.before) restore.current = true;
      pick.onOpen(action.index);
      return;
    }
    pick.onPoint(action.index);
  };
  const last = nights.length - 1;
  const shown = nights[at ?? last];
  const named = at !== null && at !== last ? at : null;
  const rates = useMemo(() => nights.map((night) => night.rate), [nights]);
  const scale = useMemo<[number, number]>(() => [rateFloor(nights), 100], [nights]);
  const known = rates.filter((rate): rate is number => rate !== null);
  const topRisky = Math.max(4, ...nights.map((night) => night.risky ?? 0));
  const topTotal = Math.max(1, ...nights.map((night) => night.collected?.total ?? 0));
  const topSeconds = Math.max(1, ...nights.map((night) => night.seconds ?? 0));
  const lastTime = nights[last].seconds === null ? "—" : durationText(nights[last].seconds);
  // Dates near the pointed one would run into it.
  const room = Math.ceil(nights.length / 5);
  const ticks = [0, Math.floor(nights.length / 2), last];
  return (
    <div
      className="history-area"
      ref={chart}
      tabIndex={0}
      role="group"
      aria-keyshortcuts="ArrowLeft ArrowRight Home End Enter"
      aria-label={`近 ${nights.length} 夜。方向键选择日期，Home 和 End 到两端，Enter 打开这一夜。`}
      onKeyDown={onKeyDown}
    >
      <section className="pane history-rate">
        <div className="history-row">
          <Reading name="健康设备率" value={shown.rate} unit="%" note={periodText(nights)} />
          <div className="history-curve">
            <span className="scale">100%</span>
            <span className="scale">{scale[0]}%</span>
            <Curve
              values={rates}
              none={known.length ? "" : "没有简报，算不出健康设备率"}
              pick={pick}
              label={`健康设备率近 ${nights.length} 夜最低 ${Math.min(...known)}%，最高 ${Math.max(...known)}%`}
              range={scale}
            />
          </div>
        </div>
        {spans}
      </section>
      <section className="pane history-rows">
        <div className="history-row" data-row="risky">
          <Reading name="有 P0–P2 风险的设备" value={shown.risky} unit=" 台" />
          <Bars
            nights={nights}
            pick={pick}
            label={`有 P0–P2 风险的设备，${end} ${nights[last].risky ?? "没有简报"}${nights[last].risky === null ? "" : " 台"}，最多 ${topRisky} 台`}
            style={{ "--top": topRisky } as CSSProperties}
            draw={({ levels }, i) => levels && <Devices levels={levels} held={i === last ? held : NONE} />}
            known={(night) => night.levels !== null}
          />
        </div>
        <div className="history-row" data-row="collected">
          <Reading name="采集成功" value={shown.collected?.ok ?? null} unit={shown.collected ? `/${shown.collected.total}` : ""} />
          <Bars
            nights={nights}
            pick={pick}
            label={`采集成功，不满的夜晚：${shortNights(nights)}`}
            draw={({ collected }) =>
              collected && (
                <>
                  <u style={{ height: `${(collected.ok / topTotal) * 80}%` }} />
                  {collected.ok < collected.total && <u data-miss="" style={{ height: `max(6px, ${((collected.total - collected.ok) / topTotal) * 80}%)` }} />}
                </>
              )
            }
            known={(night) => night.collected !== null}
          />
        </div>
        <div className="history-row" data-row="time">
          <Reading name="巡检用时" value={shown.seconds === null ? null : <Duration seconds={shown.seconds} />} unit="" />
          <Bars
            nights={nights}
            pick={pick}
            label={`巡检用时，${end} ${lastTime}`}
            draw={({ seconds }) => seconds !== null && <u style={{ height: `${Math.max(3, (seconds / topSeconds) * 94)}%` }} />}
            known={(night) => night.seconds !== null}
          />
        </div>
        <div className="history-row history-foot" aria-hidden="true">
          <span />
          <div className="history-axis">
            {ticks.map((i) => (
              <span key={i} style={{ left: `${((i + 0.5) / nights.length) * 100}%` }} data-at={i === 0 ? "start" : i === last ? "end" : undefined} hidden={named !== null && Math.abs(named - i) < room}>
                {i === last ? end : monthDay(nights[i].date)}
              </span>
            ))}
            {named !== null && <b style={{ left: `clamp(24px, ${((named + 0.5) / nights.length) * 100}%, calc(100% - 24px))` }}>{monthDay(shown.date)}</b>}
          </div>
        </div>
      </section>
      <p className="sr" role="status">
        {named !== null ? `${monthDay(shown.date)}，健康设备率 ${shown.rate ?? "—"}%` : ""}
      </p>
    </div>
  );
}

/** One brick per device, the worst at the bottom. Devices that are on hold altogether are striped. */
function Devices({ levels, held }: { levels: readonly number[]; held: readonly number[] }) {
  return levels.map((count, level) => Array.from({ length: count }, (_, i) => <u key={`${level}/${i}`} data-level={`p${level}`} data-held={i >= count - held[level] || undefined} />));
}

/** What the reports count beyond the four figures, one line each. */
function Extras({ nights, at }: { nights: readonly HistoryNight[]; at: number }) {
  const { end } = useNext();
  const last = nights.length - 1;
  return (
    <section className="pane history-more">
      <h2>更多数字</h2>
      {EXTRA.map(({ name, value }) => {
        const values = nights.map((night) => (night.hasReport ? (value(night.point) ?? null) : null));
        const top = Math.max(1, ...values.map((v) => v ?? 0));
        return (
          <div className="history-row" key={name}>
            <span>{name}</span>
            <Bars
              nights={nights}
              label={`${name}，${end} ${values[last] ?? "没有简报"}，最多 ${top}`}
              draw={(night, i) => values[i] !== null && <u title={`${monthDay(night.date)} ${values[i]}`} style={{ height: `${values[i] ? Math.max(8, ((values[i] ?? 0) / top) * 94) : 0}%` }} />}
              known={(_, i) => values[i] !== null}
            />
            <strong className="num">{values[at] ?? "—"}</strong>
          </div>
        );
      })}
    </section>
  );
}

function shortNights(nights: readonly HistoryNight[]): string {
  const short = nights.filter((night) => night.collected && night.collected.ok < night.collected.total);
  return short.length ? short.map((night) => `${monthDay(night.date)} ${night.collected?.ok}/${night.collected?.total}`).join("、") : "无";
}

function Reading({ name, value, unit, note }: { name: string; value: ReactNode; unit: string; note?: string }) {
  return (
    <div className="history-reading">
      <strong className="num">
        {value ?? "—"}
        {value !== null && unit && <small>{unit}</small>}
      </strong>
      <span>{name}</span>
      {note && <span>{note}</span>}
    </div>
  );
}

/** One column per night. A night the figure is not known for is dotted; before the first data it stays blank. */
function Bars({
  nights,
  draw,
  known,
  label,
  pick,
  style,
}: {
  nights: readonly HistoryNight[];
  draw: (night: HistoryNight, i: number) => ReactNode;
  known: (night: HistoryNight, i: number) => boolean;
  label: string;
  /** Left out where a night cannot be pointed at. */
  pick?: NightPick;
  style?: CSSProperties;
}) {
  const handlers = useNightPick(pick ?? IDLE);
  return (
    <div className="history-bars" role="img" aria-label={label} style={style} data-pick={pick ? "" : undefined} {...(pick && handlers)}>
      {nights.map((night, i) => (
        <span key={night.date} data-at={pick?.at === i || undefined}>
          {known(night, i) ? draw(night, i) : !night.before && <u data-unknown="" />}
        </span>
      ))}
    </div>
  );
}
const IDLE: NightPick = { at: null, count: 1, onPoint: () => {}, onOpen: () => {} };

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
        <Link className="record-date" data-date={night.date} to={`${HOME}${night.date === latest ? "" : `?date=${night.date}`}`} title="打开这一夜的总览">
          {monthDay(night.date)}
        </Link>
      ),
    },
    { key: "rate", head: "健康设备率", label: "健康设备率", right: true, cell: (night) => (night.rate === null ? "—" : `${night.rate}%`) },
    { key: "risky", head: "P0–P2 设备", label: "P0–P2 设备", right: true, cell: (night) => night.risky ?? "—" },
    { key: "ok", head: "采集成功", label: "采集成功", right: true, cell: (night) => (night.collected ? `${night.collected.ok}/${night.collected.total}` : "—") },
    { key: "time", head: "用时", label: "用时", right: true, cell: (night) => (night.seconds === null ? "—" : durationText(night.seconds)) },
    {
      key: "files",
      head: access.canDownload ? "下载" : "简报",
      label: access.canDownload ? "下载" : "简报",
      right: true,
      cell: (night) => <Files date={night.date} canDownload={access.canDownload} files={filesOf(byDate.get(night.date))} />,
    },
  ];
  const rest = records.length > FIRST && !all;
  const shown = rest ? records.slice(0, FIRST) : records;
  const box = useRef<HTMLElement>(null);
  const cursor = useRef(-1);
  const [current, setCurrent] = useState<string | null>(null);
  useEffect(() => {
    const onKey = (event: globalThis.KeyboardEvent) => {
      if (event.key !== "j" && event.key !== "k") return;
      const target = event.target;
      if (target instanceof Element && target.closest(".history-area")) return;
      if (target instanceof Element && target.closest("a, button, summary") && !target.closest(".history-records")) return;
      const links = [...(box.current?.querySelectorAll<HTMLAnchorElement>("a.record-date") ?? [])];
      let index = cursor.current;
      if (target instanceof Element) {
        const at = links.findIndex((item) => item === target || item.contains(target));
        if (at >= 0) index = at;
      }
      const action = historyShortcut(shortcutState(event), "list", index, links.length, event.key);
      if (action.kind !== "list") return;
      event.preventDefault();
      cursor.current = action.index;
      const row = links[action.index];
      setCurrent(row?.dataset.date ?? null);
      showFocus(row ?? null);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);
  return (
    <section className="pane history-records" ref={box} aria-keyshortcuts="j k">
      <h2>每夜记录</h2>
      <p className="history-keys">图表上方向键选择日期，Enter 打开。此表 j / k 上下移动，Enter 打开这一夜。</p>
      <Table caption="每夜记录" columns={columns} rows={shown} rowKey={(night) => night.date} current={current} />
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
