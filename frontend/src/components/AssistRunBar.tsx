import { useCallback, useEffect, useRef, useState } from "react";
import { QaError, authCall, refreshAll } from "../api/client";
import {
  AFTER_CLICK_MS,
  POLL_MS,
  barShown,
  buttonText,
  canPress,
  refetchAfter,
  runView,
  shouldPoll,
  startProblem,
  startSeen,
  type AssistRun,
} from "../lib/assistRun";
import { useDeck } from "../state";

/**
 * LAN-237: when 「AI 解读」 last ran and a button that runs it now. Administrators with personal accounts
 * only: the bar is not rendered for anyone else (gate code, demo, local start), and the server answers
 * 403 to a read-only account anyway. Not part of AssistNote, which shows nothing without a briefing.
 */
export function AssistRunBar() {
  const { access } = useDeck();
  return access.admin ? <Bar /> : null;
}

function Bar() {
  const [run, setRun] = useState<AssistRun | null>(null);
  const [broken, setBroken] = useState(false);
  const [pending, setPending] = useState(false);
  const [note, setNote] = useState("");
  // Started time before the click, and until when the page keeps asking for the new run to show.
  const [waiting, setWaiting] = useState<{ before: string | null; until: number } | null>(null);
  const [visible, setVisible] = useState(() => document.visibilityState === "visible");
  const wasRunning = useRef(false);
  const alive = useRef(true);

  const load = useCallback(async () => {
    try {
      const next = await authCall<AssistRun>("assist-run");
      if (!alive.current) return;
      setRun(next);
      setBroken(false);
      setWaiting((cur) => (cur && (startSeen(cur.before, next) || Date.now() > cur.until) ? null : cur));
      if (wasRunning.current && next.state !== "running") refreshAll(); // the new commentary may be there now
      wasRunning.current = next.state === "running";
    } catch {
      if (alive.current) setBroken(true);
    }
  }, []);

  useEffect(() => {
    alive.current = true;
    void load();
    return () => {
      alive.current = false;
    };
  }, [load]);

  useEffect(() => {
    const onVisible = () => setVisible(document.visibilityState === "visible");
    document.addEventListener("visibilitychange", onVisible);
    return () => document.removeEventListener("visibilitychange", onVisible);
  }, []);

  const polling = shouldPoll(run, waiting !== null, visible);
  useEffect(() => {
    if (!polling) return;
    const timer = window.setInterval(() => void load(), POLL_MS);
    return () => window.clearInterval(timer);
  }, [polling, load]);
  // Coming back to the tab while a pass was running: look at once instead of waiting for the next tick.
  useEffect(() => {
    if (visible && polling) void load();
  }, [visible, polling, load]);

  const press = async () => {
    if (!canPress(run, pending)) return;
    setPending(true);
    setNote("");
    try {
      await authCall("assist-run-start", {});
      setWaiting({ before: run?.started_at ?? null, until: Date.now() + AFTER_CLICK_MS });
      setNote("已发出启动请求。");
    } catch (error) {
      const code = error instanceof QaError ? error.failure.code : "network";
      setNote(startProblem(code));
      if (refetchAfter(code)) void load();
    } finally {
      setPending(false);
    }
    void load();
  };

  const view = runView(run);
  const pressable = canPress(run, pending);
  if (!barShown(true, run)) return null; // AI 解读 is not switched on here: nothing to run
  return (
    <div className="ov-run" role="group" aria-label="AI 解读运行" data-tone={view.tone}>
      <span className="label">AI 解读运行</span>
      {broken && !run ? (
        <span className="ov-run-st">状态暂时读不到</span>
      ) : (
        <span className="ov-run-st">
          <i className="ov-run-dot" aria-hidden="true" />
          <b>{view.label}</b>
          {view.at && <span className="ov-run-at">{run?.state === "running" ? "开始于" : "上次"} {view.at}</span>}
        </span>
      )}
      <button type="button" className="btn ov-run-btn" disabled={!pressable} aria-busy={pending || run?.state === "running"} onClick={press}>
        {buttonText(run, pending)}
      </button>
      <span className="ov-run-note" role="status" aria-live="polite">
        {note}
      </span>
    </div>
  );
}
