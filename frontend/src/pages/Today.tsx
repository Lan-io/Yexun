import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router";
import { api, refreshAll, useResource } from "../api/client";
import type { AssistPayload, FleetPayload, PipelinePayload, TimelinePayload } from "../api/types";
import { SuspendDialog } from "../components/HoldDialog";
import { Shell, isEditableTarget } from "../components/Shell";
import { Sky } from "../components/Sky";
import { BriefPanel } from "../components/today/BriefPanel";
import { NightList } from "../components/today/NightList";
import { PatrolSky } from "../components/today/PatrolSky";
import { Records } from "../components/today/Records";
import { RiskPanel } from "../components/today/RiskPanel";
import { nightlyChain } from "../lib/chain";
import { dayChanges } from "../lib/changes";
import { localToday, type HoldTarget } from "../lib/holds";
import { collectedCount, filterLedger, isFiltering, ledger, type LedgerFilter } from "../lib/ledger";
import { pipelineSummary } from "../lib/pipeline";
import { SEVERITY_ORDER, codeLabel } from "../lib/status";
import { verdict } from "../lib/verdict";
import { useDeck } from "../state";

export default function Today() {
  const { date } = useDeck();
  const fleet = useResource<FleetPayload>(api.fleet(date));
  return (
    <Shell crumbs={[{ label: "今日" }]}>
      {fleet.error ? (
        <div className="yx-state" role="alert">
          <h1>这一天的数据没有读到</h1>
          <p>{fleet.error.message}</p>
          <button type="button" className="yx-btn" onClick={fleet.retry}>
            重试
          </button>
        </div>
      ) : !fleet.data ? (
        <Waiting />
      ) : (
        <Body fleet={fleet.data} />
      )}
    </Shell>
  );
}

/** Holds the shape of the page while the first answer is on its way, so nothing jumps. */
function Waiting() {
  return (
    <div className="yx-today" aria-busy="true">
      <div className="yx-left">
        <p className="yx-quiet yx-wait" role="status">
          正在读取巡检结果
        </p>
      </div>
      <aside className="yx-side" />
    </div>
  );
}

function useNarrow(query: string): boolean {
  const [hit, setHit] = useState(() => window.matchMedia(query).matches);
  useEffect(() => {
    const mq = window.matchMedia(query);
    const on = () => setHit(mq.matches);
    mq.addEventListener("change", on);
    return () => mq.removeEventListener("change", on);
  }, [query]);
  return hit;
}

