import { useEffect, useRef, useState } from "react";
import { still } from "../lib/motion";

/** A figure that runs to its value. ``quick`` while the pointer walks through the nights. */
export function Roll({ value, quick = false }: { value: number; quick?: boolean }) {
  const [shown, setShown] = useState(() => (still() ? value : 0));
  const now = useRef(shown);
  useEffect(() => {
    const from = now.current;
    const length = quick ? 180 : 750;
    if (from === value) return;
    if (still()) {
      now.current = value;
      setShown(value);
      return;
    }
    let frame = 0;
    let start: number | null = null;
    const step = (time: number) => {
      start ??= time;
      const part = Math.min(1, (time - start) / length);
      now.current = part < 1 ? Math.round(from + (value - from) * (1 - (1 - part) ** 3)) : value;
      setShown(now.current);
      if (part < 1) frame = requestAnimationFrame(step);
    };
    frame = requestAnimationFrame(step);
    return () => cancelAnimationFrame(frame);
  }, [value, quick]);
  return (
    <>
      <span aria-hidden="true">{shown}</span>
      <span className="sr">{value}</span>
    </>
  );
}
