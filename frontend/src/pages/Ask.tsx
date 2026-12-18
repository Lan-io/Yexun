import { FormEvent, useCallback, useEffect, useRef, useState } from "react";
import { QaError, qaCall } from "../api/client";
import { Shell } from "../components/Shell";
import { Loader, PageHead, Panel } from "../components/ui";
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

const POLL_MS = 1500;
const STATUS_MS = 60_000;

// Questions of this browser tab: kept while moving between pages, gone on reload.
let kept: Turn[] = [];
let nextKey = 1;

function failure(error: unknown): QaFailure {
  return error instanceof QaError ? error.failure : { status: 0, code: "network" };
}

export default function Ask() {
  const { dataset } = useDeck();
  const [status, setStatus] = useState<QaStatus | null>(null);
  const [failed, setFailed] = useState(false);

  const refresh = useCallback(async () => {
    try {
      setStatus(await qaCall<QaStatus>("status"));
      setFailed(false);
    } catch {
      setFailed(true);
    }
  }, []);

  useEffect(() => {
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
  return (
    <Shell crumbs={[{ label: "问答" }]}>
      <div className="page ask-page">
        <PageHead code="07 / ASK" title="问答" sub="只回答平台怎么用、系统怎么设计和设备巡检结果；问题和回答都不出内网。">
          {mode === "ready" && status && (
            <>
              <span className="pill" data-s={status.model_online ? "healthy" : "warning"}>
                {status.model_online ? "本地模型在线" : "本地模型不在线"}
              </span>
              {status.passcode_required && (
                <button type="button" className="btn" onClick={logout}>
                  退出问答
                </button>
              )}
            </>
          )}
        </PageHead>
        {mode === "loading" && <Loader text="连接问答服务" />}
        {mode === "off" && (
          <div className="note ask-note">
            <b>问答不可用</b>
            <span>{dataset.mode === "demo" ? "演示环境不提供问答。" : "问答服务没有开启或没有响应，其它页面不受影响。"}</span>
          </div>
        )}
        {mode === "no_passcode" && (
          <div className="note ask-note">
            <b>还没有设置问答口令</b>
            <span>由负责人在采集机上设置，设好后刷新本页即可使用。</span>
          </div>
        )}
        {mode === "not_allowed" && (
          <div className="note ask-note">
            <b>您的账号没有开通问答</b>
            <span>请找管理员开通，开通后刷新本页即可使用。</span>
          </div>
        )}
        {mode === "login" && <Login onDone={refresh} />}
        {mode === "ready" && <Room online={status?.model_online !== false} onSignedOut={refresh} onModel={onModel} />}
      </div>
    </Shell>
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
    <Panel title="输入问答口令" className="ask-login">
      <form onSubmit={submit}>
        <label htmlFor="ask-code">问答目前只对负责人开放，口令和门禁码是分开的。</label>
        <div className="ask-row">
          <input
            id="ask-code"
            className="ask-input"
            type="password"
            autoComplete="off"
            maxLength={128}
            value={code}
            onChange={(e) => setCode(e.target.value)}
          />
          <button type="submit" className="btn ink" disabled={busy || !code.trim()}>
            进入
          </button>
        </div>
        <p className="ask-problem" role="alert">
          {problem}
        </p>
      </form>
    </Panel>
  );
}

function Room({
  online,
  onSignedOut,
  onModel,
}: {
  online: boolean;
  onSignedOut: () => void;
  onModel: (online: boolean) => void;
}) {
  const [turns, setTurns] = useState<Turn[]>(kept);
  const [question, setQuestion] = useState("");
  const box = useRef<HTMLTextAreaElement>(null);

  const patch = useCallback((key: number, change: Partial<Turn>) => {
    kept = kept.map((t) => (t.key === key ? { ...t, ...change } : t));
    setTurns(kept);
  }, []);

  const ask = useCallback(
    async (text: string) => {
      const q = text.trim();
      if (!q) return;
      const key = nextKey++;
      kept = [{ key, question: q, state: "sending" }, ...kept];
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

  const busy = turns.some((t) => turnBadge(t).busy);
  return (
    <div className="ask-room">
      <Panel title="提问" meta={<span className="num">{question.length} / {MAX_QUESTION}</span>}>
        <form
          onSubmit={(e) => {
            e.preventDefault();
            void ask(question);
          }}
        >
          <textarea
            ref={box}
            className="ask-input"
            aria-label="问题"
            rows={3}
            maxLength={MAX_QUESTION}
            placeholder="一次问一件事，回车发送，Shift + 回车换行"
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
                e.preventDefault();
                void ask(question);
              }
            }}
          />
          <div className="ask-row">
            <div className="ask-examples" aria-label="示例问题">
              {EXAMPLES.map((text) => (
                <button
                  key={text}
                  type="button"
                  className="btn"
                  onClick={() => {
                    setQuestion(text);
                    box.current?.focus();
                  }}
                >
                  {text}
                </button>
              ))}
            </div>
            <button type="submit" className="btn ink" disabled={!question.trim()}>
              发送
            </button>
          </div>
          {!online && <p className="ask-problem">模型机不在线：现在能判断范围和查数据，但写不出回答。模型机上线后再问。</p>}
        </form>
      </Panel>
      <div className="ask-turns" aria-live="polite" aria-busy={busy}>
        {turns.map((t) => (
          <TurnCard key={t.key} turn={t} />
        ))}
      </div>
    </div>
  );
}

/** Every string is a React text node: model text is never HTML or Markdown. */
function TurnCard({ turn }: { turn: Turn }) {
  const badge = turnBadge(turn);
  const a = turn.answer;
  return (
    <article className="panel ask-turn">
      <header>
        <h3>{turn.question}</h3>
        <span className="pill" data-s={badge.tone}>
          {badge.text}
        </span>
      </header>
      {badge.busy && <div className="ask-wait" aria-hidden />}
      {turn.problem && <p className="ask-text">{turn.problem}</p>}
      {a && (
        <>
          {isModelText(turn) && <p className="label ask-ai">{AI_LABEL}</p>}
          <p className="ask-text">{a.text}</p>
          {a.commands.length > 0 && (
            <ul className="ask-list" aria-label="只读查看命令，由人登录设备执行">
              {a.commands.map((c) => (
                <li key={`${c.device_id}-${c.command}`}>
                  {c.hostname ?? c.device_id} <code>{c.command}</code>
                </li>
              ))}
            </ul>
          )}
          {(a.sources.length > 0 || a.day) && (
            <footer>
              {a.day && <span>数据日期 {a.day}</span>}
              {a.sources.map((s) => (
                <span key={`${s.ref}-${s.title}`} title={s.ref}>
                  出处：{s.title}
                </span>
              ))}
            </footer>
          )}
        </>
      )}
    </article>
  );
}
