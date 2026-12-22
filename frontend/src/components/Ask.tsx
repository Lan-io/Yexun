import { useCallback, useEffect, useRef, useState } from "react";
import type { FormEvent } from "react";
import { QaError, qaCall } from "../api/client";
import {
  AI_LABEL,
  EXAMPLES,
  MAX_QUESTION,
  askProblem,
  isModelText,
  loginProblem,
  pageMode,
  turnBadge,
  type QaFailure,
  type QaJob,
  type QaStatus,
  type Turn,
} from "../lib/ask";
import { useDeck } from "../state";
import { Sheet, useNarrow } from "./Sheet";

const POLL_MS = 1500;
const STATUS_MS = 60_000;

// Questions of this browser tab: kept while the drawer is closed or the page changes, gone on reload.
let kept: Turn[] = [];
let nextKey = 1;

function failure(error: unknown): QaFailure {
  return error instanceof QaError ? error.failure : { status: 0, code: "network" };
}

/** 问答 beside whatever page is open: a drawer on a desk, a full page on a phone. */
export default function Ask({ onClose }: { onClose: () => void }) {
  const narrow = useNarrow();
  const from = useRef(document.activeElement);
  useEffect(() => {
    const back = from.current;
    return () => {
      if (back instanceof HTMLElement && back.isConnected) back.focus();
    };
  }, []);
  if (narrow) {
    return (
      <Sheet label="问答" onClose={onClose}>
        <Drawer onClose={onClose} />
      </Sheet>
    );
  }
  return (
    <aside
      className="yx-ask-side"
      role="dialog"
      aria-label="问答"
      onKeyDown={(e) => {
        if (e.key !== "Escape" || e.nativeEvent.isComposing) return;
        e.stopPropagation();
        onClose();
      }}
    >
      <Drawer onClose={onClose} />
    </aside>
  );
}

function Drawer({ onClose }: { onClose: () => void }) {
  const { dataset } = useDeck();
  const [status, setStatus] = useState<QaStatus | null>(null);
  const [failed, setFailed] = useState(false);
  const close = useRef<HTMLButtonElement>(null);

  const refresh = useCallback(async () => {
    try {
      setStatus(await qaCall<QaStatus>("status"));
      setFailed(false);
    } catch {
      setFailed(true);
    }
  }, []);
  useEffect(() => {
    close.current?.focus();
    void refresh();
    const t = window.setInterval(() => {
      if (document.visibilityState === "visible") void refresh();
    }, STATUS_MS);
    return () => window.clearInterval(t);
  }, [refresh]);

  // A finished answer is newer than the last status poll.
  const onModel = useCallback((online: boolean) => setStatus((s) => s && { ...s, model_online: online }), []);
  const logout = async () => {
    kept = [];
    await qaCall("logout", {}).catch(() => undefined);
    void refresh();
  };

  const mode = pageMode(status, failed);
  const say = {
    loading: "正在连接问答服务",
    off: dataset.mode === "demo" ? "演示环境不提供问答。" : "问答服务没有开启或没有响应，其它页面不受影响。",
    no_passcode: "还没有设置问答口令。由负责人在采集机上设置，设好后刷新本页。",
    not_allowed: "您的账号没有开通问答，请找管理员开通。",
  } as Partial<Record<typeof mode, string>>;
  return (
    <div className="yx-ask">
      <header>
        <h2>问答</h2>
        {mode === "ready" && status && <span>{status.model_online ? "本地模型在线" : "本地模型不在线"}</span>}
        {mode === "ready" && status?.passcode_required && (
          <button type="button" className="yx-copy" onClick={logout}>
            退出问答
          </button>
        )}
        <button ref={close} type="button" className="yx-x" aria-label="关闭问答" onClick={onClose}>
          <svg viewBox="0 0 12 12" width="12" height="12" aria-hidden="true">
            <path d="M1 1l10 10M11 1L1 11" stroke="currentColor" strokeWidth="1.6" />
          </svg>
        </button>
      </header>
      {say[mode] && (
        <p className={mode === "loading" ? "yx-quiet yx-wait" : "yx-ask-off"} role="status">
          {say[mode]}
        </p>
      )}
      {mode === "login" && <Login onDone={refresh} />}
      {mode === "ready" && <Room online={status?.model_online !== false} onSignedOut={refresh} onModel={onModel} />}
    </div>
  );
}

function Login({ onDone }: { onDone: () => void }) {
  const [code, setCode] = useState("");
  const [problem, setProblem] = useState("");
  const [busy, setBusy] = useState(false);
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    if (!code.trim() || busy) return;
    setBusy(true);
    try {
      await qaCall("login", { code });
      onDone();
    } catch (error) {
      setProblem(loginProblem(failure(error)));
    } finally {
      setCode("");
      setBusy(false);
    }
  };
  return (
    <form className="yx-form" onSubmit={submit}>
      <label className="yx-field">
        <span>问答口令</span>
        <input type="password" autoComplete="off" maxLength={128} value={code} onChange={(e) => setCode(e.target.value)} />
        <small>问答目前只对负责人开放，口令和门禁码是分开的。</small>
      </label>
      <button type="submit" className="yx-btn" data-main disabled={busy || !code.trim()}>
        进入
      </button>
      <p className="yx-problem" role="alert">
        {problem}
      </p>
    </form>
  );
}

