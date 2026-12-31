/** LAN-287: which cockpit shortcuts may run, and how the history page moves. Pure. */

export interface ShortcutState {
  ctrlKey?: boolean;
  altKey?: boolean;
  metaKey?: boolean;
  /** A composition is in progress (Chinese IME, or the 229 / Process key). */
  isComposing?: boolean;
  key?: string;
  /** input, textarea, select, or contenteditable. */
  editing?: boolean;
  /** Focus is inside a dialog or popup, or one is open. */
  dialog?: boolean;
}

const EDITING = /^(INPUT|TEXTAREA|SELECT)$/;

/** input, textarea, select, or contenteditable. A plain object is enough; the event reader uses the same check. */
export function editingElement(el: { tagName?: string; isContentEditable?: boolean } | null | undefined): boolean {
  if (!el) return false;
  return !!el.isContentEditable || EDITING.test(el.tagName ?? "");
}

/** A composition is in progress: the flag, the Process key, or keyCode 229. */
export function composingKey(event: { isComposing?: boolean; key?: string; keyCode?: number }): boolean {
  return !!event.isComposing || event.key === "Process" || event.keyCode === 229;
}

/** True when the key belongs to typing, a dialog, or a modifier chord. */
export function shortcutBlocked(state: ShortcutState): boolean {
  if (state.isComposing || state.key === "Process") return true;
  if (state.ctrlKey || state.altKey || state.metaKey) return true;
  if (state.editing || state.dialog) return true;
  return false;
}

/** Read the fields {@link shortcutBlocked} needs off a browser event. */
export function shortcutState(event: Pick<KeyboardEvent, "ctrlKey" | "altKey" | "metaKey" | "isComposing" | "key" | "target" | "keyCode">): ShortcutState {
  const el = event.target instanceof HTMLElement ? event.target : null;
  const inside = !!el?.closest("dialog, [role=dialog], [role=listbox], .night-pop, .pop, [data-popup]");
  const open = typeof document !== "undefined" && document.querySelector("dialog[open], [role=dialog], .night-pop, .finder-list, [data-popup]") !== null;
  return {
    ctrlKey: event.ctrlKey,
    altKey: event.altKey,
    metaKey: event.metaKey,
    isComposing: composingKey(event),
    key: event.key,
    editing: editingElement(el),
    dialog: inside || open,
  };
}

export type HistoryAction = { kind: "ignore" } | { kind: "list"; index: number } | { kind: "cell"; index: number; open: boolean };

/**
 * One step on the history page. j and k only change the list index.
 * Arrows, Home and End only change the chart index. Enter on a chart is the activation.
 */
export function historyShortcut(state: ShortcutState, where: "list" | "cell", index: number, count: number, key: string): HistoryAction {
  if (shortcutBlocked(state) || count <= 0) return { kind: "ignore" };
  if (where === "list") {
    const next = listIndex(index, count, key);
    return next === null ? { kind: "ignore" } : { kind: "list", index: next };
  }
  const step = cellStep(index, count, key);
  return step === null ? { kind: "ignore" } : { kind: "cell", index: step.index, open: step.open };
}

function listIndex(index: number, count: number, key: string): number | null {
  const clamp = (to: number) => Math.max(0, Math.min(count - 1, to));
  if (key === "j") return clamp(index < 0 ? 0 : index + 1);
  if (key === "k") return clamp(index < 0 ? 0 : index - 1);
  return null;
}

function cellStep(index: number, count: number, key: string): { index: number; open: boolean } | null {
  const from = index < 0 ? count - 1 : index;
  const stay = (to: number, open: boolean) => ({ index: Math.max(0, Math.min(count - 1, to)), open });
  if (key === "ArrowLeft") return stay(from - 1, false);
  if (key === "ArrowRight") return stay(from + 1, false);
  if (key === "Home") return stay(0, false);
  if (key === "End") return stay(count - 1, false);
  if (key === "Enter" || key === " ") return stay(from, true);
  return null;
}

/** Put the keyboard where the reader can see it, without scrolling the page away. */
export function showFocus(node: HTMLElement | null): void {
  node?.focus({ preventScroll: true, focusVisible: true } as FocusOptions);
}
