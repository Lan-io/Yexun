import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router";
import { api, useResource } from "../api/client";
import type { DeviceCard, FleetPayload, PipelinePayload, RunSummary } from "../api/types";
import { Load } from "../components/Load";
import { useMore } from "../components/More";
import { Shell } from "../components/Shell";
import { Sky } from "../components/Sky";
import { Town } from "../components/Town";
import { nightlyChain } from "../lib/chain";
import { bytes, duration, num, sum, timeOf, weekday } from "../lib/format";
import { localToday } from "../lib/holds";
import { splitHost } from "../lib/ledger";
import { PIPELINE_STAGE_NAME, pipelineSummary, stageDue, stageLabel, stageReason, stageTone } from "../lib/pipeline";
import { PASSES, PASS_NAME, rounds, type Pass } from "../lib/rounds";
import { useDeck } from "../state";

export default function Operations() {
  const { date } = useDeck();
  const fleet = useResource<FleetPayload>(api.fleet(date));
  return (
    <Shell crumbs={[{ label: "采集" }]}>
      <Load res={fleet} what="采集结果">
        {(data) => <Body fleet={data} />}
      </Load>
    </Shell>
  );
}

const status = (d: DeviceCard, pass: Pass) => (pass === "basic" ? d.basic_status : d.standard_status) ?? null;
const bad = (d: DeviceCard) => PASSES.filter((p) => status(d, p) === "fail" || d.collect[p]?.success === false).length;

function Body({ fleet }: { fleet: FleetPayload }) {
  const { date, dayRow, link } = useDeck();
  const [picked, setPicked] = useState<string | null>(null);
  const { runs, devices } = fleet;
  const messages = useMemo(() => {
    const m = new Map<string, string>();
    for (const p of PASSES) for (const d of runs[p]?.devices ?? []) if (d.message && !/^ok$/i.test(d.message)) m.set(`${p}-${d.device_id}`, d.message);
    return m;
  }, [runs]);
  // Failures first; the rest in the order the patrol reached them.
  const rows = useMemo(
    () =>
      [...devices].sort(
        (a, b) => bad(b) - bad(a) || (a.collect.basic?.started_at ?? "~").localeCompare(b.collect.basic?.started_at ?? "~") || a.device_id.localeCompare(b.device_id),
      ),
    [devices],
  );
  const districts = useMemo(() => rounds(devices), [devices]);
  const [n, more] = useMore(rows.length, 60, "台", rows.findIndex((d) => d.device_id === picked));
  useEffect(() => {
    if (picked) document.getElementById(`op-${picked}`)?.scrollIntoView({ block: "nearest" });
  }, [picked]);
  const ran = runs.basic || runs.standard;

  return (
    <div className="yx-today">
      <div className="yx-left">
        <Sky title={`采集，${date}`} state={ran ? undefined : "这一夜没有运行采集"}>
          {ran && (
            <Town
              districts={districts}
              selected={picked}
              note={({ id }, d) => {
                const c = devices.find((x) => x.device_id === id)?.collect[d.key as Pass];
                return c ? `${timeOf(c.started_at)} ${c.success === false ? "失败" : `${c.commands_ok}/${c.commands_total}`}` : "";
              }}
              onPick={(id) => setPicked(id === picked ? null : id)}
            >
              {nightlyChain(fleet, dayRow).slice(2).map((s) => (
                <span key={s.key}>
                  {s.name.replace(/拂晓|巡检/, "")} {s.done ? (s.actual ?? s.note ?? "已生成") : "没有"}
                </span>
              ))}
            </Town>
          )}
        </Sky>
        {date === localToday() && <Tonight />}
        <Passes runs={runs} />
        <div className="yx-span">
          <h2>每台设备</h2>
        </div>
        <table className="yx-table yx-ops">
          <thead>
            <tr>
              <th scope="col" rowSpan={2}>
                设备
              </th>
              {PASSES.map((p) => (
                <th key={p} scope="colgroup" colSpan={3}>
                  {PASS_NAME[p]}
                </th>
              ))}
            </tr>
            <tr>
              {PASSES.flatMap((p) =>
                ["命令", "用时", "输出"].map((k) => (
                  <th key={`${p}-${k}`} scope="col" className="yx-n">
                    {k}
                  </th>
                )),
              )}
            </tr>
          </thead>
          <tbody>
            {rows.slice(0, n).map((d) => {
              const { lead, tail } = splitHost(d.hostname ?? d.device_id);
              return (
                <tr key={d.device_id} id={`op-${d.device_id}`} data-on={picked === d.device_id || undefined}>
                  <th scope="row">
                    <Link className="yx-host" to={link(`/deck/device/${d.device_id}`)}>
                      <span>{lead}</span>
                      <b>{tail}</b>
                    </Link>
                  </th>
                  {PASSES.map((p) => (
                    <Cells key={p} card={d} pass={p} message={messages.get(`${p}-${d.device_id}`)} />
                  ))}
                </tr>
              );
            })}
          </tbody>
        </table>
        {more}
        <p className="yx-fine">
          命令没全部成功，多半是机型不支持那条候选命令。驾驶舱不登录设备，也不会补跑；漏跑按 docs/ops-windows-recovery.md「手动恢复」处置。
        </p>
      </div>
      <aside className="yx-side" aria-label="当夜产出和存档">
        <Output fleet={fleet} />
      </aside>
    </div>
  );
}

