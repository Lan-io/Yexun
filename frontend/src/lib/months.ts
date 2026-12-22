import type { BackupCell, BackupDevice } from "../api/types";

export interface ConfigNight {
  date: string;
  changed: { device: BackupDevice; cell: BackupCell }[];
  missing: { device: BackupDevice; cell: BackupCell }[];
  /** Nobody could have collected this night yet. */
  ahead: boolean;
  /** No device has a record of this night. */
  empty: boolean;
}

/** The month night by night: who changed, whose backup is missing. */
export function configNights(dates: string[], devices: BackupDevice[], today: string): ConfigNight[] {
  return dates.map((date, i) => {
    const cells = devices.flatMap((device) => (device.days[i]?.date === date ? [{ device, cell: device.days[i] }] : []));
    return {
      date,
      changed: cells.filter(({ cell }) => cell.status === "changed"),
      missing: cells.filter(({ cell }) => cell.status === "missing"),
      ahead: date > today,
      empty: cells.every(({ cell }) => cell.status === "none"),
    };
  });
}

/** Most windows a tower of the month can hold. */
export const WINDOWS = 26;

/**
 * The windows of every night's tower. While all devices fit, a window is a device and keeps its
 * place from night to night. With more devices only those that changed or lost their backup get
 * a window, over a dark ground floor: the busier the night, the taller its tower.
 */
export function towers(nights: ConfigNight[], devices: BackupDevice[]): (BackupCell["status"] | undefined)[][] {
  if (devices.length <= WINDOWS) return nights.map((_, i) => devices.map((d) => d.days[i]?.status));
  const most = Math.max(1, ...nights.map((n) => n.missing.length + n.changed.length));
  const each = Math.max(1, Math.ceil(most / (WINDOWS - 4)));
  return nights.map((n) => {
    const [missing, changed] = [Math.ceil(n.missing.length / each), Math.ceil(n.changed.length / each)];
    const total = 2 * Math.ceil((missing + changed) / 2) + 2;
    return Array.from({ length: total }, (_, k) => (k < missing ? "missing" : k < missing + changed ? "changed" : "unchanged"));
  });
}