function Body({ fleet }: { fleet: FleetPayload }) {
  const { date, days, link, setDate, access } = useDeck();
  const navigate = useNavigate();
  const [params, setParams] = useSearchParams();
  const timeline = useResource<TimelinePayload>(api.timeline(date, 30));
  const assist = useResource<AssistPayload>(api.assist(date)).data;
  const [holding, setHolding] = useState<HoldTarget | null>(null);
  const [opened, setOpened] = useState<ReadonlySet<string>>(() => new Set());
  const narrow = useNarrow("(max-width: 900px)");

  const a = fleet.analysis;
  const changes = useMemo(() => dayChanges(a, fleet.devices, fleet.holds?.items), [a, fleet.devices, fleet.holds]);
  const all = useMemo(() => ledger(changes, a), [changes, a]);
  const rows = useMemo(() => all.flatMap((g) => g.rows), [all]);
  const filter: LedgerFilter = { sev: params.get("sev") ?? "", code: params.get("code") ?? "", q: params.get("q") ?? "" };
  const filtering = isFiltering(filter);
  const { sev, code, q } = filter;
  const groups = useMemo(() => filterLedger(all, { sev, code, q }, codeLabel), [all, sev, code, q]);

  const patch = useCallback(
    (change: Record<string, string | null>) => {
      setParams(
        (prev) => {
          const next = new URLSearchParams(prev);
          for (const [k, v] of Object.entries(change)) {
            if (v) next.set(k, v);
            else next.delete(k);
          }
          return next;
        },
        { replace: true },
      );
    },
    [setParams],
  );

  // ``inspect`` is the older form of the same link: a device, not one of its risks.
  const inspect = params.get("inspect");
  const wanted = params.get("risk") ?? rows.find((r) => r.row.device_id === inspect)?.id ?? null;
  const item = wanted ? (rows.find((r) => r.id === wanted) ?? null) : null;
  const select = useCallback((id: string | null) => patch({ risk: id, inspect: null }), [patch]);
  const onDevice = useCallback(
    (id: string) => {
      const first = rows.find((r) => r.row.device_id === id);
      if (first) select(first.id);
      else navigate(link(`/deck/device/${id}`));
    },
    [rows, select, navigate, link],
  );
  useEffect(() => {
    if (inspect && !item) navigate(link(`/deck/device/${inspect}`), { replace: true });
  }, [inspect, item, navigate, link]);

  // A picked row is never hidden in a folded group.
  useEffect(() => {
    if (!item) return;
    setOpened((prev) => (prev.has(item.kind) ? prev : new Set(prev).add(item.kind)));
  }, [item]);

  const visible = useMemo(
    () => groups.filter((g) => !g.folded || opened.has(g.kind)).flatMap((g) => g.rows),
    [groups, opened],
  );
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (isEditableTarget(e.target) || e.ctrlKey || e.metaKey || e.altKey) return;
      if (document.querySelector(".dp-pop, [data-menu], dialog[open]:not(.yx-sheet)")) return;
      if (e.key === "Escape" && item) return select(null);
      const step = e.key === "j" ? 1 : e.key === "k" ? -1 : 0;
      if (!step || !visible.length) return;
      const at = visible.findIndex((r) => r.id === item?.id);
      const next = at < 0 ? 0 : Math.max(0, Math.min(visible.length - 1, at + step));
      select(visible[next].id);
      document.querySelector<HTMLElement>(`[data-row="${CSS.escape(visible[next].id)}"]`)?.focus({ preventScroll: true });
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [visible, item, select]);

  const today = localToday();
  const now = new Date();
  const reportDue = date < today || now.getHours() * 60 + now.getMinutes() >= 4 * 60 + 15;
  const total = fleet.day.counts.inventory_total ?? fleet.devices.length;
  const live = [...changes.groups.new, ...changes.groups.undated, ...changes.groups.recent, ...changes.groups.long];
  const hasData = fleet.day.data_present || fleet.day.reports_present;
  const share = typeof a?.healthy_devices === "number" && a.inspected_count ? a.healthy_devices / a.inspected_count : null;
  const v = verdict({
    when: date === today ? "昨夜" : `${date.slice(5)} 夜里`,
    hasData,
    hasReport: a !== null,
    reportDue,
    done: collectedCount(fleet.devices),
    total,
    comparable: changes.comparable,
    fresh: changes.groups.new.length,
    open: live.length,
    worst: live.filter((i) => i.row.severity?.toUpperCase() === "P0").length,
    held: changes.groups.held.length,
  });

  const sevCount = (s: string) => rows.filter((r) => r.kind !== "resolved" && r.kind !== "unconfirmed" && r.row.severity?.toUpperCase() === s).length;
  const card = item ? fleet.devices.find((d) => d.device_id === item.row.device_id) : undefined;
  const detail = item && (
    <RiskPanel
      key={item.key}
      item={item}
      date={date}
      card={card}
      siblings={rows.filter((r) => r.row.device_id === item.row.device_id && r.key !== item.key)}
      assist={assist}
      link={link}
      onSelect={select}
      onClose={() => select(null)}
      onHold={access.admin ? setHolding : undefined}
    />
  );
  const brief = <BriefPanel analysis={a} assist={assist} devices={fleet.devices} link={link} onDevice={onDevice} />;
  // The nearest earlier night with a report, or the newest one when nothing is older.
  const other = (days.find((d) => d.date < date && d.has_analysis) ?? days.find((d) => d.has_analysis))?.date;

  const tools = (
    <div className="yx-filter">
      <div role="group" aria-label="按级别筛选">
        {SEVERITY_ORDER.filter((s) => sevCount(s) > 0).map((s) => (
          <button key={s} type="button" data-s={s} aria-pressed={filter.sev === s} onClick={() => patch({ sev: filter.sev === s ? null : s })}>
            <span className="yx-sev" data-s={s}>
              {s}
            </span>
            {sevCount(s)}
          </button>
        ))}
      </div>
      <input
        type="search"
        aria-label="筛选问题、设备或地址"
        placeholder="筛选问题、设备、地址"
        value={filter.q}
        onChange={(e) => patch({ q: e.target.value })}
      />
      {filter.code && (
        <button type="button" className="yx-clear" onClick={() => patch({ code: null })}>
          只看{codeLabel(filter.code)} ×
        </button>
      )}
    </div>
  );

  return (
    <div className="yx-today">
      <div className="yx-left">
        <Sky
          title={`${v.lead}${v.act}${v.tail}`}
          share={share}
          state={a ? undefined : hasData ? (reportDue ? "简报没有生成" : "简报还没生成") : "没有巡检数据"}
          figure={
            <>
              {a?.healthy_devices ?? "—"}
              <small>/{a?.inspected_count ?? total}</small>
            </>
          }
          caption={a ? <Rate fleet={fleet} timeline={timeline.data} /> : hasData ? `采集了 ${collectedCount(fleet.devices)}/${total} 台` : undefined}
        >
          {a && (
            <PatrolSky devices={fleet.devices} groups={all} selected={item?.id ?? null} onSelect={(id) => select(id === item?.id ? null : id)}>
              <Chain fleet={fleet} />
            </PatrolSky>
          )}
        </Sky>
        <Alerts holds={fleet.holds?.errors ?? []} expired={changes.items.filter((i) => i.hold?.state === "expired").length} />
        {a ? (
          <>
            <NightList
              date={date}
              timeline={timeline.data}
              groups={groups}
              filtering={filtering}
              opened={opened}
              onToggle={(kind) =>
                setOpened((prev) => {
                  const next = new Set(prev);
                  if (!next.delete(kind)) next.add(kind);
                  return next;
                })
              }
              selected={item?.id ?? null}
              onSelect={(id) => select(id === item?.id ? null : id)}
              onNight={setDate}
              rate={typeof a.healthy_devices === "number" ? `${a.healthy_devices}/${a.inspected_count ?? total}` : "—"}
              tools={tools}
            />
            <Records analysis={a} assist={assist} open={params.get("tab")} onDevice={onDevice} />
          </>
        ) : (
          <div className="yx-state yx-state-in">
            <p>风险只由夜间简报判定。没有简报时，驾驶舱不自己推算。</p>
            <div>
              {other && (
                <button type="button" className="yx-btn" onClick={() => setDate(other)}>
                  切到 {other.slice(5)}
                </button>
              )}
              {hasData && (
                <Link className="yx-btn" to={link("/deck/ops")}>
                  看采集结果
                </Link>
              )}
            </div>
          </div>
        )}
      </div>
      <aside className="yx-side" aria-label={item && !narrow ? "风险详情" : "当天简报"}>
        {narrow ? brief : (detail ?? brief)}
      </aside>
      {narrow && detail && <Sheet onClose={() => select(null)}>{detail}</Sheet>}
      <SuspendDialog
        target={holding}
        onClose={() => setHolding(null)}
        onSaved={() => {
          setHolding(null);
          refreshAll();
        }}
      />
    </div>
  );
}

