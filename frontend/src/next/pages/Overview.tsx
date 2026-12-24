import { useCallback, useEffect, useMemo, useRef, useState, type MutableRefObject, type RefObject } from "react";
import { Link } from "react-router";
import { api, useResource } from "../../api/client";
import type { FleetPayload, TimelinePayload } from "../../api/types";
import { batchNotice, batchOpen } from "../lib/batch";
import { batchStages, firstRow, leadText, lengthOf, loadsOf, openRound, runOf, stepsOf, type Trend } from "../lib/board";
import { monthDay } from "../lib/dates";
import { historyNights } from "../lib/history";
import { still } from "../lib/motion";
import { bandsOf } from "../lib/nights";
import { blocksOf, buildOverview, GROUPS, groupName, headline, inGroup, isKind, kindsOf, nightCaption, type Group } from "../lib/overview";
import { HOME } from "../lib/sections";
import { HoldDialog, type HoldAsk } from "../parts/HoldDialog";
import { Loading, Missing } from "../parts/Notes";
import { useNext } from "../state";
import { AiBox } from "./overview/AiBox";
import { Figures } from "./overview/Figures";
import { Focus } from "./overview/Focus";
import { Load } from "./overview/Load";
import { Matrix } from "./overview/Matrix";
import { RunBoard } from "./overview/RunBoard";
import { State } from "./overview/State";
import { Todo } from "./overview/Todo";
import type { NightPick } from "./overview/useNightPick";

interface Kept {
  group: Group | "";
  kind: string;
  /** The device picked by hand; without one the most urgent is shown. */
  device: string | null;
}

/** LAN-256: the night at a glance. What to handle and one device in full in the middle, the figures around it. */
export function Overview() {
  const { date, fleet } = useNext();
  // Kept here so that they outlive the change to another night.
  const refocus = useRef(false);
  const [kept, setKept] = useState<Kept>({ group: "", kind: "", device: null });
  if (fleet.error) return <Missing what="设备与风险" error={fleet.error} onRetry={fleet.retry} />;
  if (!fleet.data) return <Loading what="设备与风险" />;
  return <Night key={date} fleet={fleet.data} kept={kept} onKeep={setKept} refocus={refocus} />;
}

const NONE: never[] = [];

