import type { ReactNode } from "react";

export function Failed({ what, error, retry }: { what: string; error: Error; retry: () => void }) {
  return (
    <div className="yx-state" role="alert">
      <h1>{what}没有读到</h1>
      <p>{error.message}</p>
      <button type="button" className="yx-btn" onClick={retry}>
        重试
      </button>
    </div>
  );
}

/** The header's place is kept, so nothing jumps when the page arrives. */
export function Waiting({ what }: { what: string }) {
  return (
    <>
      <div className="yx-sky" aria-hidden="true" />
      <p className="yx-quiet yx-wait yx-pad" role="status">
        正在读取{what}
      </p>
    </>
  );
}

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
  if (res.error) return <Failed what={what} error={res.error} retry={res.retry} />;
  if (!res.data) return <Waiting what={what} />;
  return <>{children(res.data)}</>;
}
