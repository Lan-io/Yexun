import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { NextApp } from "./App";
import { applyTheme, readTheme } from "./lib/theme";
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

/** LAN-243: the new cockpit under /next. Shares the API client and `src/lib` with /deck, no styles. */
export function mount(root: HTMLElement): void {
  applyTheme(readTheme());
  createRoot(root).render(
    <StrictMode>
      <NextApp />
    </StrictMode>,
  );
}
