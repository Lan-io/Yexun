/** LAN-230: suspend a risk (dialog on 今日), or change its review date and note (panel on 挂起清单). */
import { useEffect, useId, useRef, useState } from "react";
import { QaError, authCall } from "../api/client";
import {
  HOLD_REASONS,
  editProblem,
  explained,
  localToday,
  reviewBounds,
  suspendProblem,
  type HoldReason,
  type HoldRow,
  type HoldTarget,
} from "../lib/holds";
import { Field } from "./Form";
import { Seg } from "./Seg";

const REASONS = HOLD_REASONS.map((key) => ({ key, label: key }));

export function holdProblem(error: unknown): string {
  if (!(error instanceof QaError)) return explained("network");
  return explained(error.failure.code, error.failure.message, error.failure.errors);
}

function When({
  until,
  note,
  since,
  disabled,
  onUntil,
  onNote,
}: {
  until: string;
  note: string;
  since?: string;
  disabled?: boolean;
  onUntil: (v: string) => void;
  onNote: (v: string) => void;
}) {
  const bounds = reviewBounds(localToday(), since);
  return (
    <>
      <Field label="复核日期" hint="晚于今天，最长一年">
        <input type="date" value={until} min={bounds.min} max={bounds.max} disabled={disabled} onChange={(e) => onUntil(e.target.value)} />
      </Field>
      <Field label="备注">
        <textarea value={note} maxLength={200} rows={3} disabled={disabled} onChange={(e) => onNote(e.target.value)} />
      </Field>
    </>
  );
}

export function SuspendDialog({ target, onClose, onSaved }: { target: HoldTarget | null; onClose: () => void; onSaved: () => void }) {
  const ref = useRef<HTMLDialogElement>(null);
  const titleId = useId();
  const [reason, setReason] = useState<HoldReason | "">("");
  const [until, setUntil] = useState("");
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const key = target ? `${target.device_id} ${target.code}` : "";
  useEffect(() => {
    setReason("");
    setUntil("");
    setNote("");
    setBusy(false);
    setError("");
    if (key && !ref.current?.open) ref.current?.showModal();
    else if (!key && ref.current?.open) ref.current.close();
  }, [key]);

  const today = localToday();
  const ready = target !== null && !suspendProblem({ reason, until, note }, today) && !busy;
  const save = async () => {
    if (!target || !ready) return;
    setBusy(true);
    setError("");
    try {
      await authCall("hold-suspend", { device_id: target.device_id, code: target.code, reason, note, since: today, until });
      onSaved();
    } catch (caught) {
      setError(holdProblem(caught));
      setBusy(false);
    }
  };
  return (
    <dialog
      ref={ref}
      className="yx-dialog"
      aria-labelledby={titleId}
      onClose={onClose}
      onCancel={(e) => {
        e.preventDefault();
        onClose();
      }}
      onClick={(e) => {
        if (e.target === ref.current) onClose();
      }}
    >
      <form
        className="yx-form"
        onSubmit={(e) => {
          e.preventDefault();
          void save();
        }}
      >
        <header>
          <h2 id={titleId}>挂起“{target?.label}”</h2>
          <p>{target?.hostname}</p>
        </header>
        <Field label="原因" group>
          <Seg<HoldReason | ""> label="原因" options={REASONS} value={reason} onChange={setReason} />
        </Field>
        <When until={until} note={note} onUntil={setUntil} onNote={setNote} />
        <p className="yx-quiet">挂起只改变“今日”怎么显示。到复核日仍未恢复，会重新变得醒目。</p>
        {error && (
          <p className="yx-problem" role="alert">
            {error}
          </p>
        )}
        <footer>
          <button type="button" className="yx-btn" onClick={onClose}>
            取消
          </button>
          <button type="submit" className="yx-btn" data-main disabled={!ready}>
            {busy ? "正在保存" : "挂起"}
          </button>
        </footer>
      </form>
    </dialog>
  );
}

/** Reason and registration day stay as they are; only the review date and the note change. Remount per row. */
export function EditHold({ row, locked, onSaved }: { row: HoldRow; locked: boolean; onSaved: () => void }) {
  const [until, setUntil] = useState(row.until);
  const [note, setNote] = useState(row.note);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const dirty = until !== row.until || note !== row.note;
  const problem = dirty ? editProblem(row.since, until, note, localToday()) : "";
  const save = async () => {
    if (!dirty || problem || busy) return;
    setBusy(true);
    setError("");
    try {
      await authCall("hold-update", { device_id: row.device_id, code: row.code, note, until });
      onSaved();
    } catch (caught) {
      setError(holdProblem(caught));
    } finally {
      setBusy(false);
    }
  };
  return (
    <form
      className="yx-form"
      onSubmit={(e) => {
        e.preventDefault();
        void save();
      }}
    >
      <When until={until} note={note} since={row.since} disabled={locked} onUntil={setUntil} onNote={setNote} />
      {(error || problem) && (
        <p className="yx-problem" role="alert">
          {error || problem}
        </p>
      )}
      <button type="submit" className="yx-btn" data-main disabled={locked || busy || !dirty || Boolean(problem)}>
        {busy ? "正在保存" : "保存"}
      </button>
    </form>
  );
}
