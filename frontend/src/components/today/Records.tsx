import type { AnalysisView, AssistPayload } from "../../api/types";
import { logsView } from "../../lib/assist";
import { codeLabel } from "../../lib/status";

/** What the devices themselves wrote, folded under the list: alarm lines, parse notes, unknown log lines. */
export function Records({
  analysis: a,
  assist,
  open,
  onDevice,
}: {
  analysis: AnalysisView;
  assist: AssistPayload | null;
  /** Opened by an old link to a tab of the risk ledger. */
  open: string | null;
  onDevice: (id: string) => void;
}) {
  const alarms = a.alarm_lines ?? [];
  const parse = a.parse_warnings ?? [];
  const logs = logsView(assist);
  const b = assist?.logs;
  const dev = (id: string, host?: string) => (
    <button type="button" className="yx-dev" onClick={() => onDevice(id)}>
      {host ?? id}
    </button>
  );
  if (!alarms.length && !parse.length && !logs.show) return null;
  return (
    <section className="yx-records" aria-labelledby="yx-records-t">
      <h2 id="yx-records-t">原始记录</h2>
      {alarms.length > 0 && (
        <details open={open === "alarms" || undefined}>
          <summary>
            告警原文 <b>{alarms.length}</b>
          </summary>
          <ul>
            {alarms.map((r, i) => (
              <li key={i}>
                <p>
                  {r.severity} {codeLabel(r.code)}　{dev(r.device_id, r.hostname)}
                  {(r.repeat_count ?? 0) > 1 && `　重复 ${r.repeat_count} 次`}
                </p>
                <pre className="yx-raw">{r.sample_full ?? r.sample ?? r.problem}</pre>
              </li>
            ))}
          </ul>
        </details>
      )}
      {parse.length > 0 && (
        <details open={open === "parse" || undefined}>
          <summary>
            解析提示 <b>{parse.length}</b>
          </summary>
          <p className="yx-quiet">命令失败、没能解析，或这个型号确认不支持。状态是“未评估”，不能当作正常；不扣分，也不影响健康设备率。</p>
          <ul>
            {parse.map((w, i) => (
              <li key={i}>
                <p>
                  {codeLabel(w.code)}　{dev(w.device_id, w.hostname)}
                </p>
                <p className="yx-quiet">
                  {w.message}
                  {w.file && `（${w.file}）`}
                </p>
              </li>
            ))}
          </ul>
        </details>
      )}
      {logs.show && b && (
        <details>
          <summary>未识别日志归类</summary>
          <p className="yx-ai-k">{logs.head}</p>
          {logs.note ? (
            <p>{logs.note}</p>
          ) : (
            <>
              <p>{b.summary}</p>
              <p className="yx-quiet">
                现有告警规则没认出的日志{b.line_total != null ? ` ${b.line_total} 类` : ""}。要采纳某一组，请人工核对后通过 PR 写入 alarm_text 规则；这里不改任何告警或风险。
              </p>
              <ul>
                {(b.groups ?? []).map((g) => (
                  <li key={g.label}>
                    <p>
                      <b>{g.label}</b>　{g.devices.join("、")}
                    </p>
                    {g.why && <p>{g.why}</p>}
                    {g.keywords.length > 0 && <p className="yx-quiet">候选关键词：{g.keywords.join("、")}</p>}
                    {g.examples.map((ex, j) => (
                      <pre className="yx-raw" key={j}>
                        {ex.hostname}
                        {ex.count != null && ex.count > 1 ? ` ×${ex.count}` : ""}　{ex.text}
                      </pre>
                    ))}
                  </li>
                ))}
              </ul>
            </>
          )}
        </details>
      )}
    </section>
  );
}
