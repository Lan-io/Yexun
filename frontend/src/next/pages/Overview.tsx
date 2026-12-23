import { useCallback, useEffect, useMemo, useRef, useState, type MutableRefObject, type PointerEvent, type RefObject } from "react";
import { api, useResource } from "../../api/client";
import type { FleetPayload, TimelinePayload } from "../../api/types";
import { batchOpen } from "../lib/batch";
import { monthDay } from "../lib/dates";
import { bandsOf } from "../lib/nights";
import { blocksOf, buildOverview, GROUPS, groupName, headline, inGroup, isKind, kindsOf, nightCaption, type Group } from "../lib/overview";
import { HoldDialog, type HoldAsk } from "../parts/HoldDialog";
import { Loading, Missing } from "../parts/Notes";
import { NightsLegend } from "../parts/Nights";
import { useNext } from "../state";
import { AiBox } from "./overview/AiBox";
import { Blocks, columnAt } from "./overview/Blocks";
import { Drawer } from "./overview/Drawer";
import { FleetTable } from "./overview/FleetTable";

/** LAN-244: how many devices need work, who first and why, and every device in one table. */
export function Overview() {
  const { date, fleet } = useNext();
  // Kept here so that they outlive the change to another night.
  const refocus = useRef(false);
  const [filter, setFilter] = useState<Filter>({ group: "", kind: "" });
  if (fleet.error) return <Missing what="设备与风险" error={fleet.error} onRetry={fleet.retry} />;
  if (!fleet.data) return <Loading what="设备与风险" />;
  return <Night key={date} fleet={fleet.data} filter={filter} onFilter={setFilter} refocus={refocus} />;
}

interface Filter {
  group: Group | "";
  kind: string;
}