function Cells({ card, pass, message }: { card: DeviceCard; pass: Pass; message: string | undefined }) {
  const c = card.collect[pass];
  const st = status(card, pass);
  const failed = st === "fail" || c?.success === false;
  if (!c && !failed) {
    return (
      <td colSpan={3} className="yx-quiet">
        没有运行
      </td>
    );
  }
  if (failed) {
    return (
      <td colSpan={3} title={message || c?.error || undefined}>
        <b className="yx-bad">失败</b> {message || c?.error}
        {c && <small> {timeOf(c.started_at)}</small>}
      </td>
    );
  }
  return (
    <>
      <td className="yx-n">{c && (c.commands_ok < c.commands_total ? <b>{`${c.commands_ok}/${c.commands_total}`}</b> : `${c.commands_ok}/${c.commands_total}`)}</td>
      <td className="yx-n">{duration(c?.duration_s)}</td>
      <td className="yx-n">{bytes(c?.bytes)}</td>
    </>
  );
}

const COUNTS: [string, (r: RunSummary) => number | undefined][] = [
  ["应采", (r) => r.eligible_count],
  ["成功", (r) => r.succeeded_count],
  ["失败", (r) => r.failed_count],
  ["跳过", (r) => r.skipped_count],
  ["没轮到", (r) => r.not_attempted_count],
];

function Passes({ runs }: { runs: FleetPayload["runs"] }) {
  return (
    <table className="yx-table yx-passes">
      <thead>
        <tr>
          <th scope="col">一趟</th>
          <th scope="col">时间</th>
          <th scope="col" className="yx-n">
            用时
          </th>
          {COUNTS.map(([k]) => (
            <th key={k} scope="col" className="yx-n">
              {k}
            </th>
          ))}
        </tr>
      </thead>
      <tbody>
        {PASSES.map((p) => {
          const r = runs[p];
          return (
            <tr key={p}>
              <th scope="row">{PASS_NAME[p]}</th>
              {r ? (
                <>
                  <td>
                    {timeOf(r.started_at)} 到 {timeOf(r.finished_at)}
                  </td>
                  <td className="yx-n">{duration(r.duration_s)}</td>
                  {COUNTS.map(([k, get]) => (
                    <td key={k} className="yx-n">
                      {k === "失败" && (get(r) ?? 0) > 0 ? <b className="yx-bad">{num(get(r))}</b> : num(get(r))}
                    </td>
                  ))}
                </>
              ) : (
                <td colSpan={7} className="yx-quiet">
                  没有运行记录
                </td>
              )}
            </tr>
          );
        })}
      </tbody>
    </table>
  );
}