/** On a phone the detail covers the page and Back or Escape closes it. */
function Sheet({ children, onClose }: { children: React.ReactNode; onClose: () => void }) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    if (!ref.current?.open) ref.current?.showModal();
    ref.current?.focus();
  }, []);
  return (
    <dialog ref={ref} className="yx-sheet" tabIndex={-1} aria-label="风险详情" onClose={onClose}>
      {children}
    </dialog>
  );
}

/** The healthy rate as the report gives it, and the move since the night before. */
function Rate({ fleet, timeline }: { fleet: FleetPayload; timeline: TimelinePayload | null }) {
  const { date } = useDeck();
  const rate = fleet.analysis?.healthy_rate ?? null;
  if (rate === null) return <>没有算出健康设备率</>;
  const prev = [...(timeline?.series ?? [])].reverse().find((s) => s.date < date && typeof s.healthy_rate === "number");
  const delta = typeof prev?.healthy_rate === "number" ? rate - prev.healthy_rate : 0;
  return (
    <>
      健康设备率 {rate}%
      {delta !== 0 && (
        <>
          <br />
          比 {prev?.date.slice(5)} {delta > 0 ? "高" : "低"} {Math.abs(delta)} 点
        </>
      )}
    </>
  );
}

/** When each step of the night ran, under the horizon. */
function Chain({ fleet }: { fleet: FleetPayload }) {
  const { dayRow, link } = useDeck();
  return (
    <Link to={link("/deck/ops")}>
      {nightlyChain(fleet, dayRow).map((s) => (
        <span key={s.key}>
          {s.name.replace(/拂晓|巡检/, "")} {s.done ? (s.actual ?? s.note ?? "已生成") : "没有"}
        </span>
      ))}
    </Link>
  );
}

/** Only what a person has to act on: a broken nightly run, hold list mistakes, holds past their date. */
function Alerts({ holds, expired }: { holds: string[]; expired: number }) {
  const { date } = useDeck();
  const p = useResource<PipelinePayload>(date === localToday() ? api.pipeline() : null);
  const s = p.data ? pipelineSummary(p.data) : null;
  const broken = s?.tone === "bad";
  if (!broken && !p.error && !expired && !holds.length) return null;
  return (
    <div className="yx-alerts" role="status">
      {broken && s && (
        <div>
          <b>昨夜日批 {s.count}，{s.headline}</b>
          {s.problems.length > 0 && (
            <ul>
              {s.problems.map((line) => (
                <li key={line}>{line}</li>
              ))}
            </ul>
          )}
          {p.data?.available && (
            <p>
              驾驶舱不会补跑。按 <code>{p.data.runbook}</code>「手动恢复」处置；采集只补当天，且须负责人明确要求。
            </p>
          )}
        </div>
      )}
      {p.error && <p>昨夜日批的状态没有读到。</p>}
      {expired > 0 && <p>{expired} 条挂起已到复核日还没恢复，已放回下面的分组。</p>}
      {holds.length > 0 && (
        <p>
          挂起清单有 {holds.length} 处写错，没有生效：{holds.slice(0, 3).join("；")}
          {holds.length > 3 && "……"}
        </p>
      )}
    </div>
  );
}
