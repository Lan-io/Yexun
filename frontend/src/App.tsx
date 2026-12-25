import { Suspense, lazy } from "react";
import type { ReactNode } from "react";
import { BrowserRouter, Link, Navigate, Route, Routes, useLocation } from "react-router";
import { PageGuard } from "./components/PageGuard";
import { Loader } from "./components/ui";
import { oldBasename } from "./lib/entry";
import { loadPage } from "./lib/lazyload";
import { DeckProvider } from "./state";

const Overview = lazy(loadPage(() => import("./pages/Overview")));
const Fleet = lazy(loadPage(() => import("./pages/Fleet")));
const Risks = lazy(loadPage(() => import("./pages/Risks")));
const Timeline = lazy(loadPage(() => import("./pages/Timeline")));
const Operations = lazy(loadPage(() => import("./pages/Operations")));
const Device = lazy(loadPage(() => import("./pages/Device")));
const Architecture = lazy(loadPage(() => import("./pages/Architecture")));
const Backups = lazy(loadPage(() => import("./pages/Backups")));
const Ask = lazy(loadPage(() => import("./pages/Ask")));
const Accounts = lazy(loadPage(() => import("./pages/Accounts")));
const Holds = lazy(loadPage(() => import("./pages/Holds")));
/** /old, or nothing for /wall (LAN-251). The routes and links below are written as they always were. */
const BASENAME = oldBasename(window.location.pathname, import.meta.env.BASE_URL);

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
        返回总览
      </Link>
    </div>
  );
}

function Guarded({ children }: { children: ReactNode }) {
  return (
    <PageGuard at={useLocation().pathname} home={`${BASENAME ?? ""}/deck`}>
      {children}
    </PageGuard>
  );
}

export default function App() {
  return (
    <BrowserRouter basename={BASENAME}>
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
                    <Route path="/deck" element={<Overview />} />
                    <Route path="/deck/fleet" element={<Fleet />} />
                    <Route path="/deck/risks" element={<Risks />} />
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
