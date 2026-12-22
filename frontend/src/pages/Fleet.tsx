import { useCallback, useEffect, useMemo, useState } from "react";
import { useSearchParams } from "react-router";
import { api, useResource } from "../api/client";
import type { FleetPayload, MatrixCell, TimelinePayload } from "../api/types";
import { DevicePanel, FleetPanel, doubts } from "../components/devices/DevicePanels";
import { NightStrokes } from "../components/devices/NightStrokes";
import { Load } from "../components/Load";
import { Sheet, useNarrow } from "../components/Sheet";
import { Shell, isEditableTarget } from "../components/Shell";
import { useMore } from "../components/More";
import { Sky } from "../components/Sky";
import { Town } from "../components/Town";
import { dayChanges } from "../lib/changes";
import { MARKS, deviceNights, filterDevices, markOf, sortDevices, type SortKey } from "../lib/devices";
import { interfaceErrorSum } from "../lib/fleet";
import { num } from "../lib/format";
import { ledger, splitHost } from "../lib/ledger";
import { axisTicks, nightAxis } from "../lib/nights";
import { asStatus, codeLabel, roleLabel } from "../lib/status";
import { districts, roleRank, storeyNote, storeys } from "../lib/town";
import { useDeck, useJudged } from "../state";

export default function Fleet() {
  const { date } = useDeck();
  const fleet = useResource<FleetPayload>(api.fleet(date));
  return (
    <Shell crumbs={[{ label: "设备" }]}>
      <Load res={fleet} what="设备">
        {(data) => <Body fleet={data} />}
      </Load>
    </Shell>
  );
}

const HEAD: { key: SortKey; label: string; num?: boolean; wide?: boolean }[] = [
  { key: "mark", label: "级别" },
  { key: "host", label: "设备" },
  { key: "cpu", label: "CPU", num: true },
  { key: "memory", label: "内存", num: true },
  { key: "temp", label: "温度", num: true },
  { key: "ports", label: "端口 up", num: true },
  { key: "errors", label: "错误包", num: true, wide: true },
  { key: "score", label: "设备分", num: true },
];

function Reading({ value, unit }: { value: number | null | undefined; unit: string }) {
  if (typeof value !== "number") return <td className="yx-n">—</td>;
  // The report calls 80 high; the page only sets it in bold, the level stays the report's.
  return <td className="yx-n">{unit === "%" && value >= 80 ? <b>{num(value)}%</b> : `${num(value)}${unit}`}</td>;
}

