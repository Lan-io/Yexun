import { api, useResource } from "../api/client";
import type { AssistPayload } from "../api/types";
import { logsView } from "../lib/assist";
import { Panel } from "./ui";

/**
 * LAN-193: model suggestions that group the day's unrecognised log lines, under
 * 「AI 解读 · 仅供参考」. Read-only; nothing here changes alarms or risks. A person
 * reviews a group and, if useful, adds an alarm_text rule by PR. Every string is a
 * React text node, never HTML or Markdown. Example lines come from the program.
 */
export function AssistLogs({ date }: { date: string }) {
  const res = useResource<AssistPayload>(api.assist(date));
  const view = logsView(res.data);
  if (!view.show || !res.data?.logs) return null;
  const b = res.data.logs;
  return (
    <Panel
      idx="R9"
      title="未识别日志归类建议"
      meta={<span className="ai-meta">{view.head}</span>}
      className="ai-logs"
    >
      {view.note ? (
        <p className="ov-ai-note ai-logs-pad">{view.note}</p>
      ) : (
        <div className="ai-logs-pad">
          <p className="ov-ai-text">{b.summary}</p>
          <p className="ov-ai-note">
            现有告警规则未识别的日志{b.line_total != null ? ` ${b.line_total} 类` : ""}；采纳某组请人工核对后通过 PR 写入 alarm_text 规则，这里不改任何告警或风险。
          </p>
          {(b.groups ?? []).map((g, i) => (
            <section className="ai-log-group" key={`${g.label}-${i}`}>
              <h4>
                {g.label}
                {g.devices.length > 0 && <span className="ai-log-devs">{g.devices.join("、")}</span>}
              </h4>
              {g.why && <p>{g.why}</p>}
              {g.keywords.length > 0 && (
                <p className="ai-log-kw">
                  候选关键词：
                  {g.keywords.map((k) => (
                    <code key={k}>{k}</code>
                  ))}
                </p>
              )}
              <ul className="ai-log-ex">
                {g.examples.map((ex, j) => (
                  <li key={`${ex.device_id}-${j}`}>
                    <span>{ex.hostname}{ex.count != null && ex.count > 1 ? ` ×${ex.count}` : ""}</span>
                    <code>{ex.text}</code>
                  </li>
                ))}
              </ul>
            </section>
          ))}
        </div>
      )}
    </Panel>
  );
}
