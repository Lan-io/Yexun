/**
 * LAN-286: what a tap on one night of one device does. Pure.
 * The first activation selects that night; the same cell again asks for the device page.
 * A night with no sample is 「没有数据」, never 「正常」.
 */
import { nightText, type Night } from "./nights.ts";

export interface MatrixCellFact {
  deviceId: string;
  deviceName: string;
  /** Already formatted, the same words the axis uses for that column. */
  dateLabel: string;
  nightIndex: number;
  /** Null when that night was not collected. */
  night: Night | null;
  held: boolean;
}

export interface MatrixPick {
  deviceId: string;
  nightIndex: number;
}

export interface MatrixDescribed {
  device: string;
  date: string;
  status: string;
  summary: string;
}

export interface MatrixActivation extends MatrixDescribed {
  pick: MatrixPick;
  /** True only when this activation is the second one on the same cell. */
  openDevice: boolean;
}

/** A missing night is said as no data. 「正常」 is only a night that was judged fine. */
export function matrixStatus(night: Night | null): string {
  if (night === null || night === "absent") return nightText("absent");
  return nightText(night);
}

export function describeMatrixCell(cell: MatrixCellFact): MatrixDescribed {
  const status = matrixStatus(cell.night);
  const held = cell.held ? "，已挂起" : "";
  return {
    device: cell.deviceName,
    date: cell.dateLabel,
    status,
    summary: `${cell.deviceName}，${cell.dateLabel}，${status}${held}`,
  };
}

export function activateMatrixCell(current: MatrixPick | null, cell: MatrixCellFact): MatrixActivation {
  const described = describeMatrixCell(cell);
  const same = current !== null && current.deviceId === cell.deviceId && current.nightIndex === cell.nightIndex;
  return {
    ...described,
    pick: { deviceId: cell.deviceId, nightIndex: cell.nightIndex },
    openDevice: same,
  };
}
