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
    <aside className="yx-ai yx-ai-block" aria-label={`${view.head} 配置变更解读`}>
      <p className="yx-ai-k">{view.head}</p>
      {view.note ? (
        <p>{view.note}</p>
      ) : (
        <>
          <p>{c.summary}</p>
          {c.changes && c.changes.length > 0 && (
            <ul>
              {c.changes.map((row, i) => (
                <li key={`c-${i}`}>
                  {row.sections.length > 0 && <code>{row.sections.join("，")}</code>}
                  {row.what}
                  {row.impact && <small>{row.impact}</small>}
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
    <aside className="yx-ai yx-ai-block" aria-label={`${view.head} 基线不合规解释`}>
      <p className="yx-ai-k">{view.head}</p>
      {view.note ? (
        <p>{view.note}</p>
      ) : (
        <>
          <p>{b.summary}</p>
          <p>合不合规由规则判定；下面只是模型对原因的解释。</p>
          {b.rules && b.rules.length > 0 && (
            <ul>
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
