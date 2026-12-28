import { useEffect, useMemo, useRef, useState, type RefObject } from "react";
import { api, useResource } from "../../../api/client";
import type { AssistBriefing, AssistPayload } from "../../../api/types";
import { splitLead } from "../../../lib/assist";
import { buttonText, type ProgressView } from "../../../lib/assistRun";
import { aiView } from "../../lib/ai";
import { batchOpen } from "../../lib/batch";
import { taipeiMinutes, taipeiToday } from "../../lib/dates";
import { CopyButton } from "../../parts/CopyButton";
import { useAssistRun } from "../../parts/useAssistRun";
import { useNext } from "../../state";

/** 「AI 解读」: always open. Model text is plain text and changes nothing else on the page. */
export function AiBox({ hasReport, onDevice }: { hasReport: boolean; onDevice: (id: string) => void }) {
  const { access, date, lastNight, pipeline, word } = useNext();
  const assist = useResource<AssistPayload>(date ? api.assist(date) : null);
  const control = useAssistRun(access.admin && lastNight);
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
      <section className="pane ai" aria-label="AI 解读">
        <h2>AI 解读 · 仅供参考</h2>
        <footer>
          <span>未取到</span>
          <button type="button" className="btn small" onClick={assist.retry}>
            重试
          </button>
        </footer>
      </section>
    );
  }
  if (!payload || !view.show) return null;
  return (
    <section className="pane ai" aria-label="AI 解读">
      <h2>AI 解读 · 仅供参考</h2>
      {view.answer ? <Answer key={date} briefing={view.answer} onDevice={onDevice} /> : <p className="ai-none">{view.note}</p>}
      {view.progress && <RunProgressBar progress={view.progress} />}
      <footer>
        <span>{view.stamp && `${view.stamp}，本地模型`}</span>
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
      </footer>
    </section>
  );
}

function RunProgressBar({ progress }: { progress: ProgressView }) {
  return (
    <div className="ai-progress">
      <div
        className="ai-track"
        role="progressbar"
        aria-label="AI 解读队列进度"
        aria-valuenow={progress.processed}
        aria-valuemin={0}
        aria-valuemax={progress.total}
        aria-valuetext={`${progress.ratio}，${progress.detail}`}
      >
        <span style={{ width: `${progress.percent}%` }} />
      </div>
      <div className="ai-progress-meta">
        <span>{progress.detail}</span>
        <span>{progress.ratio}</span>
      </div>
    </div>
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
        <p className="ai-lead">{lead}</p>
        {rest && <p>{rest}</p>}
        {!!briefing.focus?.length && (
          <ol>
            {briefing.focus.map((row, i) => (
              <li key={`${row.device_id} ${row.note}`}>
                <span className="num" aria-hidden="true">
                  {i + 1}
                </span>
                <div>
                  <button type="button" onClick={() => onDevice(row.device_id)}>
                    {row.hostname}
                  </button>
                  <p>{row.note}</p>
                </div>
              </li>
            ))}
          </ol>
        )}
      </div>
      {(cut || all) && (
        <button type="button" className="ai-more" aria-expanded={all} onClick={() => setAll(!all)}>
          {all ? "显示部分" : "显示全部"}
        </button>
      )}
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
