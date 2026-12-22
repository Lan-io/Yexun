import { useCallback, useEffect, useId, useRef, useState } from "react";
import type { ReactNode } from "react";

/** A button with a small panel under it. Closes on Escape, on a click outside and after a choice. */
export function Menu({
  label,
  children,
  align = "right",
  className = "",
  title,
}: {
  label: ReactNode;
  children: (close: () => void) => ReactNode;
  align?: "left" | "right";
  className?: string;
  title?: string;
}) {
  const [open, setOpen] = useState(false);
  const root = useRef<HTMLDivElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const id = useId();
  const close = useCallback(() => setOpen(false), []);

  useEffect(() => {
    if (!open) return;
    const onPointer = (e: PointerEvent) => {
      if (!root.current?.contains(e.target as Node)) setOpen(false);
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== "Escape") return;
      e.stopPropagation();
      setOpen(false);
      trigger.current?.focus();
    };
    document.addEventListener("pointerdown", onPointer);
    document.addEventListener("keydown", onKey, true);
    return () => {
      document.removeEventListener("pointerdown", onPointer);
      document.removeEventListener("keydown", onKey, true);
    };
  }, [open]);

  return (
    <div className={`yx-menu ${className}`} ref={root} data-align={align}>
      <button type="button" ref={trigger} className="yx-tool" aria-expanded={open} aria-controls={id} title={title} onClick={() => setOpen(!open)}>
        {label}
        <svg viewBox="0 0 10 6" width="9" height="6" aria-hidden="true">
          <path d="M1 1l4 4 4-4" fill="none" stroke="currentColor" strokeWidth="1.5" />
        </svg>
      </button>
      {open && (
        <div className="yx-menu-pop" id={id} data-menu="">
          {children(close)}
        </div>
      )}
    </div>
  );
}
