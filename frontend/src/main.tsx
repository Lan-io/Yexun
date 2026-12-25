import { loadPage } from "./lib/lazyload";

/** The app's files could not be loaded, so there is no React and no style sheet yet. */
function bootFailed(root: HTMLElement): void {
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

const root = document.getElementById("root")!;
const load = loadPage(() => import("./next/main"));

load()
  .then((app) => app.mount(root))
  .catch((error: unknown) => {
    bootFailed(root);
    throw error;
  });
