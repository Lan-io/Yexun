import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import App from "./App";
import { applyGlass, readGlass } from "./lib/glass";
import "./styles/tokens.css";
import "./styles/base.css";
import "./styles/components.css";
import "./styles/pages.css";
import "./styles/responsive.css";
import "./styles/v3.css";
import "./styles/arch.css";
import "./styles/backups.css";
import "./styles/ask.css";
import "./styles/accounts.css";

/** The cockpit of before, under /old and /wall since LAN-251. Its style sheets load with this file only, never with the new one. */
export function mount(root: HTMLElement): void {
  applyGlass(readGlass());
  createRoot(root).render(
    <StrictMode>
      <App />
    </StrictMode>,
  );
}
