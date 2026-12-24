/** LAN-255: whether things move. Off when the system asks for less motion, or by the switch in the menu. */
const KEY = "yexun-still";
const heard = new Set<() => void>();
let off = false;

const system = () => window.matchMedia("(prefers-reduced-motion: reduce)");

export const still = (): boolean => off || system().matches;
/** The system asks for it: the switch in the menu cannot turn motion on. */
export const stillBySystem = (): boolean => system().matches;

function apply(): void {
  document.documentElement.toggleAttribute("data-still", still());
  for (const call of heard) call();
}

/** Reads the choice kept in this browser and follows the system from then on. */
export function startMotion(): void {
  try {
    off = window.localStorage.getItem(KEY) === "1";
  } catch {
    off = false;
  }
  system().addEventListener("change", apply);
  apply();
}

export function setStill(value: boolean): void {
  off = value;
  try {
    window.localStorage.setItem(KEY, value ? "1" : "0");
  } catch {
    // Private mode: the choice lasts for this page only.
  }
  apply();
}

export function onMotion(call: () => void): () => void {
  heard.add(call);
  return () => {
    heard.delete(call);
  };
}
