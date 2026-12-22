import { useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router";
import { api, useResource } from "../api/client";
import type { FleetPayload, TimelinePayload, TimelinePoint } from "../api/types";
import { NightMatrix } from "../components/history/NightMatrix";
import { Load } from "../components/Load";
import { Moon } from "../components/Moon";
import { NightStrip } from "../components/NightStrip";
import { SPANS, Seg } from "../components/Seg";
import { Shell } from "../components/Shell";
import { Sky } from "../components/Sky";
import { Trend } from "../components/Trend";
import { dayChanges } from "../lib/changes";
import { duration, num, weekday } from "../lib/format";
import { historyRows, historySums, windowEnd } from "../lib/history";
import { heldDevices, ledger } from "../lib/ledger";
import { nightAxis } from "../lib/nights";
import { useDeck, useJudged } from "../state";

export default function Timeline() {
  const { date, latest } = useDeck();
  const [params, setParams] = useSearchParams();
  const wanted = Number(params.get("days"));
  const span = SPANS.some((s) => s.key === wanted) ? wanted : 30;
  const end = windowEnd(date, latest, span);
  const timeline = useResource<TimelinePayload>(api.timeline(end, span));
  const setSpan = (n: number) =>
    setParams(
      (prev) => {
        const next = new URLSearchParams(prev);
        if (n === 30) next.delete("days");
        else next.set("days", String(n));
        return next;
      },
      { replace: true },
    );
  return (
    <Shell crumbs={[{ label: "历史" }]}>
      <Load res={timeline} what="历史">
        {(data) => <Body data={data} end={end} span={span} setSpan={setSpan} />}
      </Load>
    </Shell>
  );
}

const share = (p: TimelinePoint | undefined) => (p?.has_analysis && typeof p.healthy_devices === "number" && p.inspected ? p.healthy_devices / p.inspected : null);

function say(p: TimelinePoint | undefined): string {
  if (!p?.data_present && !p?.reports_present) return "没有数据";
  const s = share(p);
  return s === null ? "没有简报" : `健康 ${p.healthy_devices}/${p.inspected}`;
}

type Pick = (p: TimelinePoint) => number | null | undefined;
const CURVES: { name: string; unit?: string; pick: Pick; always?: boolean; format?: (v: number) => string }[] = [
  { name: "有风险的设备", unit: " 台", pick: (p) => p.counts?.risk_devices },
  { name: "有告警的设备", unit: " 台", pick: (p) => p.counts?.alarm_devices },
  { name: "新增，含 P3", unit: " 条", pick: (p) => p.trend_counts?.new },
  { name: "消失，含 P3", unit: " 条", pick: (p) => p.trend_counts?.resolved },
  { name: "没采到", unit: " 台", pick: (p) => p.counts?.fail_devices },
  { name: "输出待确认", unit: " 台", pick: (p) => p.counts?.parse_warning_devices },
  { name: "资源偏高", unit: " 台", pick: (p) => p.counts?.resource_high },
  { name: "NTP 未同步", unit: " 台", pick: (p) => p.counts?.ntp_unsync },
  { name: "配置有变更", unit: " 台", pick: (p) => p.counts?.backup_changed },
  { name: "备份缺失", unit: " 台", pick: (p) => p.counts?.backup_missing },
  { name: "基础巡检用时", pick: (p) => p.runs?.basic?.duration_s, always: true, format: duration },
  { name: "标准巡检用时", pick: (p) => p.runs?.standard?.duration_s, always: true, format: duration },
];

function Body({ data, end, span, setSpan }: { data: TimelinePayload; end: string; span: number; setSpan: (n: number) => void }) {
  const { date, setDate, link } = useDeck();
  const judged = useJudged();
  const [hover, setHover] = useState<number | null>(null);
  const axis = useMemo(() => nightAxis(end, span), [end, span]);
  const points = useMemo(() => {
    const by = new Map(data.series.map((p) => [p.date, p]));
    return axis.map((d) => by.get(d));
  }, [data, axis]);
  const rows = useMemo(() => historyRows(axis, data.matrix.devices, judged), [axis, data, judged]);
  // Put aside on 设备 is put aside here: the same devices are grey on both pages.
  const fleet = useResource<FleetPayload>(api.fleet(date)).data;
  const held = useMemo(() => heldDevices(fleet ? ledger(dayChanges(fleet.analysis, fleet.devices, fleet.holds?.items), fleet.analysis) : []), [fleet]);
  const sums = useMemo(() => historySums(points), [points]);
  const open = (d: string) => {
    const p = points[axis.indexOf(d)];
    if (d !== date && (p?.data_present || p?.reports_present)) setDate(d);
  };
  const now = points[axis.indexOf(date)];
  const any = points.some((p) => p?.data_present || p?.reports_present);

  return (
    <div className="yx-today">
      <div className="yx-left">
        <Sky title={`历史，${axis[0]} 到 ${end}`}>
          <NightStrip
            className="yx-moons"
            label={`近 ${span} 夜的健康设备`}
            current={date}
            onNight={setDate}
            nights={points.map((p, i) => {
              const s = share(p);
              return {
                date: axis[i],
                say: say(p),
                off: !p?.data_present && !p?.reports_present,
                // The healthier the night, the higher and the fuller its moon.
                mark: (
                  <span data-none={s === null || undefined} style={{ top: `${8 + (1 - (s ?? 0)) * 76}%` }}>
                    <Moon share={s} size={100} />
                    {axis[i] === date && <em>{s === null ? say(p) : `${p?.healthy_devices}/${p?.inspected}`}</em>}
                  </span>
                ),
              };
            })}
          />
        </Sky>
        <div className="yx-span">
          <h2>近 {span} 夜</h2>
          <Seg label="看多少夜" options={SPANS} value={span} onChange={setSpan} />
        </div>
        {!any && <p className="yx-none">这 {span} 夜没有数据。</p>}
        {any && <NightMatrix axis={axis} points={points} rows={rows} held={held} current={date} onNight={open} to={(id) => link(`/deck/device/${id}`)} />}
        <div className="yx-trends yx-trends-late" hidden={!any}>
          {CURVES.map((c) => (
            <Trend
              key={c.name}
              name={c.name}
              unit={c.unit}
              format={c.format}
              floor={0}
              values={points.map((p) => (p && (p.has_analysis || c.always) ? c.pick(p) : null))}
              dates={axis}
              hover={hover ?? (axis.includes(date) ? axis.indexOf(date) : null)}
              onHover={setHover}
              onNight={open}
            />
          ))}
        </div>
      </div>
      <aside className="yx-side" aria-label="选中的一夜">
        <article className="yx-brief">
          <h2>
            {date.slice(5)} {weekday(date)}
          </h2>
          <Night p={now} />
          <p className="yx-act">
            <Link className="yx-btn" to={link("/deck")}>
              打开这一夜
            </Link>
          </p>
          <section hidden={!any}>
            <h3>这 {span} 夜</h3>
            <dl className="yx-facts">
              {(
                [
                  ["有简报", `${sums.reports} 夜`],
                  ["没有采集", `${sums.gaps} 夜`],
                  ["平均健康率", sums.average === null ? "—" : `${sums.average}%`],
                  ["最低", sums.low ? `${sums.low.healthy_rate}%` : "—", sums.low?.date],
                  ["最高", sums.high ? `${sums.high.healthy_rate}%` : "—", sums.high?.date],
                  ["没采到", `${num(sums.failed)} 台次`],
                  ["累计新增，含 P3", `${num(sums.fresh)} 条`],
                  ["累计消失", `${num(sums.resolved)} 条`],
                ] as [string, string, string?][]
              ).map(([k, v, d]) => (
                <div key={k}>
                  <dt>{k}</dt>
                  <dd>
                    {v}
                    {d && (
                      <>
                        {" "}
                        <button type="button" className="yx-on" onClick={() => open(d)}>
                          {d.slice(5)}
                        </button>
                      </>
                    )}
                  </dd>
                </div>
              ))}
            </dl>
          </section>
        </article>
      </aside>
    </div>
  );
}

function Night({ p }: { p: TimelinePoint | undefined }) {
  if (!p?.has_analysis) return <p className="yx-quiet">{p?.data_present ? "这一夜采集了数据，但没有简报。" : "这一夜没有数据。"}</p>;
  const facts: [string, string][] = [
    ["健康设备", `${p.healthy_devices ?? "—"}/${p.inspected ?? "—"}`],
    ["健康设备率", typeof p.healthy_rate === "number" ? `${p.healthy_rate}%` : "—"],
    ["没采到", `${p.counts?.fail_devices ?? 0} 台`],
    ["新增，含 P3", `${p.trend_counts?.new ?? 0} 条`],
    ["持续", `${p.trend_counts?.continuing ?? 0} 条`],
    ["消失", `${p.trend_counts?.resolved ?? 0} 条`],
  ];
  return (
    <>
      <p className="yx-sevs">
        {["P0", "P1", "P2", "P3"].map((s) => (
          <span key={s} data-zero={!p.severity?.[s] || undefined}>
            <span className="yx-sev" data-s={s}>
              {s}
            </span>
            {p.severity?.[s] ?? 0}
          </span>
        ))}
      </p>
      <dl className="yx-facts">
        {facts.map(([k, v]) => (
          <div key={k}>
            <dt>{k}</dt>
            <dd>{v}</dd>
          </div>
        ))}
      </dl>
    </>
  );
}
