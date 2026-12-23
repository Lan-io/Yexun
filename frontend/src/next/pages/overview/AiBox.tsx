import { useEffect, useMemo, useRef, useState, type RefObject } from "react";
import { api, useResource } from "../../../api/client";
import type { AssistBriefing, AssistPayload } from "../../../api/types";
import { splitLead } from "../../../lib/assist";
import { buttonText } from "../../../lib/assistRun";
import { aiView } from "../../lib/ai";
import { batchOpen } from "../../lib/batch";
import { taipeiMinutes, taipeiToday } from "../../lib/dates";
import { CopyButton } from "../../parts/CopyButton";
import { useAssistRun } from "../../parts/useAssistRun";
import { useNext } from "../../state";

/** 「AI 解读」: open by default. Model text is plain text and changes nothing else on the page. */
export function AiBox({ hasReport, onDevice }: { hasReport: boolean; onDevice: (id: string) => void }) {
  const { access, date, lastNight, pipeline, word } = useNext();
  const assist = useResource<AssistPayload>(date ? api.assist(date) : null);
  const control = useAssistRun(access.admin && lastNight);
  const [open, setOpen] = useState(true);
  const payload = assist.data?.day === date ? assist.data : null;
  const view = aiView({
    hasReport,
    open: date !== null && batchOpen(pipeline, date),
    lastNight,
    word,
    admin: access.admin,
    assist: payload,
    run: control.run,
    today: taipeiToday(),
    minutes: taipeiMinutes(),
  });
  if (assist.error) {
    return (
      <section className="ai" aria-label="AI 解读">
        <header>
          <h2>AI 解读 · 仅供参考</h2>
          <span>未取到</span>
          <button type="button" className="btn small" onClick={assist.retry}>
            重试
          </button>
        </header>
      </section>
    );
  }
  if (!payload || !view.show) return null;
  return (
    <section className="ai" aria-label="AI 解读">
      <header>
        <h2>AI 解读 · 仅供参考</h2>
        <span>{view.answer ? view.stamp : view.note}</span>
        {view.canRun && (
          <>
            <span className="ai-said" role="status">
              {control.message}
            </span>
            <button type="button" className="btn small" disabled={!control.pressable} onClick={control.press}>
              {buttonText(control.run, control.pending)}
            </button>
          </>
        )}
        {view.answer && (
          <button type="button" className="ai-fold" aria-expanded={open} onClick={() => setOpen(!open)}>
            {open ? "收起" : "展开"}
          </button>
        )}
      </header>
      {view.answer && open && <Answer key={date} briefing={view.answer} onDevice={onDevice} />}
    </section>
  );
}

function Answer({ briefing, onDevice }: { briefing: AssistBriefing; onDevice: (id: string) => void }) {
  const { lead, rest } = useMemo(() => splitLead(briefing.summary), [briefing.summary]);
  const [all, setAll] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  const cut = useCut(box);
  const commands = briefing.commands ?? [];
  return (
    <>
      <div className="ai-text" ref={box} data-all={all || undefined}>
        <p>
          <b>{lead}</b>
          {rest}
        </p>
        {!!briefing.focus?.length && (
          <ul>
            {briefing.focus.map((row) => (
              <li key={`${row.device_id} ${row.note}`}>
                <button type="button" onClick={() => onDevice(row.device_id)}>
                  {row.hostname}
                </button>
                {row.note}
              </li>
            ))}
          </ul>
        )}
      </div>
      {(cut || all || commands.length > 0) && (
        <div className="ai-foot">
          {commands.length > 0 && (
            <details>
              <summary>排查命令 {commands.length} 条，人工登录执行</summary>
              <ul>
                {commands.map((row) => (
                  <li key={`${row.device_id} ${row.command}`}>
                    <b>{row.hostname}</b>
                    <code>{row.command}</code>
                    <CopyButton text={row.command} />
                  </li>
                ))}
              </ul>
            </details>
          )}
          {(cut || all) && (
            <button type="button" className="btn small" aria-expanded={all} onClick={() => setAll(!all)}>
              {all ? "显示部分" : "显示全部"}
            </button>
          )}
        </div>
      )}
    </>
  );
}

/** Whether the style sheet cuts any line of the text short at this width. */
function useCut(box: RefObject<HTMLElement | null>): boolean {
  const [cut, setCut] = useState(false);
  useEffect(() => {
    const el = box.current;
    if (!el) return;
    const look = () => {
      if (el.dataset.all !== undefined) return;
      const hidden = [...el.querySelectorAll("li")].some((li) => li.offsetHeight === 0);
      setCut(hidden || [...el.querySelectorAll("p, li")].some((line) => line.scrollHeight > line.clientHeight + 1));
    };
    const seen = new ResizeObserver(look);
    seen.observe(el);
    look();
    return () => seen.disconnect();
  }, [box]);
  return cut;
}
