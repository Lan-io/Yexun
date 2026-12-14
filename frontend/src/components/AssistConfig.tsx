import { api, useResource } from "../api/client";
import type { AssistPayload } from "../api/types";
import { baselineAssistView, configChangeView } from "../lib/assist";

/**
 * LAN-195: config-level model commentary, under 「AI 解读 · 仅供参考」. Read-only;
 * shown only when a model host that accepts the config level produced it. The diff
 * and the baseline verdicts above it come from the program; the model only explains.
 * Every string is a React text node, never HTML or Markdown.
 */
export function AssistConfigChange({ date, deviceId }: { date: string; deviceId: string }) {
  const res = useResource<AssistPayload>(api.assist(date));
  const view = configChangeView(res.data, deviceId);
  const c = res.data?.config_changes?.[deviceId];
  if (!view.show || !c) return null;
  return (
    <aside className="ov-ai ai-cfg" data-tone={view.tone} aria-label={`${view.head} 配置变更解读`}>
      <div className="ov-ai-hd">
        <span className="label">{view.head}</span>
      </div>
      {view.note ? (
        <p className="ov-ai-note">{view.note}</p>
      ) : (
        <>
          <p className="ov-ai-text">{c.summary}</p>
          {c.changes && c.changes.length > 0 && (
            <ul className="ov-ai-list">
              {c.changes.map((row, i) => (
                <li key={`c-${i}`}>
                  {row.sections.length > 0 && <span className="ai-cfg-sec">{row.sections.join(" · ")}</span>}
                  {row.what}
                  {row.impact && <span className="ai-cfg-impact">{row.impact}</span>}
                </li>
              ))}
            </ul>
          )}
        </>
      )}
    </aside>
  );
}

export function AssistBaseline({ date }: { date: string }) {
  const res = useResource<AssistPayload>(api.assist(date));
  const view = baselineAssistView(res.data);
  const b = res.data?.baseline;
  if (!view.show || !b) return null;
  return (
    <aside className="ov-ai ai-cfg" data-tone={view.tone} aria-label={`${view.head} 基线不合规解释`}>
      <div className="ov-ai-hd">
        <span className="label">{view.head}</span>
      </div>
      {view.note ? (
        <p className="ov-ai-note">{view.note}</p>
      ) : (
        <>
          <p className="ov-ai-text">{b.summary}</p>
          <p className="ov-ai-note">合不合规由规则判定；下面只是模型对原因的解释。</p>
          {b.rules && b.rules.length > 0 && (
            <ul className="ov-ai-list">
              {b.rules.map((row) => (
                <li key={row.rule_id}>
                  <b>{row.title ?? row.rule_id}</b>：{row.explanation}
                </li>
              ))}
            </ul>
          )}
        </>
      )}
    </aside>
  );
}
