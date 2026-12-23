import { useCallback, useEffect, useRef, useState } from "react";
import { authCall, QaError, refreshAll } from "../../api/client";
import {
  AFTER_CLICK_MS,
  canPress,
  POLL_MS,
  refetchAfter,
  shouldPoll,
  startProblem,
  startSeen,
  type AssistRun,
} from "../../lib/assistRun";

export interface AssistRunControl {
  run: AssistRun | null;
  /** A click is being answered. */
  pending: boolean;
  pressable: boolean;
  /** What came of the last click. */
  message: string;
  press: () => void;
}

/** LAN-237: the state of the daily model pass and its start button. ``on`` is false for everyone but administrators. */
export function useAssistRun(on: boolean): AssistRunControl {
  const [run, setRun] = useState<AssistRun | null>(null);
  const [pending, setPending] = useState(false);
  const [message, setMessage] = useState("");
  const [waiting, setWaiting] = useState<{ before: string | null; until: number } | null>(null);
  const [visible, setVisible] = useState(() => document.visibilityState === "visible");
  const wasRunning = useRef(false);
  const alive = useRef(true);

  const load = useCallback(async () => {
    try {
      const next = await authCall<AssistRun>("assist-run");
      if (!alive.current) return;
      setRun(next);
      setWaiting((cur) => (cur && (startSeen(cur.before, next) || Date.now() > cur.until) ? null : cur));
      if (wasRunning.current && next.state !== "running") refreshAll(); // the new answer may be there now
      wasRunning.current = next.state === "running";
    } catch {
      // The box then says what the answer file says; nothing is made up about the pass.
    }
  }, []);

  useEffect(() => {
    alive.current = true;
    if (on) void load();
    else setRun(null);
    return () => {
      alive.current = false;
    };
  }, [on, load]);
  useEffect(() => {
    const onVisible = () => setVisible(document.visibilityState === "visible");
    document.addEventListener("visibilitychange", onVisible);
    return () => document.removeEventListener("visibilitychange", onVisible);
  }, []);

  const polling = on && shouldPoll(run, waiting !== null, visible);
  useEffect(() => {
    if (!polling) return;
    void load();
    const timer = window.setInterval(() => void load(), POLL_MS);
    return () => window.clearInterval(timer);
  }, [polling, load]);

  const press = async () => {
    if (!canPress(run, pending)) return;
    setPending(true);
    setMessage("");
    try {
      await authCall("assist-run-start", {});
      setWaiting({ before: run?.started_at ?? null, until: Date.now() + AFTER_CLICK_MS });
      setMessage("已发出启动请求。");
    } catch (error) {
      const code = error instanceof QaError ? error.failure.code : "network";
      setMessage(startProblem(code));
      if (refetchAfter(code)) void load();
    } finally {
      setPending(false);
    }
  };
  return { run, pending, pressable: canPress(run, pending), message, press: () => void press() };
}
