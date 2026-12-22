import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import App from "./App";
import { applyTheme, readTheme } from "./lib/theme";
import "./styles/tokens.css";
import "./styles/base.css";
import "./styles/components.css";
import "./styles/pages.css";
import "./styles/responsive.css";
import "./styles/v3.css";
import "./styles/backups.css";
import "./styles/ask.css";
import "./styles/accounts.css";
import "./styles/theme.css";
import "./styles/sky.css";
import "./styles/today.css";
import "./styles/devices.css";
import "./styles/device.css";
import "./styles/history.css";
import "./styles/config.css";
import "./styles/ops.css";
import "./styles/forms.css";
import "./styles/about.css";

applyTheme(readTheme());

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <App />
  </StrictMode>,
);
