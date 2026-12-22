import type { ReactNode } from "react";

/** Loading and failure of a page's main request, in the page's own words. */
export function Load<T>({
  res,
  what,
  children,
}: {
  res: { data: T | null; error: Error | null; retry: () => void };
  what: string;
  children: (data: T) => ReactNode;
}) {
  if (res.error) {
    return (
      <div className="yx-state" role="alert">
        <h1>{what}没有读到</h1>
        <p>{res.error.message}</p>
        <button type="button" className="yx-btn" onClick={res.retry}>
          重试
        </button>
      </div>
    );
  }
  if (!res.data) {
    return (
      <>
        <div className="yx-sky" aria-hidden="true" />
        <p className="yx-quiet yx-wait yx-pad" role="status">
          正在读取{what}
        </p>
      </>
    );
  }
  return <>{children(res.data)}</>;
}