function Body({ fleet }: { fleet: FleetPayload }) {
  const { date, link } = useDeck();
  const [params, setParams] = useSearchParams();
  const timeline = useResource<TimelinePayload>(api.timeline(date, 30)).data;
  const [sort, setSort] = useState<{ key: SortKey; dir: 1 | -1 }>({ key: "mark", dir: 1 });
  const narrow = useNarrow();
  const { devices, analysis: a } = fleet;
  const judged = useJudged();

  const patch = useCallback(
    (key: string, value: string | null) =>
      setParams(
        (prev) => {
          const next = new URLSearchParams(prev);
          if (value) next.set(key, value);
          else next.delete(key);
          return next;
        },
        { replace: true },
      ),
    [setParams],
  );

  const groups = useMemo(() => ledger(dayChanges(a, devices, fleet.holds?.items), a), [a, devices, fleet.holds]);
  const f = {
    q: params.get("q") ?? "",
    mark: params.get("mark") ?? "",
    role: params.get("role") ?? "",
    vendor: params.get("vendor") ?? "",
  };
  // Links of the first version: ``status`` names a status, ``abn`` hides the healthy ones.
  const oldStatus = params.get("status");
  const abnormal = params.get("abn") === "1";
  const { q, mark, role, vendor } = f;
  const rows = useMemo(() => {
    const kept = filterDevices(devices, { q, mark, role, vendor }, a !== null).filter(
      (d) => (!oldStatus || asStatus(d.status) === oldStatus) && (!abnormal || asStatus(d.status) !== "healthy"),
    );
    return sortDevices(kept, sort.key, sort.dir, a !== null);
  }, [devices, a, q, mark, role, vendor, oldStatus, abnormal, sort]);
  const filtering = Boolean(q || mark || role || vendor || oldStatus || abnormal);
  const clear = () =>
    setParams(
      (prev) => {
        const next = new URLSearchParams(prev);
        for (const k of ["q", "mark", "role", "vendor", "status", "abn"]) next.delete(k);
        return next;
      },
      { replace: true },
    );

  const picked = devices.find((d) => d.device_id === params.get("inspect")) ?? null;
  const pickedId = picked?.device_id ?? null;
  const select = useCallback((id: string | null) => patch("inspect", id), [patch]);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (isEditableTarget(e.target) || e.ctrlKey || e.metaKey || e.altKey) return;
      if (document.querySelector(".dp-pop, [data-menu], dialog[open]:not(.yx-sheet)")) return;
      if (e.key === "Escape" && pickedId) return select(null);
      const step = e.key === "j" ? 1 : e.key === "k" ? -1 : 0;
      if (!step || !rows.length) return;
      const at = rows.findIndex((d) => d.device_id === pickedId);
      const next = rows[at < 0 ? 0 : Math.max(0, Math.min(rows.length - 1, at + step))].device_id;
      select(next);
      document.querySelector<HTMLElement>(`[data-dev="${CSS.escape(next)}"]`)?.focus();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [rows, pickedId, select]);

  const axis = useMemo(() => nightAxis(date), [date]);
  const cells = useMemo(() => new Map<string, MatrixCell[]>((timeline?.matrix.devices ?? []).map((d) => [d.device_id, d.cells])), [timeline]);
  const vendors = useMemo(() => [...new Set(devices.map((d) => d.vendor).filter((v): v is string => Boolean(v)))].sort(), [devices]);
  const count = (m: string) => devices.filter((d) => markOf(d, a !== null) === m).length;
  // Held means every open problem of the device was put aside, not just one of them.
  const held = useMemo(() => {
    const live = groups.filter((g) => !["resolved", "unconfirmed", "hint", "held"].includes(g.kind)).flatMap((g) => g.rows.map((r) => r.row.device_id));
    const aside = groups.filter((g) => g.kind === "held").flatMap((g) => g.rows.map((r) => r.row.device_id));
    return new Set(aside.filter((id) => !live.includes(id)));
  }, [groups]);
  const shown = useMemo(() => new Set(rows.map((d) => d.device_id)), [rows]);
  const town = useMemo(() => districts(devices, storeys(devices, groups, a !== null), (d) => d.role ?? "", roleLabel, roleRank), [devices, groups, a]);
  const [n, more] = useMore(rows.length, 60, "台", rows.findIndex((d) => d.device_id === pickedId));

  const detail = picked && (
    <DevicePanel
      key={picked.device_id}
      card={picked}
      risks={groups.filter((g) => g.kind !== "resolved" && g.kind !== "unconfirmed").flatMap((g) => g.rows).filter((r) => r.row.device_id === picked.device_id)}
      link={link}
      onClose={() => select(null)}
    />
  );
  const overall = <FleetPanel devices={devices} onSelect={select} />;

  if (!devices.length) {
    return (
      <>
        <Sky title={`设备，${date}`} state="这一夜没有设备记录" />
        <p className="yx-none yx-pad">换一天看看，或到“采集”查这一夜有没有运行。</p>
      </>
    );
  }
  return (
    <div className="yx-today">
      <div className="yx-left">
        <Sky title={`设备，${devices.length} 台`}>
          <Town
            districts={town}
            shown={shown}
            note={storeyNote}
            pressed={role}
            selected={pickedId}
            onDistrict={(r) => patch("role", r)}
            onPick={(id) => select(id === pickedId ? null : id)}
          />
        </Sky>
        <div className="yx-filter yx-filter-row">
          <div role="group" aria-label="按级别筛选">
            {MARKS.filter((m) => count(m) > 0).map((m) => (
              <button key={m} type="button" aria-pressed={mark === m} onClick={() => patch("mark", mark === m ? null : m)}>
                <span className="yx-sev" data-s={m}>
                  {m}
                </span>
                {count(m)}
              </button>
            ))}
          </div>
          {vendors.length > 1 && (
            <div role="group" aria-label="按厂商筛选">
              {vendors.map((v) => (
                <button key={v} type="button" aria-pressed={vendor === v} onClick={() => patch("vendor", vendor === v ? null : v)}>
                  {v}
                </button>
              ))}
            </div>
          )}
          <input
            type="search"
            aria-label="筛选主机名、地址、型号或版本"
            placeholder="筛选主机名、地址、型号、版本"
            value={q}
            onChange={(e) => patch("q", e.target.value)}
          />
          {filtering && (
            <button type="button" onClick={clear}>
              清除，剩 {rows.length} 台
            </button>
          )}
        </div>
        <table className="yx-table yx-fleet">
          <thead>
            <tr>
              {HEAD.map((h) => (
                <th
                  key={h.key}
                  scope="col"
                  className={`${h.num ? "yx-n" : ""}${h.wide ? " yx-w" : ""}`}
                  aria-sort={sort.key === h.key ? (sort.dir === 1 ? "ascending" : "descending") : undefined}
                >
                  <button
                    type="button"
                    onClick={() => setSort((s) => (s.key === h.key ? { key: h.key, dir: s.dir === 1 ? -1 : 1 } : { key: h.key, dir: h.num && h.key !== "score" ? -1 : 1 }))}
                  >
                    {h.label}
                  </button>
                </th>
              ))}
              <th scope="col" className="yx-strokes-h">
                <span className="yx-strokes" aria-hidden="true">
                  {axisTicks(axis)
                    .filter((_, i, all) => i === 0 || i === all.length - 1)
                    .map((t) => (
                      <span key={t.i} style={{ gridColumnStart: t.i + 1 }}>
                        {t.label}
                      </span>
                    ))}
                </span>
                <span className="yx-sr">近 30 夜</span>
              </th>
            </tr>
          </thead>
          <tbody>
            {rows.slice(0, n).map((d) => {
              const m = markOf(d, a !== null);
              const { lead, tail } = splitHost(d.hostname ?? d.device_id);
              const ports = d.interfaces;
              const errors = interfaceErrorSum(ports);
              const what = a ? d.risk_codes.map(codeLabel) : [];
              const notes = doubts(d);
              return (
                <tr key={d.device_id} data-held={held.has(d.device_id) || undefined} data-on={d.device_id === pickedId || undefined} onClick={() => select(d.device_id === pickedId ? null : d.device_id)}>
                  <td>
                    <span className="yx-sev" data-s={m}>
                      {m}
                    </span>
                  </td>
                  <th scope="row">
                    <button
                      type="button"
                      data-dev={d.device_id}
                      className="yx-host"
                      aria-current={d.device_id === pickedId || undefined}
                      onClick={(e) => {
                        e.stopPropagation();
                        select(d.device_id === pickedId ? null : d.device_id);
                      }}
                    >
                      <span>{lead}</span>
                      <b>{tail}</b>
                    </button>
                    <small>
                      {[...what, held.has(d.device_id) ? "已挂起" : "", ...notes].filter(Boolean).join("，") || [d.vendor, d.model].filter(Boolean).join(" ")}
                    </small>
                  </th>
                  <Reading value={d.cpu} unit="%" />
                  <Reading value={d.memory} unit="%" />
                  <Reading value={d.temperature?.max_c} unit="°" />
                  <td className="yx-n">{ports?.total ? `${ports.up ?? "—"}/${ports.total}` : "—"}</td>
                  <td className="yx-n yx-w">{errors === null ? "—" : num(errors)}</td>
                  <td className="yx-n">{d.device_score ?? "—"}</td>
                  <td>
                    <NightStrokes nights={deviceNights(axis, cells.get(d.device_id), judged)} span={axis.length} label={d.hostname ?? d.device_id} />
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
        {more}
        {rows.length === 0 && <p className="yx-none">没有符合条件的设备。</p>}
      </div>
      <aside className="yx-side" aria-label={picked && !narrow ? "设备读数" : "最高读数"}>
        {narrow ? overall : (detail ?? overall)}
      </aside>
      {narrow && detail && (
        <Sheet label="设备读数" onClose={() => select(null)}>
          {detail}
        </Sheet>
      )}
    </div>
  );
}