function Night({ fleet, kept, onKeep, refocus }: { fleet: FleetPayload; kept: Kept; onKeep: (next: Kept) => void; refocus: MutableRefObject<boolean> }) {
  const { access, date, end, firstDay, latest, pipeline, setDate, word } = useNext();
  const timeline = useResource<TimelinePayload>(date ? api.timeline(date, 30) : null);
  const view = useMemo(() => buildOverview(fleet, word), [fleet, word]);
  const bands = useMemo(() => (timeline.data ? bandsOf(timeline.data, firstDay) : []), [timeline.data, firstDay]);
  const dates = useMemo(() => timeline.data?.series.map((night) => night.date) ?? [], [timeline.data]);
  const nights = useMemo(() => new Map(bands.map((band) => [band.device_id, band.nights])), [bands]);
  const captions = useMemo(() => blocksOf(bands, dates, new Set(inGroup(view, "held").map((row) => row.id))), [bands, dates, view]);
  const length = useMemo(() => lengthOf(fleet, pipeline), [fleet, pipeline]);
  const trend: Trend = timeline.data ? "ok" : timeline.error ? "missing" : "loading";
  const running = date !== null && batchOpen(pipeline, date);
  const history = useMemo(() => {
    if (!timeline.data) return NONE;
    return historyNights({
      timeline: timeline.data,
      firstDay,
      listed: new Set(fleet.devices.filter((card) => card.enabled !== false).map((card) => card.device_id)),
      shownSeconds: length.both ? length.seconds : null,
    });
  }, [timeline.data, firstDay, fleet, length]);
  const loads = useMemo(() => loadsOf(view.rows), [view]);
  const run = useMemo(() => runOf(fleet, pipeline), [fleet, pipeline]);
  const steps = useMemo(() => stepsOf(batchStages(fleet, pipeline), fleet, pipeline), [fleet, pipeline]);

  // Pointing at a night in any chart shows its figures everywhere; the same night opens from all of them.
  const [at, setAt] = useState<number | null>(null);
  const last = dates.length - 1;
  const open = useCallback(
    (i: number) => {
      if (i !== last && captions[i] && !captions[i].absent) setDate(captions[i].date);
    },
    [last, captions, setDate],
  );
  const pick = useMemo<NightPick>(() => ({ at, count: Math.max(1, dates.length), onPoint: setAt, onOpen: open }), [at, dates.length, open]);

  const [ask, setAsk] = useState<HoldAsk | null>(null);
  const page = useRef<HTMLDivElement>(null);
  const stage = useRef<HTMLElement>(null);
  const show = useCallback(
    (id: string) => {
      onKeep({ ...kept, device: id });
      requestAnimationFrame(() => {
        const device = stage.current?.querySelector(".focus");
        // On a phone the device is longer than the screen: its name goes to the top.
        const tall = (device?.clientHeight ?? 0) > window.innerHeight * 0.8;
        device?.scrollIntoView({ behavior: still() ? "auto" : "smooth", block: tall ? "start" : "nearest" });
      });
    },
    [kept, onKeep],
  );
  useEdgeLight(page);

  const current = view.rows.find((row) => row.id === kept.device) ?? firstRow(view.rows);
  const kind = kindsOf(view.rows).includes(kept.kind) ? kept.kind : "";
  const groups = GROUPS.filter((group) => inGroup(view, group).length > 0);
  const group = groups.includes(kept.group as Group) ? kept.group : "";
  const ofKind = useMemo(() => view.rows.filter((row) => isKind(row, kind)), [view, kind]);
  const rows = useMemo(() => (group ? ofKind.filter((row) => row.group === group) : ofKind), [ofKind, group]);

  const warnings = fleet.analysis?.parse_warnings ?? NONE;
  const errors = fleet.holds?.errors ?? [];
  return (
    <div className="board" ref={page}>
      <Lead fleet={fleet} caption={at !== null && at !== last && captions[at] ? nightCaption(captions[at], monthDay(captions[at].date)) : ""} />
      {errors.length > 0 && <p className="board-warn">挂起清单有 {errors.length} 条没有读取：{errors.join("；")}。</p>}
      <Load loads={loads} onDevice={show} />
      <Figures
        view={view}
        length={length}
        open={openRound(fleet, pipeline)}
        running={running}
        trend={trend}
        nights={history}
        bars={run.bars}
        names={view.changed === null ? NONE : view.rows.filter((row) => row.card.backup?.status === "changed").map((row) => row.name)}
        pick={pick}
        onDevice={show}
      />
      <section className="pane centre" aria-label="待处理设备" ref={stage}>
        <Todo view={view} head={headline(view, word, running)} chosen={current?.id} onDevice={show} />
        {current && (
          <Focus
            key={current.id}
            row={current}
            view={view}
            nights={nights.get(current.id)}
            trend={trend}
            running={running}
            dates={dates}
            warnings={warnings}
            // A hold starts today, so it can only be set on the newest night.
            onHold={access.admin && date === latest ? setAsk : null}
          />
        )}
      </section>
      <div className="side">
        <State view={view} group={group} onGroup={(next) => onKeep({ ...kept, group: next })} />
        <AiBox hasReport={view.hasReport} onDevice={show} />
      </div>
      {timeline.error ? (
        <section className="pane matrix">
          <Missing what="近 30 夜" error={timeline.error} onRetry={timeline.retry} />
        </section>
      ) : (
        <Matrix
          rows={rows}
          nights={nights}
          dates={dates}
          captions={captions}
          end={end}
          word={word}
          chosen={current?.id}
          pick={pick}
          refocus={refocus}
          onDevice={show}
          filters={
            <div className="filters">
              <div className="segments" role="group" aria-label="按状态筛选">
                {(["", ...groups] as const).map((key) => (
                  <button key={key} type="button" aria-pressed={group === key} onClick={() => onKeep({ ...kept, group: key })}>
                    {key ? groupName(key, view.hasReport) : "全部"}
                    <span>{key ? ofKind.filter((row) => row.group === key).length : ofKind.length}</span>
                  </button>
                ))}
              </div>
              <select aria-label="设备角色" value={kind} onChange={(event) => onKeep({ ...kept, kind: event.target.value })}>
                <option value="">全部角色</option>
                {kindsOf(view.rows).map((name) => (
                  <option key={name}>{name}</option>
                ))}
              </select>
            </div>
          }
        />
      )}
      <RunBoard run={run} steps={steps} onDevice={show} />
      {ask && <HoldDialog ask={ask} onClose={() => setAsk(null)} />}
    </div>
  );
}

/** One sentence on the run of the night, or what the batch is doing or where it stopped. */
function Lead({ fleet, caption }: { fleet: FleetPayload; caption: string }) {
  const { date, latest, link, pipeline, word } = useNext();
  const notice = date ? batchNotice(pipeline, date, latest) : null;
  return (
    <section className="pane lead" data-tone={notice?.tone} aria-label="当夜日批">
      <span aria-hidden="true">
        <svg viewBox="0 0 20 20">
          {[2, 4, 5, 3, 1].flatMap((high, x) => Array.from({ length: high }, (_, y) => <circle key={`${x}${y}`} cx={2 + x * 4} cy={18 - y * 4} r="1.35" />))}
        </svg>
      </span>
      <p>{caption || notice?.text || leadText(fleet, pipeline, word)}</p>
      {notice && <Link to={link(`${HOME}/collect`)}>查看采集</Link>}
    </section>
  );
}

/** A soft light on the edge of the panel under the mouse. */
function useEdgeLight(page: RefObject<HTMLElement | null>) {
  useEffect(() => {
    const el = page.current;
    if (!el) return;
    let lit: HTMLElement | null = null;
    const onMove = (event: globalThis.PointerEvent) => {
      const pane = event.pointerType === "mouse" && event.target instanceof Element ? event.target.closest<HTMLElement>(".pane") : null;
      if (pane !== lit) lit?.style.removeProperty("--light");
      lit = pane;
      if (!pane) return;
      const { left, top } = pane.getBoundingClientRect();
      pane.style.setProperty("--light", "1");
      pane.style.setProperty("--light-x", `${event.clientX - left}px`);
      pane.style.setProperty("--light-y", `${event.clientY - top}px`);
    };
    const onLeave = () => {
      lit?.style.removeProperty("--light");
      lit = null;
    };
    el.addEventListener("pointermove", onMove);
    el.addEventListener("pointerleave", onLeave);
    return () => {
      el.removeEventListener("pointermove", onMove);
      el.removeEventListener("pointerleave", onLeave);
    };
  }, [page]);
}
