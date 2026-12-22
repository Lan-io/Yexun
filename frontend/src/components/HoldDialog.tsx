/** LAN-230: solid dialog for suspending a risk, or changing its review date and note. */
import { useEffect, useId, useRef, useState } from "react";
import type { ReactNode } from "react";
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
import { Seg } from "./ui";

const REASONS = HOLD_REASONS.map((key) => ({ key, label: key }));

function problemOf(error: unknown): string {
  if (!(error instanceof QaError)) return explained("network");
  return explained(error.failure.code, error.failure.message, error.failure.errors);
}

function Dialog({
  open,
  title,
  subtitle,
  canSave,
  busy,
  error,
  saveLabel,
  onClose,
  onSave,
  children,
}: {
  open: boolean;
  title: string;
  subtitle: string;
  canSave: boolean;
  busy: boolean;
  error: string;
  saveLabel: string;
  onClose: () => void;
  onSave: () => void;
  children: ReactNode;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  const titleId = useId();
  useEffect(() => {
    const dlg = ref.current;
    if (!dlg) return;
    if (open) {
      if (!dlg.open) dlg.showModal();
    } else if (dlg.open) dlg.close();
  }, [open]);
  return (
    <dialog
      ref={ref}
      className="hold-dlg"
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
        className="hold-form"
        onSubmit={(e) => {
          e.preventDefault();
          if (canSave && !busy) onSave();
        }}
      >
        <h2 id={titleId}>{title}</h2>
        <p className="hold-sub">{subtitle}</p>
        {children}
        {error && (
          <p className="acc-problem" role="alert">
            {error}
          </p>
        )}
        <div className="hold-acts">
          <button type="button" className="btn" onClick={onClose}>
            取消
          </button>
          <button type="submit" className="btn ink" disabled={!canSave || busy}>
            {busy ? "保存中" : saveLabel}
          </button>
        </div>
      </form>
    </dialog>
  );
}

export function SuspendDialog({
  target,
  onClose,
  onSaved,
}: {
  target: HoldTarget | null;
  onClose: () => void;
  onSaved: () => void;
}) {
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
  }, [key]);

  const today = localToday();
  const bounds = reviewBounds(today);
  const problem = target ? suspendProblem({ reason, until, note }, today) : "请选择原因。";
  const save = async () => {
    if (!target || problem) return;
    setBusy(true);
    setError("");
    try {
      await authCall("hold-suspend", {
        device_id: target.device_id,
        code: target.code,
        reason,
        note,
        since: today,
        until,
      });
      onSaved();
    } catch (caught) {
      setError(problemOf(caught));
      setBusy(false);
    }
  };

  return (
    <Dialog
      open={target !== null}
      title="挂起这条风险"
      subtitle={target ? `${target.hostname} · ${target.label}` : ""}
      canSave={!problem}
      busy={busy}
      error={error}
      saveLabel="挂起"
      onClose={onClose}
      onSave={() => void save()}
    >
      <div className="hold-field">
        <span className="acc-k">原因</span>
        <Seg<HoldReason | ""> options={REASONS} value={reason} onChange={setReason} />
      </div>
      <label className="hold-field">
        <span className="acc-k">复核日期</span>
        <input className="field" type="date" value={until} min={bounds.min} max={bounds.max} onChange={(e) => setUntil(e.target.value)} />
      </label>
      <label className="hold-field">
        <span className="acc-k">备注</span>
        <textarea className="field" value={note} maxLength={200} rows={3} onChange={(e) => setNote(e.target.value)} />
      </label>
      <p className="acc-hint">只改变“今日”怎么显示。到复核日仍未恢复，会重新变得醒目。登记日为今天（{today}），复核日最长一年。</p>
    </Dialog>
  );
}

export function EditHoldDialog({
  row,
  onClose,
  onSaved,
}: {
  row: HoldRow | null;
  onClose: () => void;
  onSaved: () => void;
}) {
  const [until, setUntil] = useState("");
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const key = row ? `${row.device_id} ${row.code} ${row.until} ${row.note}` : "";

  useEffect(() => {
    setUntil(row?.until ?? "");
    setNote(row?.note ?? "");
    setBusy(false);
    setError("");
  }, [key, row?.until, row?.note]);

  const today = localToday();
  const bounds = reviewBounds(today, row?.since);
  const problem = row ? editProblem(row.since, until, note, today) : "复核日期要选一天。";
  const dirty = row ? until !== row.until || note !== row.note : false;
  const save = async () => {
    if (!row || problem || !dirty) return;
    setBusy(true);
    setError("");
    try {
      await authCall("hold-update", { device_id: row.device_id, code: row.code, note, until });
      onSaved();
    } catch (caught) {
      setError(problemOf(caught));
      setBusy(false);
    }
  };

  return (
    <Dialog
      open={row !== null}
      title="修改挂起"
      subtitle={row ? `${row.hostname || row.device_id} · ${row.reason}` : ""}
      canSave={!problem && dirty}
      busy={busy}
      error={error}
      saveLabel="保存"
      onClose={onClose}
      onSave={() => void save()}
    >
      <label className="hold-field">
        <span className="acc-k">复核日期</span>
        <input className="field" type="date" value={until} min={bounds.min} max={bounds.max} onChange={(e) => setUntil(e.target.value)} />
      </label>
      <label className="hold-field">
        <span className="acc-k">备注</span>
        <textarea className="field" value={note} maxLength={200} rows={3} onChange={(e) => setNote(e.target.value)} />
      </label>
      <p className="acc-hint">{row ? `原因和登记日不变（${row.reason}，${row.since}，${row.by}）。复核日须晚于今天，最长一年。` : ""}</p>
    </Dialog>
  );
}
