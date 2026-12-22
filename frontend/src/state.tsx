import { ReactNode, createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import { useLocation, useNavigate, useSearchParams } from "react-router";
import { ApiError, api, useAutoRefresh, useGateMode, useResource } from "./api/client";
import type { Dataset, DayRow, DaysPayload } from "./api/types";
import { Failed } from "./components/Load";
import { accessOf, type Access, type Me } from "./lib/access";

interface Deck {
  date: string;
  latest: string | null;
  dataset: Dataset;
  days: DayRow[];
  daysLoading: boolean;
  daysError: ApiError | Error | null;
  retryDays: () => void;
  hasValidDateParam: boolean;
  dateReady: boolean;
  dayRow: DayRow | undefined;
  setDate: (date: string) => void;
  link: (path: string, date?: string) => string;
  paletteOpen: boolean;
  setPaletteOpen: (open: boolean) => void;
  /** The 问答 drawer stays open from page to page. */
  askOpen: boolean;
  setAskOpen: (open: boolean) => void;
  gated: boolean;
  /** LAN-217: who is signed in and what the page may offer. The server enforces it. */
  access: Access;
}

const DeckContext = createContext<Deck | null>(null);

// LAN-172: the dataset mode only arrives with /api/days. If that request fails, keep
// the last mode this origin reported instead of falling back to "local", so the
// demo badge does not disappear. Same origin always serves the same data root.
const DATASET_KEY = "aion.dataset";

function readDataset(): Dataset | null {
  try {
    const raw = window.localStorage.getItem(DATASET_KEY);
    const parsed: unknown = raw ? JSON.parse(raw) : null;
    if (parsed && typeof parsed === "object" && "mode" in parsed && typeof (parsed as Dataset).mode === "string") {
      return parsed as Dataset;
    }
  } catch {
    // ignore storage errors
  }
  return null;
}

function writeDataset(dataset: Dataset): void {
  try {
    window.localStorage.setItem(DATASET_KEY, JSON.stringify(dataset));
  } catch {
    // ignore storage errors
  }
}

function localToday(): string {
  const d = new Date();
  const p = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}`;
}

export function DeckProvider({ children }: { children: ReactNode }) {
  const days = useResource<DaysPayload>(api.days());
  useAutoRefresh();
  const gateMode = useGateMode();
  const gated = gateMode !== "";
  const me = useResource<Me>(gateMode === "accounts" ? api.me() : null);
  const known = days.data !== null;
  const access = useMemo(() => accessOf(gateMode, known, me.data), [gateMode, known, me.data]);
  const [params] = useSearchParams();
  const location = useLocation();
  const navigate = useNavigate();
  const [paletteOpen, setPaletteOpen] = useState(false);
  const [askOpen, setAskOpen] = useState(false);

  const rawParam = params.get("date");
  const validParam = rawParam && /^\d{4}-\d{2}-\d{2}$/.test(rawParam) ? rawParam : null;
  const hasValidDateParam = validParam !== null;
  const dateReady = hasValidDateParam || (!days.loading && !days.error);
  const latest = days.data?.latest ?? null;
  const date = validParam ?? latest ?? localToday();

  const setDate = useCallback(
    (next: string) => {
      const nextParams = new URLSearchParams(location.search);
      nextParams.set("date", next);
      navigate({ pathname: location.pathname, search: `?${nextParams.toString()}` });
    },
    [navigate, location.pathname, location.search],
  );

  useEffect(() => {
    if (days.data?.dataset) writeDataset(days.data.dataset);
  }, [days.data]);

  const link = useCallback((path: string, d?: string) => `${path}?date=${d ?? date}`, [date]);

  const value = useMemo<Deck>(
    () => ({
      date,
      latest,
      dataset: days.data?.dataset ?? readDataset() ?? { mode: "local", sanitized: false },
      days: days.data?.days ?? [],
      daysLoading: days.loading,
      daysError: days.error,
      retryDays: days.retry,
      hasValidDateParam,
      dateReady,
      dayRow: days.data?.days.find((d) => d.date === date),
      setDate,
      link,
      paletteOpen,
      setPaletteOpen,
      askOpen,
      setAskOpen,
      gated,
      access,
    }),
    [date, latest, days.data, days.loading, days.error, days.retry, hasValidDateParam, dateReady, setDate, link, paletteOpen, askOpen, gated, access],
  );

  const isWallRoute = location.pathname === "/wall" || location.pathname === "/wall/";
  let content = children;
  if (!isWallRoute && !validParam && days.loading) {
    content = (
      <div className="yx-boot">
        <p className="yx-quiet yx-wait" role="status">
          正在读取巡检日期
        </p>
      </div>
    );
  } else if (!isWallRoute && !validParam && days.error && !days.data) {
    content = (
      <div className="yx-boot">
        <Failed what="巡检日期" error={days.error} retry={days.retry} />
      </div>
    );
  }

  return <DeckContext.Provider value={value}>{content}</DeckContext.Provider>;
}

/** The nights that have a report; undefined while the list of nights is on its way. */
export function useJudged(): ReadonlySet<string> | undefined {
  const { days } = useDeck();
  return useMemo(() => (days.length ? new Set(days.filter((d) => d.has_analysis).map((d) => d.date)) : undefined), [days]);
}

export function useDeck(): Deck {
  const ctx = useContext(DeckContext);
  if (!ctx) throw new Error("useDeck outside DeckProvider");
  return ctx;
}
