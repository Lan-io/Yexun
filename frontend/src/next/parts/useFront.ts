import { useMemo } from "react";
import { api, useResource } from "../../api/client";
import type { DevicePayload } from "../../api/types";
import type { Trend } from "../lib/board";
import { frontOf } from "../lib/chassis";
import { monthDay } from "../lib/dates";
import { noFront, portFaults, portsCut } from "../lib/device";
import type { Night } from "../lib/nights";
import type { FleetRow } from "../lib/overview";
import { buildPanel, type Panel } from "../lib/panel";

const COLLECTED = new Set<Night>(["ok", "p0", "p1", "p2", "p3", "unrated"]);

export interface Front {
  panel: Panel | null;
  /** Loaded device payload when available. */
  data: DevicePayload | null;
  /** The device had no data that night: the day the outline is taken from. */
  ghostOf: string | undefined;
  waiting: boolean;
  /** Why there is no drawing; empty while nobody knows. */
  why: string;
  what: string;
  error: Error | null;
  retry: () => void;
}

/** What the drawing of a device needs. A night without data shows the outline of the last night that has some. */
export function useFront(
  row: FleetRow | undefined,
  date: string | null,
  word: string,
  nights: readonly Night[] | undefined,
  dates: readonly string[],
  /** Whether the 30 nights are there. */
  known: Trend,
): Front {
  const ghost = row !== undefined && !row.measured;
  const last = useMemo<string | null>(() => {
    let day: string | null = null;
    nights?.slice(0, -1).forEach((night, i) => {
      if (COLLECTED.has(night)) day = dates[i];
    });
    return day;
  }, [nights, dates]);
  const own = useResource<DevicePayload>(!row || !date || ghost ? null : api.device(row.id, date));
  const before = useResource<DevicePayload>(row && ghost && last ? api.device(row.id, last) : null);
  const { error, loading, retry, ...rest } = ghost ? before : own;
  // The resource still holds the previous device while the next one loads.
  const data = rest.data?.card.device_id === row?.id ? rest.data : null;
  const panel = useMemo(() => {
    if (!row || !data || portsCut(data)) return null;
    const built = buildPanel(data, ghost ? new Map() : portFaults(row).text);
    return frontOf(built).length ? built : null;
  }, [data, ghost, row]);
  return {
    panel,
    data,
    ghostOf: ghost && last ? monthDay(last) : undefined,
    waiting: loading || (ghost && known === "loading"),
    why: ghost ? (known === "missing" ? "近 30 夜未取到，没有可参照的面板。" : "没有可参照的面板。") : data ? noFront(data, word, last) : "",
    what: ghost && last ? `${monthDay(last)} 的面板` : "设备面板",
    error,
    retry,
  };
}