/** Tonight's four steps as the scheduler's logs tell them. */
function Tonight() {
  const p = useResource<PipelinePayload>(api.pipeline());
  if (p.error) return <p className="yx-hold yx-tonight">日批状态没有读到：{p.error.message}</p>;
  if (!p.data) return null;
  if (!p.data.available) return p.data.reason === "demo_root" ? null : <p className="yx-hold yx-tonight">{pipelineSummary(p.data).headline}</p>;
  const data = p.data;
  return (
    <ol className="yx-stages" aria-label="今天的日批">
      {data.stages.map((s) => (
        <li key={s.stage} data-tone={stageTone(s)}>
          <span>{PIPELINE_STAGE_NAME[s.stage].replace("拂晓", "").replace(" · ", "和")}</span>
          <b>{stageLabel(s).replace(" · ", "，")}</b>
          <small>{stageReason(s) || (s.finished_at ? timeOf(s.finished_at) : stageDue(data, s))}</small>
        </li>
      ))}
    </ol>
  );
}

/** What the night left on disk, and the older nights. */
function Output({ fleet }: { fleet: FleetPayload }) {
  const { date, days, setDate, access } = useDeck();
  const { devices, day } = fleet;
  const [all, setAll] = useState(false);
  const of = (pick: (c: NonNullable<DeviceCard["collect"]["basic"]>) => number | null | undefined) =>
    sum(devices.flatMap((d) => PASSES.map((p) => (d.collect[p] ? pick(d.collect[p]!) : null))));
  const facts: [string, string][] = [
    ["命令成功", `${num(of((c) => c.commands_ok))}/${num(of((c) => c.commands_total))}`],
    ["原始输出", bytes(of((c) => c.bytes))],
    ["配置备份", `${devices.filter((d) => d.backup.collected).length} 台，${bytes(sum(devices.map((d) => d.backup.bytes))).replace(" ", "\u00a0")}`],
    ["分析结果", day.has_analysis ? "有" : "没有"],
    ["简报网页", day.exports.daily_inspection_html ? "有" : "没有"],
    ["登记表", day.exports.registration_xlsx ? "有" : "没有"],
  ];
  const file = (has: boolean, held: boolean, name: string, text: string, d: string) =>
    has && access.canDownload ? (
      <a className="yx-on" href={api.export(name, d)}>
        {text}
      </a>
    ) : (
      <span className="yx-quiet">{has ? text : held ? "演示不发布" : `没有${text}`}</span>
    );
  return (
    <article className="yx-brief">
      <h2>当夜产出</h2>
      <dl className="yx-facts yx-facts-top">
        {facts.map(([k, v]) => (
          <div key={k}>
            <dt>{k}</dt>
            <dd>{v}</dd>
          </div>
        ))}
      </dl>
      <section>
        <h3>存档 {days.length} 夜</h3>
        <ul className="yx-archive">
          {(all ? days : days.slice(0, 14)).map((d) => (
            <li key={d.date} data-on={d.date === date || undefined}>
              <button type="button" aria-current={d.date === date ? "date" : undefined} onClick={() => setDate(d.date)}>
                {d.date.slice(5)} {weekday(d.date)}
              </button>
              <span className="yx-quiet">{d.data_present ? `${d.device_count} 台` : "没有数据"}</span>
              {file(d.has_daily_inspection_html, Boolean(d.withheld_exports?.includes("daily_inspection.html")), "daily_inspection.html", "简报", d.date)}
              {file(d.has_registration_xlsx, Boolean(d.withheld_exports?.includes("registration.xlsx")), "registration.xlsx", "登记表", d.date)}
            </li>
          ))}
        </ul>
        {!all && days.length > 14 && (
          <button type="button" className="yx-more" onClick={() => setAll(true)}>
            全部 {days.length} 夜
          </button>
        )}
      </section>
    </article>
  );
}
