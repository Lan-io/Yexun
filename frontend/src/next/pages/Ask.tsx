import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import { qaCall } from "../../api/client";
import { AI_LABEL, EXAMPLES, isModelText, loginProblem, MAX_QUESTION, pageMode, statusProblem, type QaFailure, type QaStatus, type Turn } from "../../lib/ask";
import { sourcesOf, textOf, turnState } from "../lib/ask";
import { monthDay } from "../lib/dates";
import { CopyButton } from "../parts/CopyButton";
import { Empty, Loading, Missing, Unread } from "../parts/Notes";
import { StepIcon } from "../parts/StepIcon";
import { useEdgeLight } from "../parts/useEdgeLight";
import { useNext } from "../state";
import { failureOf, forgetTurns, useTurns } from "./ask/useTurns";

const STATUS_MS = 60_000;

/** LAN-205 / LAN-209 in the new cockpit. The service is separate: without it every other page works. */
export function Ask() {
  const { demo, signIn, signInState } = useNext();
  const [status, setStatus] = useState<QaStatus | null>(null);
  const [failure, setFailure] = useState<QaFailure | null>(null);
  const refresh = useCallback(async () => {
    try {
      setStatus(await qaCall<QaStatus>("status"));
      setFailure(null);
    } catch (error) {
      setFailure(failureOf(error));
    }
  }, []);
  useEffect(() => {
    void refresh();
    const timer = window.setInterval(() => document.visibilityState === "visible" && void refresh(), STATUS_MS);
    return () => window.clearInterval(timer);
  }, [refresh]);
  // A finished answer is newer than the last status.
  const onModel = useCallback((online: boolean) => setStatus((was) => was && { ...was, model_online: online }), []);
  const leave = async () => {
    forgetTurns();
    await qaCall("logout", {}).catch(() => undefined);
    void refresh();
  };

  const page = useRef<HTMLDivElement>(null);
  useEdgeLight(page);
  const mode = pageMode(status, failure !== null);
  const unread = signIn === "failed" && (mode === "off" || mode === "not_allowed") ? signInState.error : null;
  const online = status?.model_online !== false;
  return (
    <div className="ask" ref={page}>
      <header>
        <span className="ask-chip" data-on={(mode === "ready" && online) || undefined}>
          <StepIcon step="assist" />
        </span>
        <h1>问答</h1>
        {mode === "ready" && <p role="status">{online ? "本地模型在线" : "本地模型不在线，上线后才能提问"}</p>}
        {mode === "ready" && status?.passcode_required && (
          <button type="button" className="btn small" onClick={() => void leave()}>
            退出问答
          </button>
        )}
      </header>
      {mode === "loading" && <Loading what="问答" />}
      {/* Without the sign-in service nobody knows whether this account may ask: that is said, not guessed. */}
      {unread && (
        <Missing
          what="登录身份"
          error={unread}
          onRetry={() => {
            signInState.retry();
            void refresh();
          }}
        />
      )}
      {!unread && mode === "off" &&
        (demo ? (
          <Empty>演示环境不提供问答。</Empty>
        ) : failure ? (
          <Unread what="问答" reason={statusProblem(failure)} onRetry={() => void refresh()} />
        ) : (
          <Empty>问答没有启用。</Empty>
        ))}
      {mode === "no_passcode" && <Empty>还没有设置问答口令，由负责人在采集机上设置。</Empty>}
      {!unread && mode === "not_allowed" && <Empty>您的账号没有开通问答，请联系管理员。</Empty>}
      {mode === "login" && <Passcode onDone={refresh} />}
      {mode === "ready" && <Room online={online} onRefused={refresh} onModel={onModel} />}
    </div>
  );
}

