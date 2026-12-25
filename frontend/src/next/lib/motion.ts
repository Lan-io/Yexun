/** LAN-264: things move, unless the system asks for less motion. There is no switch for it in the cockpit. */
const system = () => window.matchMedia("(prefers-reduced-motion: reduce)");

export const still = (): boolean => system().matches;

export function onMotion(call: () => void): () => void {
  const asked = system();
  asked.addEventListener("change", call);
  return () => asked.removeEventListener("change", call);
}

/** Until LAN-264 a switch kept its choice in this browser. */
export function forgetSwitch(): void {
  try {
    window.localStorage.removeItem("yexun-still");
  } catch {
    // Private mode: nothing was kept.
  }
}
