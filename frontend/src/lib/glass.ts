/** LAN-222: the glass look of floating layers, switched per browser. */

const GLASS_KEY = "yexun-glass";

export function readGlass(): boolean {
  try {
    return window.localStorage.getItem(GLASS_KEY) !== "off";
  } catch {
    return true;
  }
}

/** tokens.css turns the glass tokens opaque under `data-glass="off"`. */
export function applyGlass(on: boolean): void {
  if (on) delete document.documentElement.dataset.glass;
  else document.documentElement.dataset.glass = "off";
}

export function saveGlass(on: boolean): void {
  applyGlass(on);
  try {
    if (on) window.localStorage.removeItem(GLASS_KEY);
    else window.localStorage.setItem(GLASS_KEY, "off");
  } catch {
    // Ignore storage errors under restricted browser modes.
  }
}
