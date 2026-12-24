import { useCallback, useLayoutEffect, useRef, useState, type PointerEvent, type ReactNode } from "react";

export interface TipAt {
  x: number;
  y: number;
  title: string;
  text: ReactNode;
}

/** A note beside the mouse. Everything it says is also in the text for screen readers of what it stands on. */
export function useTip(): [tip: TipAt | null, show: (event: PointerEvent | null, title?: string, text?: ReactNode) => void] {
  const [tip, setTip] = useState<TipAt | null>(null);
  const show = useCallback((event: PointerEvent | null, title = "", text: ReactNode = "") => {
    setTip(event && event.pointerType === "mouse" ? { x: event.clientX, y: event.clientY, title, text } : null);
  }, []);
  return [tip, show];
}

export function Tip({ tip }: { tip: TipAt | null }) {
  const box = useRef<HTMLDivElement>(null);
  useLayoutEffect(() => {
    const el = box.current;
    if (!el || !tip) return;
    const { width, height } = el.getBoundingClientRect();
    const x = tip.x + 14 + width > window.innerWidth - 8 ? tip.x - width - 12 : tip.x + 14;
    const y = tip.y + 16 + height > window.innerHeight - 8 ? tip.y - height - 12 : tip.y + 16;
    el.style.transform = `translate(${Math.max(6, x)}px, ${Math.max(6, y)}px)`;
  }, [tip]);
  if (!tip) return null;
  return (
    <div className="tip" ref={box} aria-hidden="true">
      <b>{tip.title}</b>
      <span>{tip.text}</span>
    </div>
  );
}
