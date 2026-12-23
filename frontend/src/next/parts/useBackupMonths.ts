import { useMemo } from "react";
import { api, useResource } from "../../api/client";
import type { BackupsPayload } from "../../api/types";
import { monthsOf } from "../lib/device";

/** The backup calendar is read month by month; 30 nights touch at most three. ``months`` is null until all are here. */
export function useBackupMonths(dates: readonly string[]): { months: BackupsPayload[] | null; error: Error | null; retry: () => void } {
  const names = monthsOf(dates);
  const [first, second, third] = names;
  const a = useResource<BackupsPayload>(first ? api.backups(first) : null);
  const b = useResource<BackupsPayload>(second ? api.backups(second) : null);
  const c = useResource<BackupsPayload>(third ? api.backups(third) : null);
  const months = useMemo(() => {
    // A resource still holds the month before while the next one loads.
    const got = [a.data, b.data, c.data].filter((month): month is BackupsPayload => month !== null);
    const ordered = [first, second, third].filter(Boolean).map((name) => got.find((month) => month.month === name));
    return ordered.length && ordered.every(Boolean) ? (ordered as BackupsPayload[]) : null;
  }, [first, second, third, a.data, b.data, c.data]);
  return {
    months,
    error: a.error ?? b.error ?? c.error,
    retry: () => [a, b, c].forEach((month) => month.error && month.retry()),
  };
}
