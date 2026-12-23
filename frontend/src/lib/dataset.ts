import type { Dataset } from "../api/types";

// LAN-172: the dataset mode only arrives with /api/days. If that request fails, keep
// the last mode this origin reported instead of falling back to "local", so the
// demo badge does not disappear. Same origin always serves the same data root.
const DATASET_KEY = "aion.dataset";

export function readDataset(): Dataset | null {
  try {
    const raw = window.localStorage.getItem(DATASET_KEY);
    const parsed: unknown = raw ? JSON.parse(raw) : null;
    if (parsed && typeof parsed === "object" && "mode" in parsed && typeof (parsed as Dataset).mode === "string") {
      return parsed as Dataset;
    }
  } catch {
    // ignore storage errors
  }
  return null;
}

export function writeDataset(dataset: Dataset): void {
  try {
    window.localStorage.setItem(DATASET_KEY, JSON.stringify(dataset));
  } catch {
    // ignore storage errors
  }
}
