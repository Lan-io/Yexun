/** LAN-287: the device id carried from one cockpit page to the next. Pure. */
import { formatDiffParam, parseDiffParam } from "../../lib/backups.ts";
import { riskPath } from "./risks.ts";
import { HOME } from "./sections.ts";

const ID = /^[A-Za-z0-9_-]+$/;

/** The text the device page copies: the stable device id itself. */
export function deviceCopyText(deviceId: string): string {
  return deviceId;
}

/** Device id on a cross-page link, or null when it is absent or not an id. */
export function deviceParam(raw: string | null): string | null {
  if (!raw || !ID.test(raw)) return null;
  return raw;
}

/** The existing risk page for one device and code. */
export const riskDetailPath = riskPath;

export function historyDevicePath(deviceId: string): string {
  return `${HOME}/history?device=${encodeURIComponent(deviceId)}`;
}

export function deviceDetailPath(deviceId: string): string {
  return `${HOME}/device/${encodeURIComponent(deviceId)}`;
}

/** Hardware on that device. The hash lands on the hardware section. */
export function hardwarePath(deviceId: string): string {
  return `${deviceDetailPath(deviceId)}#hardware`;
}

/** Backup diff for that device on that night: `diff=<id>@<date>`. */
export function backupDevicePath(deviceId: string, date: string): string {
  return `${HOME}/backups?diff=${formatDiffParam({ deviceId, date })}`;
}

/** The device a backup address names, after the link helper has encoded it. */
export function deviceInBackupPath(path: string): string | null {
  const query = path.split("?")[1]?.split("#")[0] ?? "";
  return parseDiffParam(new URLSearchParams(query).get("diff"))?.deviceId ?? null;
}