function Room({ online, onSignedOut, onModel }: { online: boolean; onSignedOut: () => void; onModel: (online: boolean) => void }) {
  const [turns, setTurns] = useState<Turn[]>(kept);
  const [question, setQuestion] = useState("");
  const box = useRef<HTMLTextAreaElement>(null);
  const end = useRef<HTMLDivElement>(null);

  const patch = useCallback((key: number, change: Partial<Turn>) => {
    kept = kept.map((t) => (t.key === key ? { ...t, ...change } : t));
    setTurns(kept);
  }, []);
  const ask = useCallback(
    async (text: string) => {
      const q = text.trim();
      if (!q) return;
      const key = nextKey++;
      kept = [...kept, { key, question: q, state: "sending" }];
      setTurns(kept);
      setQuestion("");
      try {
        const { id } = await qaCall<{ id: string }>("ask", { question: q });
        patch(key, { id, state: "queued" });
      } catch (error) {
        const f = failure(error);
        patch(key, { state: "lost", problem: askProblem(f) });
        if (f.status === 403) onSignedOut();
      }
    },
    [patch, onSignedOut],
  );

  const open = turns
    .filter((t) => t.id && (t.state === "queued" || t.state === "thinking"))
    .map((t) => `${t.key}:${t.id}`)
    .join(",");
  useEffect(() => {
    if (!open) return;
    let alive = true;
    let timer = 0;
    const tick = async () => {
      for (const item of open.split(",")) {
        const [key, id] = item.split(":");
        try {
          const job = await qaCall<QaJob>(`answer?id=${encodeURIComponent(id)}`);
          if (!alive) return;
          patch(Number(key), { state: job.state, answer: job.answer });
          if (job.answer?.status === "answered") onModel(true);
          if (job.answer?.status === "offline") onModel(false);
        } catch (error) {
          const f = failure(error);
          if (!alive) return;
          // A short network gap is not the end of the question; a clear refusal is.
          if (f.status === 403 || f.status === 404) patch(Number(key), { state: "lost", problem: askProblem(f) });
          if (f.status === 403) onSignedOut();
        }
      }
      if (alive) timer = window.setTimeout(tick, POLL_MS);
    };
    timer = window.setTimeout(tick, 400);
    return () => {
      alive = false;
      window.clearTimeout(timer);
    };
  }, [open, patch, onSignedOut, onModel]);

  useEffect(() => box.current?.focus(), []);
  const last = turns[turns.length - 1];
  useEffect(() => end.current?.scrollIntoView({ block: "end" }), [turns.length, last?.state]);

  return (
    <>
      <div className="yx-turns" aria-live="polite" aria-busy={turns.some((t) => turnBadge(t).busy)}>
        {turns.length === 0 && (
          <div className="yx-ask-start">
            <p className="yx-quiet">能问平台怎么用、系统怎么设计和设备巡检结果。问题和回答都不出内网。</p>
            <ul>
              {EXAMPLES.map((text) => (
                <li key={text}>
                  <button
                    type="button"
                    onClick={() => {
                      setQuestion(text);
                      box.current?.focus();
                    }}
                  >
                    {text}
                  </button>
                </li>
              ))}
            </ul>
          </div>
        )}
        {turns.map((t) => (
          <Answer key={t.key} turn={t} />
        ))}
        <div ref={end} />
      </div>
      <form
        className="yx-ask-box"
        onSubmit={(e) => {
          e.preventDefault();
          void ask(question);
        }}
      >
        {!online && <p className="yx-problem">模型机不在线，现在写不出回答。等它上线后再问。</p>}
        <textarea
          ref={box}
          aria-label="问题"
          rows={2}
          maxLength={MAX_QUESTION}
          placeholder="一次问一件事"
          value={question}
          onChange={(e) => setQuestion(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
              e.preventDefault();
              void ask(question);
            }
          }}
        />
        <div>
          <small>{question.length > MAX_QUESTION - 60 ? `还能写 ${MAX_QUESTION - question.length} 字` : "回车发送，Shift + 回车换行"}</small>
          <button type="submit" className="yx-btn" data-main disabled={!question.trim()}>
            发送
          </button>
        </div>
      </form>
    </>
  );
}

/** Every string is a React text node: model text is never HTML or Markdown. */
function Answer({ turn }: { turn: Turn }) {
  const badge = turnBadge(turn);
  const a = turn.answer;
  const model = isModelText(turn);
  return (
    <article className="yx-turn">
      <h3>{turn.question}</h3>
      {badge.busy && (
        <p className="yx-round" role="status">
          <i aria-hidden="true" />
          {badge.text}
        </p>
      )}
      {turn.problem && <p className="yx-problem">{turn.problem}</p>}
      {a && (
        <div className={model ? "yx-ai" : undefined}>
          <p className="yx-ai-k">{model ? AI_LABEL : badge.text}</p>
          <p className="yx-turn-text">{a.text}</p>
          {a.commands.length > 0 && (
            <ul className="yx-cmds" aria-label="只读查看命令，由人登录设备执行">
              {a.commands.map((c) => (
                <li key={`${c.device_id}-${c.command}`}>
                  <code>{c.command}</code>
                  <span>{c.hostname ?? c.device_id}</span>
                </li>
              ))}
            </ul>
          )}
          {(a.sources.length > 0 || a.day) && (
            <footer>
              {a.day && <span>用的是 {a.day} 的数据</span>}
              {a.sources.map((s) => (
                <span key={`${s.ref}-${s.title}`} title={s.ref}>
                  出处：{s.title}
                </span>
              ))}
            </footer>
          )}
        </div>
      )}
    </article>
  );
}