function Night({
  fleet,
  filter,
  onFilter,
  refocus,
}: {
  fleet: FleetPayload;
  filter: Filter;
  onFilter: (next: Filter) => void;
  refocus: MutableRefObject<boolean>;
}) {
  const { access, date, end, firstDay, latest, pipeline, setDate, word } = useNext();
  const timeline = useResource<TimelinePayload>(date ? api.timeline(date, 30) : null);
  const view = useMemo(() => buildOverview(fleet, word), [fleet, word]);
  const bands = useMemo(() => (timeline.data ? bandsOf(timeline.data, firstDay) : []), [timeline.data, firstDay]);
  const dates = useMemo(() => timeline.data?.series.map((night) => night.date) ?? [], [timeline.data]);
  const nights = useMemo(() => new Map(bands.map((band) => [band.device_id, band.nights])), [bands]);
  const blocks = useMemo(
    () => blocksOf(bands, dates, new Set(inGroup(view, "held").map((row) => row.id))),
    [bands, dates, view],
  );
  const warnings = fleet.analysis?.parse_warnings;

  // Pointing at a night lights its column in the whole table and puts its numbers under the headline.
  const [at, setAt] = useState<number | null>(null);
  const area = useRef<HTMLDivElement>(null);
  const stack = useRef<HTMLDivElement>(null);
  const onPointerMove = (event: PointerEvent) => {
    if (event.pointerType === "touch") return;
    setAt(columnAt(stack.current, event.clientX));
  };
  // Lifting the finger is a "leave" too; the night named by a tap stays until the next one.
  const onPointerLeave = (event: PointerEvent) => {
    if (event.pointerType !== "touch") setAt(null);
  };
  const beam = useBeam(area, stack, at);

  const [opened, setOpened] = useState<string | null>(null);
  const [ask, setAsk] = useState<HoldAsk | null>(null);
  const toggle = useCallback((id: string) => setOpened((was) => (was === id ? null : id)), []);
  const close = useCallback(() => {
    setOpened((was) => {
      if (was) requestAnimationFrame(() => area.current?.querySelector<HTMLElement>(`[data-device="${CSS.escape(was)}"]`)?.focus());
      return null;
    });
  }, []);
  useEffect(() => {
    if (!opened) return;
    const onKey = (event: KeyboardEvent) => {
      // A menu, the finder or the dialog on top closes first.
      if (event.key !== "Escape" || event.defaultPrevented || document.querySelector("dialog[open], .pop, .night-pop")) return;
      close();
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [opened, close]);

  const kind = kindsOf(view.rows).includes(filter.kind) ? filter.kind : "";
  const ofKind = useMemo(() => view.rows.filter((row) => isKind(row, kind)), [view, kind]);
  const groups = GROUPS.filter((group) => (view.hasReport ? true : group !== "held" && (group !== "watch" || inGroup(view, group).length > 0)));
  const group = groups.includes(filter.group as Group) ? filter.group : "";
  const rows = useMemo(() => (group ? ofKind.filter((row) => row.group === group) : ofKind), [ofKind, group]);

  const head = headline(view, word, date !== null && batchOpen(pipeline, date));
  const last = blocks.length - 1;
  const caption = at !== null && at !== last && blocks[at] ? nightCaption(blocks[at], monthDay(blocks[at].date)) : head.text;
  const figures: [string, string, string][] = [
    ["健康设备率", view.rate === null ? "—" : String(view.rate), view.rate === null ? "" : "%"],
    ["采集成功", String(view.collected), `/${view.total}`],
    ["配置有变化", view.changed === null ? "—" : String(view.changed), view.changed === null ? "" : " 台"],
  ];
  const current = opened ? view.rows.find((row) => row.id === opened) : undefined;
  const errors = fleet.holds?.errors ?? [];
  return (
    <>
      <div className="fleet" ref={area} onPointerMove={onPointerMove} onPointerLeave={onPointerLeave}>
        {beam && <div className="beam" style={beam} />}
        <div className="fleet-row overview-top">
          <div>
            <h1>{head.title}</h1>
            <p className="overview-caption">{caption}</p>
            <p className="overview-line">
              {figures.map(([name, value, unit]) => (
                <span key={name}>
                  {name} {value}
                  {unit}
                </span>
              ))}
            </p>
          </div>
          <div>
            {blocks.length > 0 && <Blocks nights={blocks} at={at} box={stack} refocus={refocus} onPoint={setAt} onOpen={setDate} />}
          </div>
          <dl className="figures">
            {figures.map(([name, value, unit]) => (
              <div key={name}>
                <dt>{name}</dt>
                <dd>
                  {value}
                  {unit && <small>{unit}</small>}
                </dd>
              </div>
            ))}
          </dl>
        </div>
        <AiBox hasReport={view.hasReport} onDevice={setOpened} />
        <div className="filters">
          <div className="segments" role="group" aria-label="按状态筛选">
            {(["", ...groups] as const).map((key) => (
              <button key={key} type="button" aria-pressed={group === key} onClick={() => onFilter({ ...filter, group: key })}>
                {key ? groupName(key, view.hasReport) : "全部"}
                <span>{key ? ofKind.filter((row) => row.group === key).length : ofKind.length}</span>
              </button>
            ))}
          </div>
          <select aria-label="设备角色" value={kind} onChange={(event) => onFilter({ ...filter, kind: event.target.value })}>
            <option value="">全部角色</option>
            {kindsOf(view.rows).map((name) => (
              <option key={name}>{name}</option>
            ))}
          </select>
        </div>
        {timeline.error && <Missing what="近 30 夜" error={timeline.error} onRetry={timeline.retry} />}
        {errors.length > 0 && <p className="overview-warn">挂起清单有 {errors.length} 条没有读取：{errors.join("；")}。</p>}
        <FleetTable
          view={view}
          rows={rows}
          nights={nights}
          dates={dates}
          end={end}
          word={word}
          warnings={warnings ?? NONE}
          opened={opened}
          onOpen={toggle}
        />
        {rows.length === 0 && <p className="note">没有符合条件的设备。</p>}
        <NightsLegend />
      </div>
      {current && (
        <Drawer
          row={current}
          view={view}
          nights={nights.get(current.id)}
          dates={dates}
          warnings={warnings ?? NONE}
          // A hold starts today, so it can only be set on the newest night.
          onHold={access.admin && date === latest ? setAsk : null}
          onClose={close}
        />
      )}
      {ask && <HoldDialog ask={ask} onClose={() => setAsk(null)} />}
    </>
  );
}

const NONE: never[] = [];

/** Where the lit column stands, measured against the table. */
function useBeam(area: RefObject<HTMLElement | null>, stack: RefObject<HTMLElement | null>, at: number | null) {
  const column = at === null ? null : stack.current?.children[at];
  if (!column || !area.current) return null;
  const { left, width } = column.getBoundingClientRect();
  return { left: left - area.current.getBoundingClientRect().left - 2, width: width + 4 };
}
