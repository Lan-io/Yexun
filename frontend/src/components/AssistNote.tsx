import { useEffect, useRef, useState } from "react";
import type { FocusEvent, ReactNode } from "react";
import { api, useResource } from "../api/client";
import type { AssistPayload } from "../api/types";
import { assistView, splitLead } from "../lib/assist";
import { copyText } from "../lib/clipboard";

/** Height of the commentary before it folds; a few lines over it are simply shown. */
const FOLD_AT = 208;
const FOLD_SLACK = 44;

/**
 * LAN-192: the model's briefing summary for the selected day, under
 * 「AI 解读 · 仅供参考」. Read-only; the cockpit never calls a model. Every string
 * is rendered as a text node (escaped by React), never as HTML or Markdown.
 * Nothing on the page (risk level, health rate, scores) depends on it.
 *
 * LAN-224: open by default. The first sentence is the conclusion, device names lead to
 * their risk row, the commands stay folded.
 */
export function AssistNote({
  date,
  hasRow,
  onLocate,
}: {
  date: string;
  /** Whether the device has a risk row on the page; without one the name opens the device. */
  hasRow: (id: string) => boolean;
  onLocate: (id: string) => void;
}) {
  const res = useResource<AssistPayload>(api.assist(date));
  const view = assistView(res.data);
  if (!view.show || !res.data) return null;
  const b = res.data.briefing;
  const { lead, rest } = splitLead(b.summary);
  return (
    <aside className="ov-ai" data-tone={view.tone} aria-label={view.head}>
      <div className="ov-ai-hd">
        <span className="label">{view.head}</span>
      </div>
      {view.note ? (
        <p className="ov-ai-note">{view.note}</p>
      ) : (
        <>
          <Fold>
            <p className="ov-ai-lead">{lead}</p>
            {rest && <p className="ov-ai-text">{rest}</p>}
            {b.focus && b.focus.length > 0 && (
              <ul className="ov-ai-pts" aria-label="值得关注的设备">
                {b.focus.map((row) => (
                  <li key={`f-${row.device_id}-${row.note}`}>
                    <button
                      type="button"
                      className="ov-ai-dev"
                      title={hasRow(row.device_id) ? "定位到风险行" : "打开设备详情"}
                      onClick={() => onLocate(row.device_id)}
                    >
                      {row.hostname}
                    </button>{" "}
                    {row.note}
                  </li>
                ))}
              </ul>
            )}
          </Fold>
          {b.commands && b.commands.length > 0 && (
            <details className="ov-ai-cmds">
              <summary>
                排查命令 <b className="num">{b.commands.length}</b>
              </summary>
              <p className="ov-ai-note">只读命令，请人工登录设备执行，平台不执行。</p>
              <ul>
                {b.commands.map((row) => (
                  <li key={`c-${row.device_id}-${row.command}`}>
                    <span>{row.hostname}</span>
                    <code>{row.command}</code>
                    <CopyButton text={row.command} />
                  </li>
                ))}
              </ul>
            </details>
          )}
        </>
      )}
    </aside>
  );
}

/** Limits the height, fades the end out and offers the rest. */
function Fold({ children }: { children: ReactNode }) {
  const inner = useRef<HTMLDivElement>(null);
  const [tall, setTall] = useState(false);
  const [open, setOpen] = useState(false);
  useEffect(() => {
    const el = inner.current;
    if (!el) return;
    const seen = new ResizeObserver(() => setTall(el.offsetHeight > FOLD_AT + FOLD_SLACK));
    seen.observe(el);
    return () => seen.disconnect();
  }, []);
  const folded = tall && !open;
  // Tabbing into the faded part opens it, so focus is never on something unseen.
  const onFocus = (e: FocusEvent<HTMLDivElement>) => {
    if (!folded) return;
    const box = e.currentTarget;
    if (box.scrollTop > 0 || e.target.getBoundingClientRect().bottom > box.getBoundingClientRect().bottom - 32) {
      box.scrollTop = 0;
      setOpen(true);
    }
  };
  return (
    <>
      <div className="ov-ai-fold" data-folded={folded || undefined} style={folded ? { maxHeight: FOLD_AT } : undefined} onFocus={onFocus}>
        <div ref={inner} className="ov-ai-in">
          {children}
        </div>
      </div>
      {tall && (
        <button type="button" className="ov-ai-more" aria-expanded={open} onClick={() => setOpen(!open)}>
          {open ? "收起" : "展开全部"}
        </button>
      )}
    </>
  );
}

function CopyButton({ text }: { text: string }) {
  const [state, setState] = useState<"idle" | "ok" | "fail">("idle");
  useEffect(() => {
    if (state === "idle") return;
    const t = window.setTimeout(() => setState("idle"), 2000);
    return () => window.clearTimeout(t);
  }, [state]);
  return (
    <button
      type="button"
      className="ov-ai-copy"
      data-state={state}
      aria-label={`复制命令 ${text}`}
      onClick={async () => setState((await copyText(text)) ? "ok" : "fail")}
    >
      <span role="status">{state === "ok" ? "已复制" : state === "fail" ? "复制失败" : "复制"}</span>
    </button>
  );
}
