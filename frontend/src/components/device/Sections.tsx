import { useState } from "react";
import type { ReactNode } from "react";
import { Link } from "react-router";
import type { DevicePayload, MetaDetail, RiskRow, TempItem } from "../../api/types";
import { bytes, kb, num, pct, timeOf } from "../../lib/format";
import { TREND_LABEL, codeLabel, roleLabel, severityRank, typeLabel } from "../../lib/status";

export const SECTIONS = [
  ["risk", "问题"],
  ["env", "电源、风扇、温度"],
  ["if", "端口"],
  ["log", "告警与日志"],
  ["res", "内存明细"],
  ["clock", "时钟"],
  ["stack", "堆叠"],
  ["cfg", "配置备份"],
  ["id", "身份"],
  ["cmd", "采集命令"],
] as const;

export type SectionKey = (typeof SECTIONS)[number][0];

export function Section({ k, note, children }: { k: SectionKey; note?: ReactNode; children: ReactNode }) {
  return (
    <section id={`sec-${k}`} className="yx-sec">
      <div className="yx-sec-h">
        <h2>{SECTIONS.find((s) => s[0] === k)?.[1]}</h2>
        {note && <p>{note}</p>}
      </div>
      <div className="yx-sec-b">{children}</div>
    </section>
  );
}

function Pairs({ rows }: { rows: [string, ReactNode][] }) {
  return (
    <dl className="yx-pairs">
      {rows.map(([k, v]) => (
        <div key={k}>
          <dt>{k}</dt>
          <dd>{v}</dd>
        </div>
      ))}
    </dl>
  );
}

const text = (v: unknown) => (v === null || v === undefined || v === "" ? "—" : String(v));

export function Problems({ d, days }: { d: DevicePayload; days: (row: RiskRow) => ReactNode }) {
  const an = d.analysis;
  if (!an.present) return <p className="yx-quiet">这一夜没有简报。风险只由简报判定，这里不自己推算。</p>;
  const risks = [...(an.risks ?? [])].sort((a, b) => severityRank(a.severity) - severityRank(b.severity));
  const gone = an.trend?.available ? an.trend.resolved : [];
  return (
    <>
      {risks.length === 0 && <p className="yx-quiet">简报在这台设备上没有发现问题。</p>}
      {risks.map((r, i) => (
        <article key={i} className="yx-prob">
          <h3>
            <span className="yx-sev" data-s={(r.severity ?? "").toUpperCase()}>
              {r.severity}
            </span>
            {codeLabel(r.code)}
            <small>
              {days(r)}
              {r.deduction !== undefined && `，扣 ${r.deduction} 分`}
            </small>
          </h3>
          <p>{r.problem}</p>
          <dl>
            {r.impact && (
              <>
                <dt>影响</dt>
                <dd>{r.impact}</dd>
              </>
            )}
            {r.recommendation && (
              <>
                <dt>建议</dt>
                <dd>{r.recommendation}</dd>
              </>
            )}
          </dl>
          {(r.sample_full ?? r.sample) && <pre className="yx-raw">{r.sample_full ?? r.sample}</pre>}
        </article>
      ))}
      {gone.length > 0 && (
        <p className="yx-quiet">
          {TREND_LABEL.resolved}：{gone.map((r) => `${codeLabel(r.code)}${r.port ? ` ${r.port}` : ""}`).join("、")}
        </p>
      )}
      {(an.parse_warnings ?? []).map((w, i) => (
        <p key={i} className="yx-hold">
          <b>{codeLabel(w.code)}</b> {w.message}
        </p>
      ))}
    </>
  );
}

const chassis = (c: unknown) => (c === null || c === undefined ? "" : `${c} 框 `);
const FAULT = /fault|fail|abnormal|error/i;

