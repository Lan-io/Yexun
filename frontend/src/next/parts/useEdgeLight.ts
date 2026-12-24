import { useEffect, type RefObject } from "react";

/** A soft light on the edge of the panel under the mouse. ``ready``: the page is there, not a line that it loads. */
export function useEdgeLight(page: RefObject<HTMLElement | null>, ready = true) {
  useEffect(() => {
    const el = page.current;
    if (!el) return;
    let lit: HTMLElement | null = null;
    const onMove = (event: globalThis.PointerEvent) => {
      const pane = event.pointerType === "mouse" && event.target instanceof Element ? event.target.closest<HTMLElement>(".pane") : null;
      if (pane !== lit) lit?.style.removeProperty("--light");
      lit = pane;
      if (!pane) return;
      const { left, top } = pane.getBoundingClientRect();
      pane.style.setProperty("--light", "1");
      pane.style.setProperty("--light-x", `${event.clientX - left}px`);
      pane.style.setProperty("--light-y", `${event.clientY - top}px`);
    };
    const onLeave = () => {
      lit?.style.removeProperty("--light");
      lit = null;
    };
    el.addEventListener("pointermove", onMove);
    el.addEventListener("pointerleave", onLeave);
    return () => {
      el.removeEventListener("pointermove", onMove);
      el.removeEventListener("pointerleave", onLeave);
    };
  }, [page, ready]);
}
