import { QaError } from "../../../api/client";
import { problemText } from "../../../lib/accounts";

/** Why the sign-in service did not do it, in words. */
export function reasonOf(error: unknown): string {
  return problemText(error instanceof QaError ? error.failure.code : "network");
}
