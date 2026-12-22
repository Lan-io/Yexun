import { useEffect, useState } from "react";
import { copyText } from "../lib/clipboard";

/** Copies one line of text and says whether it worked. */
export function Copy({ text, what }: { text: string; what: string }) {
  const [state, setState] = useState<"idle" | "ok" | "fail">("idle");
  useEffect(() => {
    if (state === "idle") return;
    const t = window.setTimeout(() => setState("idle"), 2000);
    return () => window.clearTimeout(t);
  }, [state]);
  return (
    <button type="button" className="yx-copy" data-state={state} aria-label={`复制${what} ${text}`} onClick={async () => setState((await copyText(text)) ? "ok" : "fail")}>
      <span role="status">{state === "ok" ? "已复制" : state === "fail" ? "没有复制成功" : "复制"}</span>
    </button>
  );
}

/** Read-only commands from the model, checked by the server before they were kept. */
export function Commands({ rows }: { rows: { hostname?: string; command: string }[] }) {
  return (
    <ul className="yx-cmds">
      {rows.map((r) => (
        <li key={`${r.hostname ?? ""}-${r.command}`}>
          {r.hostname && <span>{r.hostname}</span>}
          <code>{r.command}</code>
          <Copy text={r.command} what="命令" />
        </li>
      ))}
    </ul>
  );
}