/** The state is shown as the device wrote it. Only a problem the report raised gets a colour. */
function Parts({ rows, sev }: { rows: { name: string; state: string; more: string }[]; sev: string | undefined }) {
  return (
    <ul className="yx-parts">
      {rows.map((r, i) => (
        <li key={i} data-s={sev && FAULT.test(r.state) ? sev : undefined}>
          <span>{r.name}</span>
          <b>{r.state || "—"}</b>
          <small>{r.more}</small>
        </li>
      ))}
    </ul>
  );
}

function Thermals({ items }: { items: TempItem[] }) {
  return (
    <ul className="yx-temps">
      {items.map((t, i) => {
        const now = t.current_c ?? null;
        const top = t.upper_c ?? null;
        const bad = Boolean(t.status) && !/normal|ok/i.test(String(t.status));
        return (
          <li key={i} data-bad={bad || undefined}>
            <span>
              {chassis(t.chassis)}
              {t.slot !== null && t.slot !== undefined ? `槽 ${t.slot} ` : ""}
              {t.sensor}
            </span>
            <i>{now !== null && top ? <i style={{ width: `${Math.min(100, (now / top) * 100)}%` }} /> : null}</i>
            <b>{now === null ? "—" : `${num(now)}°`}</b>
            <small>{top === null ? "上限未标" : `上限 ${num(top)}°`}</small>
          </li>
        );
      })}
    </ul>
  );
}

export function Environment({ d }: { d: DevicePayload }) {
  const env = d.environment;
  if (!env) return <p className="yx-quiet">这一夜没有环境数据。</p>;
  const sevOf = (codes: string[]) =>
    (d.analysis.risks ?? [])
      .filter((r) => codes.includes(r.code ?? ""))
      .map((r) => (r.severity ?? "").toUpperCase())
      .sort()[0];
  const power = (env.power?.items ?? []).map((p) => ({
    name: `${chassis(p.chassis)}${text(p.id)}`,
    state: String(p.state ?? ""),
    more: [p.online, p.mode && p.mode !== "-" ? p.mode : "", p.role].filter(Boolean).join(" "),
  }));
  const fans = (env.fans?.items ?? []).map((f) => ({
    name: `${chassis(f.chassis)}${text(f.id)}`,
    state: String(f.state ?? ""),
    more: [f.online, f.speed, f.mode].filter(Boolean).join(" "),
  }));
  const temps = env.temperature?.items ?? [];
  const t = d.card.temperature;
  return (
    <>
      <h3>
        电源 <small>{`${env.power?.supplying ?? "—"} 块在供电，${env.power?.present ?? "—"} 块在位，${env.power?.count ?? "—"} 个槽`}</small>
      </h3>
      {power.length ? <Parts rows={power} sev={sevOf(["env_power_fault", "alarm_power_fault"])} /> : <p className="yx-quiet">没有逐块数据</p>}
      <h3>
        风扇 <small>{`${env.fans?.present ?? "—"} 个在位，${env.fans?.count ?? "—"} 个槽`}</small>
      </h3>
      {fans.length ? <Parts rows={fans} sev={sevOf(["env_fan_fault"])} /> : <p className="yx-quiet">没有逐个数据</p>}
      <h3>
        温度{" "}
        <small>
          {`${env.temperature?.count ?? temps.length} 个测点，最高 ${num(env.temperature?.max_c)}°C`}
          {typeof t?.headroom_ratio === "number" ? `，到上限的 ${Math.round(t.headroom_ratio * 100)}%` : temps.length ? "，上限未标" : ""}
          {(env.temperature?.abnormal ?? 0) > 0 && `，异常 ${env.temperature?.abnormal} 个`}
        </small>
      </h3>
      {temps.length ? <Thermals items={temps} /> : <p className="yx-quiet">没有逐点数据</p>}
    </>
  );
}

const PORT: Record<string, string> = { up: "up", down: "down", admin_down: "关闭" };

