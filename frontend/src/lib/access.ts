/**
 * LAN-217: who is signed in and what the page may offer. Pure, no React.
 * Only decides what is shown; the server refuses what an account may not do.
 */
export type GateMode = "" | "1" | "accounts";
export type Role = "viewer" | "admin";
export type Source = "local" | "radius";

export interface Me {
  username: string;
  display_name: string;
  role: Role;
  source: Source;
  can_ask: boolean;
  totp_on: boolean;
}

export interface Access {
  /** Personal accounts are in use (not the shared gate code, not a local start). */
  accounts: boolean;
  me: Me | null;
  admin: boolean;
  canDownload: boolean;
}

/** ``known``: the first answer has arrived, so the sign-in mode is certain. Until then nothing is offered. */
export function accessOf(mode: GateMode, known: boolean, me: Me | null): Access {
  const accounts = mode === "accounts";
  const admin = accounts && me?.role === "admin";
  return { accounts, me: accounts ? me : null, admin, canDownload: known && (!accounts || admin) };
}
