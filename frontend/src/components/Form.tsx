import { useEffect, useState } from "react";
import type { ReactNode } from "react";

export function Field({ label, hint, group, children }: { label: string; hint?: ReactNode; group?: boolean; children: ReactNode }) {
  const Tag = group ? "div" : "label";
  return (
    <Tag className="yx-field" {...(group ? { role: "group", "aria-label": label } : {})}>
      <span>{label}</span>
      {children}
      {hint && <small>{hint}</small>}
    </Tag>
  );
}

/** Two clicks: the first one only changes the words, and they change back after a while. */
export function Confirm({ label, ask, disabled, onYes }: { label: string; ask: string; disabled: boolean; onYes: () => void }) {
  const [armed, setArmed] = useState(false);
  useEffect(() => {
    if (!armed) return;
    const t = window.setTimeout(() => setArmed(false), 5000);
    return () => window.clearTimeout(t);
  }, [armed]);
  return (
    <button
      type="button"
      className="yx-btn"
      data-armed={armed || undefined}
      disabled={disabled}
      onBlur={() => setArmed(false)}
      onClick={() => {
        if (armed) onYes();
        setArmed(!armed);
      }}
    >
      {armed ? ask : label}
    </button>
  );
}

export function Back({ onClick, children }: { onClick: () => void; children: ReactNode }) {
  return (
    <button type="button" className="yx-back" onClick={onClick}>
      <svg viewBox="0 0 8 12" width="7" height="11" aria-hidden="true">
        <path d="M6.5 1L1.5 6l5 5" fill="none" stroke="currentColor" strokeWidth="1.7" />
      </svg>
      {children}
    </button>
  );
}
