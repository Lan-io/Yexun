import type { CSSProperties, ReactNode } from "react";
import { Hills } from "./Hills";
import { Moon } from "./Moon";

/**
 * The strip of night at the top of a page. It takes the place of a headline: the page's main
 * figure is drawn, not told. ``title`` is for screen readers and is not shown.
 */
export function Sky({
  title,
  share,
  figure,
  caption,
  state,
  children,
  className = "",
}: {
  title: string;
  /** Lit part of the moon, 0–1; null = unknown; leave out for no moon. */
  share?: number | null;
  figure?: ReactNode;
  caption?: ReactNode;
  /** A short state in place of the figure when there is nothing to draw. */
  state?: ReactNode;
  children?: ReactNode;
  className?: string;
}) {
  return (
    <header
      className={`yx-sky ${className}`}
      data-flat={share === undefined && !figure && !state ? "" : undefined}
      // The more of the moon is lit, the brighter the air around it.
      style={share == null ? undefined : ({ "--shine": share } as CSSProperties)}
    >
      <Hills />
      <h1 className="yx-sr">{title}</h1>
      {(share !== undefined || figure || state) && (
        <div className="yx-sky-moon">
          {share !== undefined && <Moon share={share} size={92} />}
          <div>
            {state ? <p className="yx-sky-state">{state}</p> : <p className="yx-sky-fig">{figure}</p>}
            {caption && <p className="yx-sky-cap">{caption}</p>}
          </div>
        </div>
      )}
      <div className="yx-sky-scene">{children}</div>
    </header>
  );
}
