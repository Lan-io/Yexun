/**
 * A table to look up a word that comes from outside: an address, a hand-written file, the output of a device.
 * It knows only its own entries. A plain object also answers to "constructor" or "toString", with a piece of code.
 */
export function words<T>(own: Record<string, T>): Record<string, T> {
  return Object.assign(Object.create(null) as Record<string, T>, own);
}

/** Said wherever nginx or a service answers 429 for a reason of its own. */
export const TOO_MANY = "请求太频繁，请稍后再试";
