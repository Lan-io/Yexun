import { BrowserRouter, Route, Routes } from "react-router";
import { ROUTER_BASENAME } from "../api/client";
import { HOME, MAIN, OTHER } from "./lib/sections";
import { Building, DevicePlaceholder, NotFound } from "./pages/Building";
import { NightsPreview } from "./pages/NightsPreview";
import { Shell } from "./Shell";
import { NextProvider } from "./state";

export function NextApp() {
  return (
    <BrowserRouter basename={ROUTER_BASENAME}>
      <NextProvider>
        <Routes>
          <Route path={HOME} element={<Shell />}>
            <Route index element={<NightsPreview />} />
            {[...MAIN, ...OTHER]
              .filter((section) => section.key !== "overview")
              .map((section) => (
                <Route key={section.key} path={section.path} element={<Building section={section} />} />
              ))}
            <Route path="device/:id" element={<DevicePlaceholder />} />
            <Route path="*" element={<NotFound />} />
          </Route>
        </Routes>
      </NextProvider>
    </BrowserRouter>
  );
}
