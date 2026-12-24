// LAN-235: every request says how long ago the person did something here, so that the refresh of an open page is
// not taken for a person. The sign-in service can only end a session earlier by it. Opening the page is an act.
type Moment = { wall: number; page: number };
const moment = (): Moment => ({ wall: Date.now(), page: performance.now() });
let lastAct = moment();

if (typeof window !== "undefined") {
  const act = (event: Event) => {
    if (event.isTrusted) lastAct = moment();
  };
  for (const kind of ["pointerdown", "keydown", "wheel", "touchmove"]) window.addEventListener(kind, act, { capture: true, passive: true });
}

/** Whole seconds, by the longer of two clocks: one can be set back, the other may stand still while the computer sleeps. */
export function idleSeconds(now: Moment, act: Moment): number {
  return Math.floor(Math.max(now.wall - act.wall, now.page - act.page, 0) / 1000);
}

export const idleHeader = () => ({ "X-Aion-Idle": String(idleSeconds(moment(), lastAct)) });
