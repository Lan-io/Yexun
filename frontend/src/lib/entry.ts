/**
 * LAN-251: the cockpit of before stays under /old until it is removed, and /wall with it. Everything else is the new
 * one, which also knows where the old addresses went. `base` is the deploy prefix ("/" or "/aion/").
 */
export function isOldPath(pathname: string, base: string): boolean {
  const prefix = base.endsWith("/") ? base : `${base}/`;
  if (!pathname.startsWith(prefix)) return false;
  return /^(old|wall)(\/|$)/.test(pathname.slice(prefix.length));
}

/** The cockpit of before keeps its own addresses, one level down: /old/deck/risks. Only /wall stands where it stood. */
export function oldBasename(pathname: string, base: string): string | undefined {
  const prefix = base.endsWith("/") ? base : `${base}/`;
  if (pathname.startsWith(`${prefix}old`)) return `${prefix}old`;
  return prefix === "/" ? undefined : prefix.slice(0, -1);
}

/** The app's files could not be loaded, so there is no React and no style sheet yet. */
export function bootFailed(root: HTMLElement): void {
  const box = document.createElement("div");
  box.setAttribute("role", "alert");
  box.style.cssText = "padding:48px 24px;color:#F2F1EC;background:#0E1116;min-height:100vh;font:14px/1.6 system-ui,sans-serif";
  const text = document.createElement("p");
  text.textContent = "页面文件未取到。可能刚升级过，或网络断开。";
  const again = document.createElement("button");
  again.type = "button";
  again.textContent = "重新加载";
  again.addEventListener("click", () => window.location.reload());
  box.append(text, again);
  root.replaceChildren(box);
}
