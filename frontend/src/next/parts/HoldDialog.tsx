import { useEffect, useId, useRef, useState } from "react";
import { authCall, QaError, refreshAll } from "../../api/client";
import type { RiskHold } from "../../api/types";
import { editProblem, explained, HOLD_REASONS, reviewBounds, suspendProblem } from "../../lib/holds";
import { taipeiToday } from "../lib/dates";
import { rank, type RiskLine } from "../lib/overview";
import { Severity } from "./Severity";

/** One risk of one device: a hold is always for both together. */
export interface HoldAsk {
  device_id: string;
  code: string;
  level: string;
  /** 「设备名（管理地址）部位 + 故障」. */
  title: string;
  /** The hold to change; null to put the risk on hold, also again after its review day. */
  hold: RiskHold | null;
}

/** The hold button of one risk. P0–P2 only; ``place`` is 「设备名（管理地址）」. */
export function HoldButton({ line, place, small, onAsk }: { line: RiskLine; place: string; small?: boolean; onAsk: (ask: HoldAsk) => void }) {
  const { hold, row } = line;
  if (!row.code || rank(line.level) >= 3) return null;
  const active = hold?.state === "active";
  const ask = { device_id: row.device_id, code: row.code, level: line.level, title: `${place}${line.text}`, hold: active ? hold : null };
  return (
    <button type="button" className={small ? "btn small" : "btn"} onClick={() => onAsk(ask)}>
      {active ? "修改挂起" : line.due ? "再次挂起" : "挂起"}
    </button>
  );
}

/** Put a risk on hold, or change the review day and note (LAN-230). Administrators only; the server checks again. */
export function HoldDialog({ ask, onClose, onSaved }: { ask: HoldAsk; onClose: () => void; onSaved?: () => void }) {
  const { hold } = ask;
  const today = taipeiToday();
  const [reason, setReason] = useState("");
  const [until, setUntil] = useState(hold?.until ?? "");
  const [note, setNote] = useState(hold?.note ?? "");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const box = useRef<HTMLDialogElement>(null);
  const id = useId();
  useEffect(() => {
    const dialog = box.current;
    if (dialog && !dialog.open) dialog.showModal();
  }, []);

  const bounds = reviewBounds(today, hold?.since);
  const problem = hold ? editProblem(hold.since, until, note, today) : suspendProblem({ reason, until, note }, today);
  const same = hold !== null && until === hold.until && note === hold.note;
  const save = async () => {
    if (problem || same || busy) return;
    setBusy(true);
    setError("");
    const target = { device_id: ask.device_id, code: ask.code, note, until };
    try {
      await authCall(hold ? "hold-update" : "hold-suspend", hold ? target : { ...target, reason, since: today });
      refreshAll();
      onSaved?.();
      onClose();
    } catch (caught) {
      const failure = caught instanceof QaError ? caught.failure : null;
      setError(failure ? explained(failure.code, failure.message, failure.errors) : explained("network"));
      setBusy(false);
    }
  };
  const name = hold ? "修改挂起" : "挂起这条风险";
  return (
    <dialog
      ref={box}
      className="dialog"
      aria-labelledby={`${id}t`}
      onClose={onClose}
      onClick={(event) => {
        if (event.target === box.current) box.current?.close();
      }}
    >
      <form
        onSubmit={(event) => {
          event.preventDefault();
          void save();
        }}
      >
        <h2 id={`${id}t`}>{name}</h2>
        <p className="dialog-what">
          {ask.level && <Severity level={ask.level} />}
          <span>{ask.title}</span>
        </p>
        {hold ? (
          <div className="field">
            <span>原因</span>
            <b>{hold.reason}</b>
          </div>
        ) : (
          <fieldset className="field">
            <legend>原因</legend>
            <div className="choices">
              {HOLD_REASONS.map((text) => (
                <label key={text}>
                  <input type="radio" name={`${id}r`} value={text} checked={reason === text} onChange={() => setReason(text)} />
                  {text}
                </label>
              ))}
            </div>
          </fieldset>
        )}
        <label className="field">
          <span>复核日期</span>
          <input type="date" required value={until} min={bounds.min} max={bounds.max} onChange={(event) => setUntil(event.target.value)} />
        </label>
        <label className="field">
          <span>备注</span>
          <textarea rows={3} maxLength={200} placeholder="选填，最多 200 字" value={note} onChange={(event) => setNote(event.target.value)} />
        </label>
        <p className="dialog-hint">挂起后不再计入「待处理」；风险等级和健康设备率不变。到复核日仍未恢复的，会重新列出。</p>
        {error && (
          <p className="dialog-error" role="alert">
            {error}
          </p>
        )}
        <div className="dialog-foot">
          <button type="submit" className="btn main" disabled={Boolean(problem) || same || busy} title={problem || undefined}>
            {busy ? "保存中" : hold ? "保存" : "挂起"}
          </button>
          <button type="button" className="btn" onClick={() => box.current?.close()}>
            取消
          </button>
        </div>
      </form>
    </dialog>
  );
}
