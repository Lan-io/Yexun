import { useSyncExternalStore } from "react";
import { onMotion, still } from "../lib/motion";

/** Whether things must stand still right now. */
export const useStill = (): boolean => useSyncExternalStore(onMotion, still);
