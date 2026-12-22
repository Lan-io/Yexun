import { ridge } from "../lib/sky";

const FAR = ridge(58, 2.1);
const NEAR = ridge(34, 5.4);

/** Two lines of hills on the horizon. Scenery: no towers and no lights, so it cannot be read as a device. */
export function Hills() {
  return (
    <svg className="yx-hills" viewBox="0 -60 1200 60" preserveAspectRatio="none" aria-hidden="true">
      <path d={FAR} />
      <path d={NEAR} />
    </svg>
  );
}
