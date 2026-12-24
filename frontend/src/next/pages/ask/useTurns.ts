import { useCallback, useEffect, useState } from "react";
import { QaError, qaCall } from "../../../api/client";
import { askProblem, type QaFailure, type QaJob, type Turn } from "../../../lib/ask";

const POLL_MS = 1500;

/** Questions of this browser tab, newest first: kept while moving between pages, gone on reload. */
let kept: Turn[] = [];
let nextKey = 1;

export function forgetTurns(): void {
  kept = [];
}

export function failureOf(error: unknown): QaFailure {
  return error instanceof QaError ? error.failure : { status: 0, code: "network" };
}

/** Asks and then looks for the answers. ``onRefused``: the service no longer takes this person. */
export function useTurns(onRefused: () => void, onModel: (online: boolean) => void) {
  const [turns, setTurns] = useState<Turn[]>(kept);
  const patch = useCallback((key: number, change: Partial<Turn>) => {
    kept = kept.map((turn) => (turn.key === key ? { ...turn, ...change } : turn));
    setTurns(kept);
  }, []);

  const ask = useCallback(
    async (question: string) => {
      const key = nextKey++;
      kept = [{ key, question, state: "sending" }, ...kept];
      setTurns(kept);
      try {
        const { id } = await qaCall<{ id: string }>("ask", { question });
        patch(key, { id, state: "queued" });
      } catch (error) {
        const failure = failureOf(error);
        patch(key, { state: "lost", problem: askProblem(failure) });
        if (failure.status === 403) onRefused();
      }
    },
    [patch, onRefused],
  );

  const open = turns
    .filter((turn) => turn.id && (turn.state === "queued" || turn.state === "thinking"))
    .map((turn) => `${turn.key}:${turn.id}`)
    .join(",");
  useEffect(() => {
    if (!open) return;
    let alive = true;
    let timer = 0;
    const look = async () => {
      for (const item of open.split(",")) {
        const [key, id] = item.split(":");
        try {
          const job = await qaCall<QaJob>(`answer?id=${encodeURIComponent(id)}`);
          if (!alive) return;
          patch(Number(key), { state: job.state, answer: job.answer });
          if (job.answer?.status === "answered") onModel(true);
          if (job.answer?.status === "offline") onModel(false);
        } catch (error) {
          if (!alive) return;
          const failure = failureOf(error);
          // A short network gap is not the end of the question; a clear refusal is.
          if (failure.status === 403 || failure.status === 404) patch(Number(key), { state: "lost", problem: askProblem(failure) });
          if (failure.status === 403) onRefused();
        }
      }
      if (alive) timer = window.setTimeout(look, POLL_MS);
    };
    timer = window.setTimeout(look, 400);
    return () => {
      alive = false;
      window.clearTimeout(timer);
    };
  }, [open, patch, onRefused, onModel]);

  return { turns, ask };
}
