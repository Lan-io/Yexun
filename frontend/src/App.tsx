import { Suspense, lazy, useLayoutEffect } from "react";
import type { ReactNode } from "react";
import { BrowserRouter, Link, Navigate, Route, Routes, useLocation } from "react-router";
import { PageGuard } from "./components/PageGuard";
import { Loader } from "./components/ui";
import { ROUTER_BASENAME } from "./api/client";
import { loadPage } from "./lib/lazyload";
import { DeckProvider } from "./state";

const Today = lazy(loadPage(() => import("./pages/Today")));
const Fleet = lazy(loadPage(() => import("./pages/Fleet")));
const Timeline = lazy(loadPage(() => import("./pages/Timeline")));
const Operations = lazy(loadPage(() => import("./pages/Operations")));
const Device = lazy(loadPage(() => import("./pages/Device")));
const Architecture = lazy(loadPage(() => import("./pages/Architecture")));
const Backups = lazy(loadPage(() => import("./pages/Backups")));
const Ask = lazy(loadPage(() => import("./pages/Ask")));
const Accounts = lazy(loadPage(() => import("./pages/Accounts")));
const Holds = lazy(loadPage(() => import("./pages/Holds")));
const Wall = lazy(loadPage(() => import("./wall/Wall")));

function RedirectToDeck() {
  const location = useLocation();
  return <Navigate to={{ pathname: "/deck", search: location.search }} replace />;
}

function NotFound() {
  return (
    <div className="loader">
      <span className="label">404 · ROUTE NOT FOUND</span>
      <Link to="/deck" className="btn">
        回到今日
      </Link>
    </div>
  );
}

function Guarded({ children }: { children: ReactNode }) {
  const { pathname } = useLocation();
  // The wall keeps its own dark palette until it is redone; every other page follows the theme.
  const wall = pathname === "/wall" || pathname === "/wall/";
  useLayoutEffect(() => {
    if (wall) document.documentElement.dataset.ui = "wall";
    else delete document.documentElement.dataset.ui;
  }, [wall]);
  return (
    <PageGuard at={pathname} home={`${ROUTER_BASENAME ?? ""}/deck`.replace("//", "/")}>
      {children}
    </PageGuard>
  );
}

export default function App() {
  return (
    <BrowserRouter basename={ROUTER_BASENAME}>
      <Guarded>
        <DeckProvider>
          <Routes>
            <Route
              path="/wall"
              element={
                <Suspense fallback={<div style={{ position: "fixed", inset: 0, background: "var(--bg-sunk)" }} />}>
                  <Wall />
                </Suspense>
              }
            />
            <Route
              path="*"
              element={
                <Suspense fallback={<Loader text="加载模块" />}>
                  <Routes>
                    <Route path="/" element={<RedirectToDeck />} />
                    <Route path="/home" element={<RedirectToDeck />} />
                    <Route path="/deck" element={<Today />} />
                    <Route path="/deck/fleet" element={<Fleet />} />
                    <Route path="/deck/risks" element={<RedirectToDeck />} />
                    <Route path="/deck/timeline" element={<Timeline />} />
                    <Route path="/deck/ops" element={<Operations />} />
                    <Route path="/deck/device/:id" element={<Device />} />
                    <Route path="/deck/backups" element={<Backups />} />
                    <Route path="/deck/arch" element={<Architecture />} />
                    <Route path="/deck/ask" element={<Ask />} />
                    <Route path="/deck/accounts" element={<Accounts />} />
                    <Route path="/deck/holds" element={<Holds />} />
                    <Route path="*" element={<NotFound />} />
                  </Routes>
                </Suspense>
              }
            />
          </Routes>
        </DeckProvider>
      </Guarded>
    </BrowserRouter>
  );
}
