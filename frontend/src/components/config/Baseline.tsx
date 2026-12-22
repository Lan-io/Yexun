import { useState } from "react";
import { api, useResource } from "../../api/client";
import type { BaselinePayload } from "../../api/types";
import { baselineRows, baselineSummaryText, lineRef, ruleCounts } from "../../lib/baseline";
import { AssistBaseline } from "../AssistConfig";
import { useMore } from "../More";
import { Seg } from "../Seg";

/** Deterministic rules over the newest backup of each device. Display only: no P0–P3, no health rate. */
export function Baseline({ date }: { date: string }) {
  const res = useResource<BaselinePayload>(api.baseline(date));
  const data = res.data && res.data.date === date ? res.data : null;
  const [every, setEvery] = useState(false);
  const [rule, setRule] = useState<string | null>(null);
  const counts = ruleCounts(data).filter((r) => r.count > 0);
  const rows = baselineRows(data, !every).filter(({ device }) => !rule || device.hits.some((h) => h.rule_id === rule));
  const [n, more] = useMore(rows.length, 20, "台");
  return (
    <section className="yx-base" aria-labelledby="yx-base-t">
      <div className="yx-span">
        <h2 id="yx-base-t">基线检查</h2>
        {data && !data.error && (
          <Seg
            label="看哪些设备"
            options={[
              { key: "", label: "不合规" },
              { key: "all", label: "全部" },
            ]}
            value={every ? "all" : ""}
            onChange={(v) => setEvery(v === "all")}
          />
        )}
      </div>
      {res.error ? (
        <p className="yx-hold">
          没有读到：{res.error.message}{" "}
          <button type="button" className="yx-on" onClick={res.retry}>
            重试
          </button>
        </p>
      ) : !data ? (
        <p className="yx-quiet yx-wait">正在检查</p>
      ) : data.error ? (
        <p className="yx-hold">规则文件读不出来：{data.error}</p>
      ) : (
        <>
          <p className="yx-quiet">{baselineSummaryText(data)}。只作展示，不算进风险级别和健康设备率。</p>
          {counts.length > 0 && (
            <div className="yx-rules" role="group" aria-label="按规则筛选">
              {counts.map((r) => (
                <button key={r.id} type="button" aria-pressed={rule === r.id} onClick={() => setRule(rule === r.id ? null : r.id)}>
                  {r.title} <b>{r.count}</b>
                </button>
              ))}
            </div>
          )}
          <AssistBaseline date={date} />
          <div className="yx-records yx-records-in">
            {rows.slice(0, n).map(({ device: d, note }) => (
              <details key={d.device_id}>
                <summary>
                  <span className="yx-base-h">{d.hostname}</span>
                  <small>{note || (d.hits.length ? d.hits.map((h) => h.title).join("，") : "合规")}</small>
                </summary>
                <ul>
                  {d.hits.map((h) => (
                    <li key={h.rule_id}>
                      {h.title} <small className="yx-quiet">{lineRef(h.line_nos)}</small>
                      {h.lines.length > 0 && <pre className="yx-raw">{h.lines.join("\n")}</pre>}
                    </li>
                  ))}
                  <li className="yx-quiet">
                    {d.management_ip} {d.vendor}
                    {d.backup_date && `，检查的是 ${d.backup_date} 的备份`}
                  </li>
                </ul>
              </details>
            ))}
            {more}
            {rows.length === 0 && <p className="yx-none">没有设备命中规则。</p>}
            <details>
              <summary>
                规则说明 <b>{data.rules.length}</b>
              </summary>
              <ul>
                {data.rules.map((r) => (
                  <li key={r.id}>
                    <b>{r.title}</b> <small className="yx-quiet">{r.vendors.join("，")}</small>
                    <p>{r.why}</p>
                  </li>
                ))}
              </ul>
            </details>
          </div>
        </>
      )}
    </section>
  );
}
