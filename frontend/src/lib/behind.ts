/**
 * LAN-261: what an open page still shows although its refresh failed, and since when. Pure.
 * A failed refresh keeps the last good figures; the page then says how old they are.
 */
export class Behind {
  private readonly loaded = new Map<object, number>();
  private readonly listeners = new Set<() => void>();

  /** ``who`` still shows what it loaded at ``at``. */
  add(who: object, at: number): void {
    if (this.loaded.get(who) === at) return;
    this.loaded.set(who, at);
    this.tell();
  }

  /** ``who`` is up to date again, or no longer on the page. */
  drop(who: object): void {
    if (this.loaded.delete(who)) this.tell();
  }

  /** The time of the oldest figures on the page; null when all are up to date. */
  readonly since = (): number | null => (this.loaded.size ? Math.min(...this.loaded.values()) : null);

  readonly subscribe = (heard: () => void): (() => void) => {
    this.listeners.add(heard);
    return () => this.listeners.delete(heard);
  };

  private tell(): void {
    for (const heard of this.listeners) heard();
  }
}