export function Ports({ d }: { d: DevicePayload }) {
  const [state, setState] = useState("");
  const t = d.interfaces?.totals;
  if (!d.interfaces || !t) return <p className="yx-quiet">这一夜没有端口数据。</p>;
  const all = d.interfaces.sample;
  const rows = all.filter((r) => !state || r.state === state);
  const err = (v: number | null | undefined) => (v === null || v === undefined ? "未上报" : num(v));
  return (
    <>
      <Pairs
        rows={[
          ["up", num(t.up)],
          ["down", num(t.down)],
          ["关闭", num(t.admin_down)],
          ["其他", num(t.other)],
          ["入方向错误包", err(t.error_in_sum)],
          ["出方向错误包", err(t.error_out_sum)],
        ]}
      />
      <p className="yx-quiet">错误包是端口的原始累计数，不定级别，也不扣分。</p>
      <div className="yx-filter yx-filter-in">
        <div role="group" aria-label="按端口状态筛选">
          {["up", "down", "admin_down"].map((k) => {
            const n = all.filter((r) => r.state === k).length;
            return n ? (
              <button key={k} type="button" aria-pressed={state === k} onClick={() => setState(state === k ? "" : k)}>
                {PORT[k]} {n}
              </button>
            ) : null;
          })}
        </div>
        <span className="yx-quiet">{(t.total ?? 0) > all.length ? `每台最多留 ${all.length} 行原始输出` : `共 ${all.length} 行`}</span>
      </div>
      <div className="yx-scroll">
        <table className="yx-table yx-plain">
          <thead>
            <tr>
              <th scope="col">端口</th>
              <th scope="col">状态</th>
              <th scope="col">设备原文</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r, i) => {
              const line = (r.line ?? "").trim();
              return (
                <tr key={i}>
                  <th scope="row">{r.name}</th>
                  <td>{PORT[r.state ?? ""] ?? text(r.state)}</td>
                  <td className="yx-mono">{r.name && line.startsWith(r.name) ? line.slice(r.name.length).trim() : line}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </>
  );
}

const LEVEL = /\/(\d)\//;

export function Logs({ d }: { d: DevicePayload }) {
  const al = d.alarms;
  const [q, setQ] = useState("");
  if (!al) return <p className="yx-quiet">这一夜没有告警和日志数据。</p>;
  const lines = d.analysis.alarm_lines ?? [];
  const events = al.events.filter((e) => !q || e.toLowerCase().includes(q.toLowerCase()));
  const missing = al.active_count === null || al.active_count === undefined;
  const doubt = al.outcome === "unevaluated" || (missing && Boolean(d.card.parse_warning || (d.analysis.parse_warnings?.length ?? 0) > 0));
  return (
    <>
      {doubt && (
        <p className="yx-hold">
          <b>活跃告警未评估</b> 没有取到有效的告警表，不能当作没有告警。
        </p>
      )}
      <Pairs
        rows={[
          ["活跃告警", missing ? "未评估" : num(al.active_count)],
          ["最高级别", text(al.max_severity)],
          ["Trap", num(al.trap_count)],
          ["日志", num(al.log_count)],
          ["近 24 小时", num(al.recent_log_last_24h_count)],
        ]}
      />
      {al.active_sample.length > 0 && <pre className="yx-raw">{al.active_sample.join("\n")}</pre>}
      {lines.length > 0 && (
        <>
          <h3>
            简报判读出的告警 <small>{lines.length} 条</small>
          </h3>
          <ul className="yx-judged">
            {lines.map((r, i) => (
              <li key={i}>
                <span className="yx-sev" data-s={(r.severity ?? "").toUpperCase()}>
                  {r.severity}
                </span>
                <div>
                  <b>{codeLabel(r.code)}</b>
                  <code>{r.sample_full ?? r.sample}</code>
                </div>
              </li>
            ))}
          </ul>
        </>
      )}
      <h3>
        近期日志 <small>{q ? `${events.length}/${al.events.length} 条` : `${al.events.length} 条，采集账号自己的登录也会在里面`}</small>
      </h3>
      {d.card.clock_unreliable && <p className="yx-quiet">这台设备时钟不可靠，日志上的时间不能直接信。</p>}
      {al.events.length > 0 && (
        <>
          <div className="yx-filter yx-filter-in">
            <input type="search" aria-label="筛选日志" placeholder="筛选日志" value={q} onChange={(e) => setQ(e.target.value)} />
          </div>
          <ol className="yx-logs yx-scroll">
            {events.map((e, i) => (
              <li key={i} data-lv={LEVEL.exec(e)?.[1]}>
                {e}
              </li>
            ))}
          </ol>
        </>
      )}
    </>
  );
}

export function Memory({ d }: { d: DevicePayload }) {
  const slots = d.resources?.memory?.slots ?? [];
  const m = d.resources?.memory;
  const an = d.analysis;
  return (
    <>
      <Pairs
        rows={[
          ["已用", text(m?.used)],
          ["总量", text(m?.total)],
          ["CPU 在全网", an.cpu_rank ? `第 ${an.cpu_rank}` : "—"],
          ["内存在全网", an.memory_rank ? `第 ${an.memory_rank}` : "—"],
        ]}
      />
      {(d.resources?.cpu?.raw_summary || m?.raw_summary) && (
        <pre className="yx-raw">{[d.resources?.cpu?.raw_summary, m?.raw_summary].filter(Boolean).join("\n")}</pre>
      )}
      {slots.length > 0 && (
        <table className="yx-table yx-plain">
          <thead>
            <tr>
              <th scope="col">槽</th>
              <th scope="col" className="yx-n">占用</th>
              <th scope="col" className="yx-n">已用</th>
              <th scope="col" className="yx-n">空闲</th>
              <th scope="col" className="yx-n">总量</th>
            </tr>
          </thead>
          <tbody>
            {slots.map((s, i) => (
              <tr key={i}>
                <th scope="row">{i}</th>
                <td className="yx-n">{pct(s.using_percent, 1)}</td>
                <td className="yx-n">{kb(s.used_kb)}</td>
                <td className="yx-n">{kb(s.free_kb)}</td>
                <td className="yx-n">{kb(s.total_kb)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </>
  );
}

export function Clock({ d }: { d: DevicePayload }) {
  const c = d.clock;
  if (!c) return <p className="yx-quiet">这一夜没有时钟数据。</p>;
  const u = d.card.clock_unreliable;
  return (
    <Pairs
      rows={[
        ["设备时间", text(c.device_time)],
        ["时区", text(c.timezone)],
        ["NTP", c.ntp_synchronized === false ? "未同步" : c.ntp_synchronized ? "已同步" : "未知"],
        ["可信", u ? "不可信，NTP 未对齐" : u === false ? "可信" : "—"],
        ["NTP 原文", text(c.ntp_detail)],
      ]}
    />
  );
}

export function Stack({ d }: { d: DevicePayload }) {
  const members = d.stack?.members ?? [];
  const type = String(d.stack?.stack_type ?? "").toLowerCase();
  if (!members.length && (!type || type === "none")) return <p className="yx-quiet">单机，没有发现堆叠、CSS、IRF 或 HA 成员。</p>;
  const keys = [...new Set(members.flatMap((m) => Object.keys(m)))];
  return (
    <>
      <p className="yx-quiet">{[type.toUpperCase(), `${members.length} 个成员`].filter(Boolean).join("，")}</p>
      <div className="yx-scroll">
        <table className="yx-table yx-plain">
          <thead>
            <tr>
              {keys.map((k) => (
                <th key={k} scope="col">
                  {k}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {members.map((m, i) => (
              <tr key={i}>
                {keys.map((k) => (
                  <td key={k}>{text(m[k])}</td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  );
}

export function Backup({ d, date, canDownload }: { d: DevicePayload; date: string; canDownload: boolean }) {
  const b = d.card.backup;
  return (
    <>
      <Pairs
        rows={[
          ["当日备份", d.config_backup?.collected ? "有" : "没有"],
          ["大小", bytes(d.config_backup?.bytes)],
          ["对比上一份", `${b.label ?? "—"}${b.previous_date ? `，上一份 ${b.previous_date}` : ""}`],
        ]}
      />
      {b.change_summary && <pre className="yx-raw">{b.change_summary}</pre>}
      <p>
        <Link
          className="yx-more"
          to={`/deck/backups?date=${date}&month=${date.slice(0, 7)}${b.status === "changed" ? `&diff=${encodeURIComponent(`${d.card.device_id}@${date}`)}` : ""}`}
        >
          {b.status === "changed" ? "看这次改了哪几行" : canDownload ? "按日查看和下载" : "按日查看"}
        </Link>
      </p>
    </>
  );
}

const VERSION: [string, string][] = [
  ["vrp_version", "VRP"],
  ["comware_version", "Comware"],
  ["conplat_version", "Conplat"],
  ["software_release", "补丁版本"],
];

export function Identity({ d }: { d: DevicePayload }) {
  const id = d.identity ?? {};
  const inv = d.inventory ?? {};
  const list = (k: string) => (Array.isArray(id[k]) ? (id[k] as unknown[]).map(String) : []);
  const serials = [...new Set([...list("serial_numbers"), ...list("esns")])];
  return (
    <>
      <Pairs
        rows={[
          ["设备编号", text(inv.id ?? d.card.device_id)],
          ["型号", text(id.model ?? d.card.model_full)],
          ["软件版本", text(id.software_version)],
          ...VERSION.filter(([k]) => id[k] && id[k] !== id.software_version).map(([k, name]): [string, ReactNode] => [name, text(id[k])]),
          ["运行时长", text(id.uptime)],
          ["主序列号", text(id.serial_number)],
          ["站点", text(inv.site)],
          ["类型", `${typeLabel(String(inv.device_type ?? ""))}，${roleLabel(String(inv.role ?? ""))}`],
          ["启用", inv.enabled === false ? "否" : "是"],
          ["最近核验", text(inv.last_verified)],
          ["备注", Array.isArray(inv.notes) ? text(inv.notes.filter(Boolean).join("；")) : text(inv.notes)],
        ]}
      />
      {serials.length > 1 && (
        <>
          <h3>
            部件序列号 <small>{serials.length} 个</small>
          </h3>
          <p className="yx-serials">{serials.join("　")}</p>
        </>
      )}
    </>
  );
}

function Commands({ name, meta }: { name: string; meta: MetaDetail | null }) {
  if (!meta) return <p className="yx-quiet">{name}：这一夜没有运行。</p>;
  const ok = meta.commands.filter((c) => c.ok).length;
  return (
    <details>
      <summary>
        {name} <b>{ok}/{meta.commands.length}</b>{" "}
        <small>
          {timeOf(meta.started_at)} 到 {timeOf(meta.finished_at)}
          {meta.error && `，${meta.error}`}
        </small>
      </summary>
      <div className="yx-scroll">
        <table className="yx-table yx-plain">
          <thead>
            <tr>
              <th scope="col">命令</th>
              <th scope="col">结果</th>
              <th scope="col" className="yx-n">输出</th>
            </tr>
          </thead>
          <tbody>
            {meta.commands.map((c, i) => (
              <tr key={i}>
                <th scope="row">
                  {c.command}
                  {c.error && <small>{c.error}</small>}
                </th>
                <td>
                  {c.ok ? "成功" : "失败"}
                  {!c.ok && c.required ? "，必需" : ""}
                </td>
                <td className="yx-n">{bytes(c.bytes)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </details>
  );
}

export function CommandLog({ d }: { d: DevicePayload }) {
  return (
    <div className="yx-records yx-records-in">
      <Commands name="基础巡检" meta={d.commands.basic} />
      <Commands name="标准巡检" meta={d.commands.standard} />
    </div>
  );
}
