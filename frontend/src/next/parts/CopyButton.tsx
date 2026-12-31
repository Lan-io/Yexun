import { useEffect, useState } from "react";
import { copyText } from "../../lib/clipboard";
import { Icon } from "./Icon";

export function CopyButton({ text, label }: { text: string; label?: string }) {
  const [state, setState] = useState<"idle" | "done" | "failed">("idle");
  useEffect(() => {
    if (state === "idle") return;
    const timer = window.setTimeout(() => setState("idle"), 2000);
    return () => window.clearTimeout(timer);
  }, [state]);
  return (
    <button
      type="button"
      className="copy"
      aria-label={label ?? `复制命令 ${text}`}
      onClick={async () => setState((await copyText(text)) ? "done" : "failed")}
    >
      {state === "idle" ? <Icon name="copy" /> : <span role="status">{state === "done" ? "已复制" : "复制失败"}</span>}
    </button>
  );
}
