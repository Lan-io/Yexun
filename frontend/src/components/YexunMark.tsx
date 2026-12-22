export type MarkVariant = "auto" | "standard" | "small";
export type MarkTone = "dark" | "light";

/**
 * 夜巡 crescent-and-patrol-light mark (64-unit grid, docs/designs/yexun-brand.md).
 * Below 40px switches automatically to the thicker small-size geometry.
 */
export function YexunMark({
  size = 32,
  variant = "auto",
  tone = "dark",
  className = "yexun-mark",
  label,
}: {
  size?: number;
  variant?: MarkVariant;
  tone?: MarkTone;
  className?: string;
  label?: string;
}) {
  const small = variant === "small" || (variant === "auto" && size < 40);
  const moon = tone === "light" ? "#15161a" : "#f2f1ec";
  const patrol = tone === "light" ? "#d24c16" : "#ff6a2b";
  return (
    <svg
      className={className}
      viewBox="0 0 64 64"
      width={size}
      height={size}
      role={label ? "img" : undefined}
      aria-label={label}
      aria-hidden={label ? undefined : true}
    >
      {small ? (
        <>
          <path d="M30.62 10.04A22 22 0 1 0 53.13 38.14A18 18 0 0 1 30.62 10.04Z" fill={moon} />
          <circle cx="49.18" cy="18.26" r="5.5" fill={patrol} />
        </>
      ) : (
        <>
          <path d="M26.65 10.66A22 22 0 1 0 51.66 41.88A20 20 0 1 1 26.65 10.66Z" fill={moon} />
          <circle cx="49.17" cy="18.25" r="4" fill={patrol} />
        </>
      )}
    </svg>
  );
}
