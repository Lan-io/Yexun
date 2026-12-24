/**
 * The marks of the cockpit, drawn only here. Cells and colours are copied from docs/designs/assets/, which stays
 * their only source (tests/nextMark.test.mjs). Each size has its own grid: show them at 36 and 16 px or a multiple,
 * never scaled. Colours are the tokens --mark-* and --dawn-* in styles/base.css, for a dark and a light ground.
 */
export function Mark() {
  return (
    <svg className="mark" viewBox="0 0 36 36" width="36" height="36" aria-hidden="true">
      <path fill="var(--mark-lit)" d="M8 0h3v3h-3zM12 0h3v3h-3zM4 4h3v3h-3zM8 4h3v3h-3zM0 8h3v3h-3zM4 8h3v3h-3zM0 12h3v3h-3zM4 12h3v3h-3zM0 16h3v3h-3zM4 16h3v3h-3zM8 16h3v3h-3zM0 20h3v3h-3zM4 20h3v3h-3zM8 20h3v3h-3zM0 24h3v3h-3zM4 24h3v3h-3zM8 24h3v3h-3zM12 24h3v3h-3zM16 24h3v3h-3zM28 24h3v3h-3zM32 24h3v3h-3zM4 28h3v3h-3zM8 28h3v3h-3zM12 28h3v3h-3zM16 28h3v3h-3zM20 28h3v3h-3zM24 28h3v3h-3zM28 28h3v3h-3zM8 32h3v3h-3zM12 32h3v3h-3zM16 32h3v3h-3zM20 32h3v3h-3zM24 32h3v3h-3z" />
      <path fill="var(--mark-dim)" d="M16 0h3v3h-3zM20 0h3v3h-3zM24 0h3v3h-3zM12 4h3v3h-3zM16 4h3v3h-3zM20 4h3v3h-3zM12 8h3v3h-3zM16 8h3v3h-3zM20 8h3v3h-3zM32 8h3v3h-3zM12 12h3v3h-3zM16 12h3v3h-3zM20 12h3v3h-3zM24 12h3v3h-3zM28 12h3v3h-3zM32 12h3v3h-3zM12 16h3v3h-3zM16 16h3v3h-3zM20 16h3v3h-3zM24 16h3v3h-3zM28 16h3v3h-3zM32 16h3v3h-3zM16 20h3v3h-3zM20 20h3v3h-3zM24 20h3v3h-3zM28 20h3v3h-3z" />
      <path fill="var(--mark-mid)" d="M8 8h3v3h-3zM8 12h3v3h-3zM12 20h3v3h-3zM32 20h3v3h-3zM20 24h3v3h-3zM24 24h3v3h-3z" />
      <path fill="var(--mark-lamp)" d="M24 4h7v7h-7z" />
    </svg>
  );
}

/** 拂晓简报: half a sun over the horizon. */
export function DawnMark() {
  return (
    <svg viewBox="0 0 16 16" width="16" height="16" aria-hidden="true">
      <path fill="var(--dawn-sun)" d="M6 3h4v1h-4zM4 4h8v1h-8zM3 5h10v1h-10zM3 6h10v1h-10zM2 7h12v1h-12zM2 8h12v1h-12z" />
      <path fill="var(--dawn-line)" d="M0 10h16v2h-16z" />
      <path fill="var(--dawn-glint)" d="M4 13h8v1h-8z" />
    </svg>
  );
}
