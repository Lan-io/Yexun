// LAN-194: configuration baseline hits per device (deterministic rules, no model).
// Display only: hits do not enter P0–P3 or the health rate. Lines are redacted on the
// server and rendered as plain text.
import { useState } from "react";
import { api, useResource } from "../api/client";
import type { BaselinePayload } from "../api/types";
import { baselineRows, baselineSummaryText, lineRef, ruleCounts } from "../lib/baseline";
import { AssistBaseline } from "./AssistConfig";
import { shortDate } from "../lib/format";
import { Empty, ErrorNote, Loader } from "./ui";

export function BackupBaseline({ date }: { date: string }) {
  const res = useResource<BaselinePayload>(api.baseline(date));
  const data = res.data && res.data.date === date ? res.data : null;
  const [hitsOnly, setHitsOnly] = useState(true);
  if (res.error) return <ErrorNote error={res.error} onRetry={res.retry} />;
  if (!data) return <Loader text="检查配置基线" />;
  if (data.error) return <Empty title="基线规则文件无法读取" hint={data.error} />;
  const rows = baselineRows(data, hitsOnly);
  const counts = ruleCounts(data).filter((r) => r.count > 0);
  return (
    <section className="panel bl-panel" aria-label="配置基线检查">
      <div className="bl-hd">
        <p className="bl-sum">{baselineSummaryText(data)}</p>
        <label className="bl-toggle">
          <input type="checkbox" checked={hitsOnly} onChange={(e) => setHitsOnly(e.target.checked)} />
          只看有不合规项的设备
        </label>
      </div>
      <p className="muted bl-note">
        按规则文件检查每台设备 {shortDate(date)} 及之前最近一次的备份；只展示，不计入 P0–P3 与健康设备率，不连设备、不调用模型。
      </p>
      {counts.length > 0 && (
        <ul className="bl-rules" aria-label="各规则命中设备数">
          {counts.map((r) => (
            <li key={r.id}>
              <span className="label">{r.category}</span>
              {r.title}
              <b className="mono">{r.count}</b>
            </li>
          ))}
        </ul>
      )}
      <AssistBaseline date={date} />
      {rows.length === 0 ? (
        <p className="muted bl-empty">{hitsOnly ? "没有设备命中基线规则。" : "设备清单为空。"}</p>
      ) : (
        <div className="bl-list">
          {rows.map(({ device: d, note }) => (
            <section className="bl-dev" key={d.device_id}>
              <h4>
                <b>{d.hostname}</b>
                <span className="mono">{d.management_ip}</span>
                <span className="label">{d.vendor}</span>
                {d.backup_date && <span className="muted mono">备份 {shortDate(d.backup_date)}</span>}
                {note ? <span className="muted">{note}</span> : d.hits.length === 0 ? <span className="bl-ok">合规</span> : null}
              </h4>
              {d.hits.length > 0 && (
                <ul>
                  {d.hits.map((h) => (
                    <li key={h.rule_id}>
                      <span className="bl-hit">{h.title}</span>
                      <span className="muted mono">{lineRef(h.line_nos)}</span>
                      {h.lines.map((line, i) => (
                        <code key={i}>{line}</code>
                      ))}
                    </li>
                  ))}
                </ul>
              )}
            </section>
          ))}
        </div>
      )}
      <details className="bl-why">
        <summary>规则说明（{data.rules.length} 条）</summary>
        <dl>
          {data.rules.map((r) => (
            <div key={r.id}>
              <dt>
                {r.title} <span className="muted">{r.vendors.join(" / ")}</span>
              </dt>
              <dd>{r.why}</dd>
            </div>
          ))}
        </dl>
      </details>
    </section>
  );
}
