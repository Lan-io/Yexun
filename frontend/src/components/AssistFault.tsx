import type { AssistPayload } from "../api/types";
import { faultGuideKey, faultGuideView } from "../lib/assist";

/**
 * LAN-199: 「故障指导」 card under one risk row, labelled 「AI 解读 · 仅供参考」.
 * Possible causes, troubleshooting steps and read-only commands (checked on the server
 * before they were kept). Display only: nothing here changes the risk, its level or the
 * report, and the cockpit never runs a command. Every string is a React text node,
 * never HTML or Markdown.
 */
export function AssistFault({ payload, deviceId, code }: { payload: AssistPayload | null | undefined; deviceId: string; code: string | undefined }) {
  const view = faultGuideView(payload, deviceId, code);
  const g = payload?.fault_guides?.[faultGuideKey(deviceId, code)];
  if (!view.show || !g) return null;
  return (
    <aside className="ov-ai ai-fault" data-tone={view.tone} aria-label={`故障指导 · ${view.head}`}>
      <div className="ov-ai-hd">
        <span className="ai-fault-title">故障指导</span>
        <span className="label">{view.head}</span>
        {view.since && <span className="label">{view.since}</span>}
      </div>
      {view.note ? (
        <p className="ov-ai-note">{view.note}</p>
      ) : (
        <>
          <h5>可能原因</h5>
          <ul className="ov-ai-list">
            {(g.causes ?? []).map((c, i) => (
              <li key={`c-${i}`}>{c}</li>
            ))}
          </ul>
          <h5>排查步骤</h5>
          <ol className="ov-ai-list">
            {(g.steps ?? []).map((s, i) => (
              <li key={`s-${i}`}>{s}</li>
            ))}
          </ol>
          {g.commands && g.commands.length > 0 && (
            <>
              <h5>建议只读命令（请人工登录执行，平台不执行）</h5>
              <ul className="ov-ai-list ov-ai-cmd" aria-label="建议只读命令">
                {g.commands.map((row) => (
                  <li key={`k-${row.device_id}-${row.command}`}>
                    <code>{row.command}</code>
                  </li>
                ))}
              </ul>
            </>
          )}
        </>
      )}
    </aside>
  );
}
