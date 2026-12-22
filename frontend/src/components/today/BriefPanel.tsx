import type { ReactNode } from "react";
import { Link } from "react-router";
import type { AnalysisView, AssistPayload, DeviceCard } from "../../api/types";
import { assistView, briefSource, splitLead } from "../../lib/assist";
import { signed, timeOf } from "../../lib/format";
import { DAY_RISK_LABEL } from "../../lib/status";
import { AssistRunBar } from "../AssistRunBar";
import { Commands } from "../Copy";

/** The largest CPU and memory moves since the night before. */
function moves(a: AnalysisView, key: "cpu" | "memory") {
  return [...(a.trend?.resources ?? [])]
    .map((r) => ({ id: r.device_id, host: r.hostname ?? r.device_id, now: r[key], delta: r[`${key}_delta`] }))
    .filter((r): r is typeof r & { delta: number } => typeof r.delta === "number" && Math.abs(r.delta) >= 5)
    .sort((x, y) => Math.abs(y.delta) - Math.abs(x.delta))
    .slice(0, 2);
}

/** Model text as plain text. A hostname is kept in one piece instead of breaking at its hyphens. */
function Prose({ text, hosts }: { text: string; hosts: string[] }) {
  const known = hosts.filter(Boolean).sort((x, y) => y.length - x.length);
  const parts: ReactNode[] = [];
  let rest = text;
  while (rest) {
    let at = -1;
    let hit = "";
    for (const h of known) {
      const i = rest.indexOf(h);
      if (i >= 0 && (at < 0 || i < at)) [at, hit] = [i, h];
    }
    if (at < 0) break;
    parts.push(rest.slice(0, at), <span key={parts.length} className="yx-nobr">{hit}</span>);
    rest = rest.slice(at + hit.length);
  }
  return (
    <>
      {parts}
      {rest}
    </>
  );
}

/** The right side when no risk is picked: the model's reading of the night, then what else changed. */
export function BriefPanel({
  analysis: a,
  assist,
  devices,
  link,
  onDevice,
}: {
  analysis: AnalysisView | null;
  assist: AssistPayload | null;
  devices: DeviceCard[];
  link: (path: string) => string;
  onDevice: (id: string) => void;
}) {
  const view = assistView(assist);
  const b = assist?.briefing;
  const { lead, rest } = splitLead(b?.summary);
  const changed = devices.filter((d) => d.backup.status === "changed");
  const missing = devices.filter((d) => d.backup.collected === false);
  const hosts = devices.map((d) => d.hostname ?? "");
  const name = (d: DeviceCard) => (
    <button key={d.device_id} type="button" className="yx-dev" onClick={() => onDevice(d.device_id)}>
      {d.hostname ?? d.device_id}
    </button>
  );
  const facts: [string, ReactNode][] = [];
  if (changed.length) facts.push([`配置变了 ${changed.length} 台`, changed.slice(0, 6).map(name)]);
  if (missing.length) facts.push([`备份缺 ${missing.length} 台`, missing.slice(0, 6).map(name)]);
  if (a) {
    for (const [key, label] of [["cpu", "CPU"], ["memory", "内存"]] as const) {
      const rows = moves(a, key);
      if (!rows.length) continue;
      facts.push([
        `${label} 变化大`,
        rows.map((r) => (
          <span key={r.id} className="yx-move">
            <button type="button" className="yx-dev" onClick={() => onDevice(r.id)}>
              {r.host}
            </button>
            {r.now}%，{signed(r.delta, 1)} 点
          </span>
        )),
      ]);
    }
  }
  return (
    <article className="yx-brief" aria-labelledby="yx-brief-t">
      <header>
        <h2 id="yx-brief-t">当天简报</h2>
        <p className="yx-quiet">
          {a
            ? `${timeOf(a.generated_at).slice(0, 5)} 生成${a.risk_level ? `，整体风险${DAY_RISK_LABEL[a.risk_level] ?? a.risk_level}` : ""}。${briefSource(assist)}`
            : "这一天没有简报，风险只由夜间简报判定。"}
        </p>
      </header>

      {a && view.show && b && (
        <section className="yx-ai" aria-label={view.head}>
          <p className="yx-ai-k">{view.head}</p>
          {view.note ? (
            <p>{view.note}</p>
          ) : (
            <>
              <p className="yx-lead">
                <Prose text={lead} hosts={hosts} />
              </p>
              {rest && (
                <p>
                  <Prose text={rest} hosts={hosts} />
                </p>
              )}
              {b.focus && b.focus.length > 0 && (
                <ul className="yx-focus" aria-label="值得关注的设备">
                  {b.focus.map((f) => (
                    <li key={`${f.device_id}-${f.note}`}>
                      <button type="button" className="yx-dev" onClick={() => onDevice(f.device_id)}>
                        {f.hostname}
                      </button>
                      <span>{f.note}</span>
                    </li>
                  ))}
                </ul>
              )}
              {b.commands && b.commands.length > 0 && (
                <details>
                  <summary>排查命令 {b.commands.length} 条</summary>
                  <p className="yx-ai-k">只读命令，请人工登录设备执行，平台不执行。</p>
                  <Commands rows={b.commands} />
                </details>
              )}
            </>
          )}
        </section>
      )}

      {facts.length > 0 && (
        <section>
          <h3>这一夜还有</h3>
          <dl className="yx-also">
            {facts.map(([k, v]) => (
              <div key={k}>
                <dt>{k}</dt>
                <dd>{v}</dd>
              </div>
            ))}
          </dl>
          {changed.length > 0 && (
            <Link className="yx-more" to={link("/deck/backups")}>
              看配置差异
            </Link>
          )}
        </section>
      )}

      {/* LAN-237: administrators see when the model pass last ran and can start it */}
      <AssistRunBar />
    </article>
  );
}
