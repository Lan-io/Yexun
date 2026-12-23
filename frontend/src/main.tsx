import { bootFailed, isNextPath } from "./lib/entry";
import { loadPage } from "./lib/lazyload";

// LAN-243: two separate apps behind one index.html. Each brings its own style sheets, so
// only the one that is opened may load; going from one to the other is a full page load.
const root = document.getElementById("root")!;
const load = isNextPath(window.location.pathname, import.meta.env.BASE_URL)
  ? loadPage(() => import("./next/main"))
  : loadPage(() => import("./deck"));

load()
  .then((app) => app.mount(root))
  .catch((error: unknown) => {
    bootFailed(root);
    throw error;
  });
