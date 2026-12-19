/**
 * LAN-224: copy plain text. `navigator.clipboard` needs a secure context (https or
 * 127.0.0.1); anywhere else fall back to a hidden textarea. Returns whether it worked.
 */
export async function copyText(text: string): Promise<boolean> {
  try {
    if (navigator.clipboard) {
      await navigator.clipboard.writeText(text);
      return true;
    }
  } catch {
    // Refused by the browser: try the old way.
  }
  const back = document.activeElement as HTMLElement | null;
  const box = document.createElement("textarea");
  box.value = text;
  box.className = "copy-box";
  box.readOnly = true;
  document.body.append(box);
  box.select();
  try {
    return document.execCommand("copy");
  } catch {
    return false;
  } finally {
    box.remove();
    back?.focus({ preventScroll: true });
  }
}
