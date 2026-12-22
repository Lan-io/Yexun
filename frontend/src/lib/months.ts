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
