import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import App from "./App";
import { applyTheme, readTheme } from "./lib/theme";
import "./styles/base.css";
import "./styles/theme.css";
import "./styles/picker.css";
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
