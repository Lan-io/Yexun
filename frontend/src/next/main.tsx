import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { NextApp } from "./App";
import { forgetSwitch } from "./lib/motion";
import { followTabColour } from "./lib/tabIcon";
import { applyTheme, readTheme } from "./lib/theme";
import "./styles/noto-sans-sc.css";
import "./styles/base.css";
import "./styles/shell.css";
import "./styles/parts.css";
import "./styles/overview.css";
import "./styles/device.css";
import "./styles/risks.css";
import "./styles/history.css";
import "./styles/collect.css";
import "./styles/backups.css";
import "./styles/ask.css";
import "./styles/arch.css";
import "./styles/accounts.css";

/** LAN-243: the cockpit, under /deck since LAN-251. Shares the API client and `src/lib` with the one of before, no styles. */
export function mount(root: HTMLElement): void {
  applyTheme(readTheme());
  forgetSwitch();
  followTabColour();
  createRoot(root).render(
    <StrictMode>
      <NextApp />
    </StrictMode>,
  );
}
