import type { ReactNode } from "react";
import { BrowserRouter, Navigate, Route, Routes, useLocation } from "react-router";
import { ROUTER_BASENAME } from "../api/client";
import { movedTo } from "./lib/moved";
import { HOME } from "./lib/sections";
import { Accounts } from "./pages/Accounts";
import { Arch } from "./pages/Arch";
import { Ask } from "./pages/Ask";
import { Backups } from "./pages/Backups";
import { Collect } from "./pages/Collect";
import { Device } from "./pages/Device";
import { NotFound } from "./pages/Fallback";
import { History } from "./pages/History";
import { Holds } from "./pages/Holds";
import { Overview } from "./pages/Overview";
import { Risks } from "./pages/Risks";
import { Shell } from "./Shell";
import { NextProvider } from "./state";

/** An address of before leads to its page of now. */
function Moved({ children }: { children: ReactNode }) {
  const { pathname, search } = useLocation();
  const to = movedTo(pathname, search);
  return to === null ? children : <Navigate to={to} replace />;
}

export function NextApp() {
  return (
    <BrowserRouter basename={ROUTER_BASENAME}>
      <Moved>
        <NextProvider>
          <Routes>
            <Route path={HOME} element={<Shell />}>
              <Route index element={<Overview />} />
              <Route path="device/:id" element={<Device />} />
              <Route path="risks/:first?/:code?" element={<Risks />} />
              <Route path="history" element={<History />} />
              <Route path="collect" element={<Collect />} />
              <Route path="backups" element={<Backups />} />
              <Route path="ask" element={<Ask />} />
              <Route path="arch" element={<Arch />} />
              <Route path="holds" element={<Holds />} />
              <Route path="accounts/:tab?" element={<Accounts />} />
              <Route path="*" element={<NotFound />} />
            </Route>
            <Route path="*" element={<Shell />}>
              <Route path="*" element={<NotFound />} />
            </Route>
          </Routes>
        </NextProvider>
      </Moved>
    </BrowserRouter>
  );
}
