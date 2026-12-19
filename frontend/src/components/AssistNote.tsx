import { api, useResource } from "../api/client";
import type { AssistPayload } from "../api/types";
import { assistView } from "../lib/assist";

/**
 * LAN-192: the model's briefing summary for the selected day, under
 * 「AI 解读 · 仅供参考」. Read-only; the cockpit never calls a model. Every string
 * is rendered as a text node (escaped by React), never as HTML or Markdown.
 * Nothing on the page (risk level, health rate, scores) depends on it.
 */
export function AssistNote({ date }: { date: string }) {
  const res = useResource<AssistPayload>(api.assist(date));
  const view = assistView(res.data);
  if (!view.show || !res.data) return null;
  const b = res.data.briefing;
  return (
    <aside className="ov-ai" data-tone={view.tone} aria-label={view.head}>
      {view.note ? (
        <>
          <div className="ov-ai-hd">
            <span className="label">{view.head}</span>
          </div>
          <p className="ov-ai-note">{view.note}</p>
        </>
      ) : (
        // LAN-220: one line by default, opened on demand.
        <details>
          <summary>
            <span className="label">{view.head}</span>
            <span className="ov-ai-peek">{b.summary}</span>
          </summary>
          <p className="ov-ai-text">{b.summary}</p>
          {b.focus && b.focus.length > 0 && (
            <ul className="ov-ai-list">
              {b.focus.map((row) => (
                <li key={`f-${row.device_id}-${row.note}`}>
                  <b>{row.hostname}</b>：{row.note}
                </li>
              ))}
            </ul>
          )}
          {b.commands && b.commands.length > 0 && (
            <ul className="ov-ai-list ov-ai-cmd" aria-label="建议只读命令">
              {b.commands.map((row) => (
                <li key={`c-${row.device_id}-${row.command}`}>
                  <span>{row.hostname}</span> <code>{row.command}</code>
                </li>
              ))}
            </ul>
          )}
        </details>
      )}
    </aside>
  );
}
