import type { ReactNode } from "react";
import { ApiError } from "../../api/client";
import { statusText } from "../lib/wording";

/** Shown late (CSS), so a quick answer does not flash it. */
export function Loading({ what }: { what: string }) {
  return (
    <p className="note loading" role="status">
      正在读取{what}
    </p>
  );
}

export function Empty({ children }: { children: ReactNode }) {
  return <p className="note">{children}</p>;
}

/** Its own words where they are Chinese; otherwise what the number means. Codes and English stay out. */
export const reasonOf = (error: Error): string => (error instanceof ApiError ? `${/[\u4e00-\u9fff]/.test(error.message) ? error.message : statusText(error.status)}（${error.status}）` : "连不上驾驶舱服务");

/** Names what is missing. A value that could not be read never shows as 0 or as normal. */
export function Missing({ what, error, onRetry }: { what: string; error: Error; onRetry: () => void }) {
  return <Unread what={what} reason={reasonOf(error)} onRetry={onRetry} />;
}

/** The same for the sign-in and Q&A services, whose failures come with a sentence of their own. */
export function Unread({ what, reason, onRetry }: { what: string; reason: string; onRetry: () => void }) {
  return (
    <div className="note missing" role="alert">
      <p>
        <b>{what}未取到</b>
        <span>{reason}</span>
      </p>
      <button type="button" className="btn" onClick={onRetry}>
        重试
      </button>
    </div>
  );
}