/** Only behind the gate code; with personal accounts the account decides. */
function Passcode({ onDone }: { onDone: () => Promise<void> }) {
  const [code, setCode] = useState("");
  const [problem, setProblem] = useState("");
  const [busy, setBusy] = useState(false);
  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (!code.trim() || busy) return;
    setBusy(true);
    setProblem("");
    try {
      await qaCall("login", { code });
      await onDone();
    } catch (error) {
      setProblem(loginProblem(failureOf(error)));
    } finally {
      setCode("");
      setBusy(false);
    }
  };
  return (
    <form className="pane ask-pass" onSubmit={submit}>
      <label className="field">
        <span>问答口令</span>
        <input type="password" autoComplete="off" maxLength={128} value={code} onChange={(event) => setCode(event.target.value)} />
      </label>
      <button type="submit" className="btn white" disabled={busy || !code.trim()}>
        进入
      </button>
      <p role="alert">{problem}</p>
    </form>
  );
}

function Room({ online, onRefused, onModel }: { online: boolean; onRefused: () => void; onModel: (online: boolean) => void }) {
  const { turns, ask } = useTurns(onRefused, onModel);
  const [question, setQuestion] = useState("");
  const box = useRef<HTMLTextAreaElement>(null);
  const ready = online && question.trim() !== "";
  const send = () => {
    if (!ready) return;
    void ask(question.trim());
    setQuestion("");
  };
  return (
    <>
      <form
        className="pane ask-box"
        onSubmit={(event) => {
          event.preventDefault();
          send();
        }}
      >
        <textarea
          ref={box}
          rows={2}
          aria-label="问题"
          maxLength={MAX_QUESTION}
          placeholder="一次问一件事，回车发送"
          value={question}
          onChange={(event) => setQuestion(event.target.value)}
          onKeyDown={(event) => {
            if (event.key !== "Enter" || event.shiftKey || event.nativeEvent.isComposing) return;
            event.preventDefault();
            send();
          }}
        />
        <div>
          <span className="quiet">
            {question.length} / {MAX_QUESTION}
          </span>
          <button type="submit" className="btn white" disabled={!ready}>
            发送
          </button>
        </div>
      </form>
      <div className="ask-examples" role="group" aria-label="示例问题">
        {EXAMPLES.map((text) => (
          <button
            key={text}
            type="button"
            className="btn small"
            onClick={() => {
              setQuestion(text);
              box.current?.focus();
            }}
          >
            {text}
          </button>
        ))}
      </div>
      <div className="turns" aria-live="polite">
        {turns.map((turn) => (
          <Answered key={turn.key} turn={turn} />
        ))}
      </div>
    </>
  );
}

/** Every string is a text node: what a model wrote is never HTML or Markdown. */
function Answered({ turn }: { turn: Turn }) {
  const state = turnState(turn);
  const { answer } = turn;
  const sources = answer ? sourcesOf(answer) : [];
  return (
    <article className="pane turn" aria-busy={state.busy}>
      <header>
        <h2>{turn.question}</h2>
        {/* An answer shows by itself that there is one. */}
        <span className={answer?.status === "answered" ? "sr" : "tone"} data-tone={state.tone}>
          {state.text}
        </span>
      </header>
      {state.busy && <div className="turn-wait" aria-hidden="true" />}
      {turn.problem && <p className="turn-text">{turn.problem}</p>}
      {answer && (
        <>
          {isModelText(turn) && <p className="turn-label">{AI_LABEL}</p>}
          <p className="turn-text">{textOf(answer)}</p>
          {answer.commands.length > 0 && (
            <details>
              <summary>查看命令 {answer.commands.length} 条，人工登录执行</summary>
              <ul className="commands">
                {answer.commands.map((row) => (
                  <li key={`${row.device_id} ${row.command}`}>
                    <b>{row.hostname ?? row.device_id}</b>
                    <code>{row.command}</code>
                    <CopyButton text={row.command} />
                  </li>
                ))}
              </ul>
            </details>
          )}
          {(answer.day || sources.length > 0) && (
            <footer>
              {sources.length > 0 && (
                <ul aria-label="出处">
                  {sources.map(({ title, refs }) => (
                    <li key={title} title={refs || undefined}>
                      {title}
                    </li>
                  ))}
                </ul>
              )}
              {answer.day && <span>数据日期 {monthDay(answer.day)}</span>}
            </footer>
          )}
        </>
      )}
    </article>
  );
}
