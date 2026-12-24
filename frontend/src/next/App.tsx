import { BrowserRouter, Route, Routes } from "react-router";
import { ROUTER_BASENAME } from "../api/client";
import { HOME, MAIN, OTHER, type SectionKey } from "./lib/sections";
import { Arch } from "./pages/Arch";
import { Backups } from "./pages/Backups";
import { Building, NotFound } from "./pages/Building";
import { Collect } from "./pages/Collect";
import { Device } from "./pages/Device";
import { History } from "./pages/History";
import { Holds } from "./pages/Holds";
import { Overview } from "./pages/Overview";
import { Risks } from "./pages/Risks";
import { Shell } from "./Shell";
import { NextProvider } from "./state";

const BUILT = new Set<SectionKey>(["overview", "risks", "history", "collect", "backups", "arch", "holds"]);

export function NextApp() {
  return (
    <BrowserRouter basename={ROUTER_BASENAME}>
      <NextProvider>
        <Routes>
          <Route path={HOME} element={<Shell />}>
            <Route index element={<Overview />} />
            {[...MAIN, ...OTHER]
              .filter((section) => !BUILT.has(section.key))
              .map((section) => (
                <Route key={section.key} path={section.path} element={<Building section={section} />} />
              ))}
            <Route path="device/:id" element={<Device />} />
            <Route path="risks/:first?/:code?" element={<Risks />} />
            <Route path="history" element={<History />} />
            <Route path="collect" element={<Collect />} />
            <Route path="backups" element={<Backups />} />
            <Route path="arch" element={<Arch />} />
            <Route path="holds" element={<Holds />} />
            <Route path="*" element={<NotFound />} />
          </Route>
        </Routes>
      </NextProvider>
    </BrowserRouter>
  );
}
