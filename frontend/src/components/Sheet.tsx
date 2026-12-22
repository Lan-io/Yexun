import { useEffect, useRef, useState } from "react";
import type { ReactNode } from "react";

export function useNarrow(query = "(max-width: 900px)"): boolean {
  const [hit, setHit] = useState(() => window.matchMedia(query).matches);
  useEffect(() => {
    const mq = window.matchMedia(query);
    const on = () => setHit(mq.matches);
    mq.addEventListener("change", on);
    return () => mq.removeEventListener("change", on);
  }, [query]);
  return hit;
}

/** On a phone a detail covers the page, and Back or Escape closes it. */
export function Sheet({ label, children, onClose }: { label: string; children: ReactNode; onClose: () => void }) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    if (!ref.current?.open) ref.current?.showModal();
    ref.current?.focus();
  }, []);
  return (
    <dialog ref={ref} className="yx-sheet" tabIndex={-1} aria-label={label} onClose={onClose}>
      {children}
    </dialog>
  );
}
