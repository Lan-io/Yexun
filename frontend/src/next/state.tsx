import { createContext, useCallback, useContext, useEffect, useMemo, type ReactNode } from "react";
import { useLocation, useNavigate, useSearchParams } from "react-router";
import { api, useAutoRefresh, useGateMode, useResource, type Resource } from "../api/client";
import type { Dataset, DayRow, DaysPayload, FleetPayload } from "../api/types";
import { accessOf, type Access, type GateMode, type Me } from "../lib/access";
import { parseYmd } from "../lib/calendar";
import { readDataset, writeDataset } from "../lib/dataset";
import { isLastNight, nightEnd, nightWord, taipeiToday } from "./lib/dates";

interface Next {
  /** The night on screen, or null until the list of days is here. */
  date: string | null;
  /** The newest night with a report. */
  latest: string | null;
  /** Today in Taipei; the last day of a demo dataset. */
  newest: string;
  /** First day with data. */
  firstDay: string | null;
  days: DayRow[];
  dayRow: DayRow | undefined;
  daysState: Resource<DaysPayload>;
  dataset: Dataset;
  demo: boolean;
  gateMode: GateMode;
  access: Access;
  /** How far the question who is signed in has got. */
  signIn: "loading" | "failed" | "done";
  /** Devices and risks of the night on screen; the menu count and the finder read it on every page. */
  fleet: Resource<FleetPayload>;
  /** 「昨夜」 or 「当夜」 for the night on screen. */
  word: "昨夜" | "当夜";
  /** 「昨夜」 or the date of the night on screen. */
  end: string;
  lastNight: boolean;
  setDate: (date: string) => void;
  /** Address inside /next that stays on the night on screen. */
  link: (path: string) => string;
  /** The same night in the current cockpit under /deck. A full page load, so for `<a href>`. */
  currentLink: (path: string) => string;
}

const NextContext = createContext<Next | null>(null);

export function NextProvider({ children }: { children: ReactNode }) {
  const daysState = useResource<DaysPayload>(api.days());
  useAutoRefresh();
  const gateMode = useGateMode();
  const me = useResource<Me>(gateMode === "accounts" ? api.me() : null);
  const known = daysState.data !== null;
  const access = useMemo(() => accessOf(gateMode, known, me.data), [gateMode, known, me.data]);
  const asking = known ? (gateMode === "accounts" ? me : null) : daysState;
  const signIn = asking === null || (known && me.data) ? "done" : asking.error ? "failed" : "loading";
  const [params] = useSearchParams();
  const location = useLocation();
  const navigate = useNavigate();

  const raw = params.get("date");
  const asked = raw && parseYmd(raw) ? raw : null;
  const latest = daysState.data?.latest ?? null;
  const date = asked ?? latest;
  const fleet = useResource<FleetPayload>(date ? api.fleet(date) : null);

  const dataset = useMemo<Dataset>(
    () => daysState.data?.dataset ?? readDataset() ?? { mode: "local", sanitized: false },
    [daysState.data],
  );
  useEffect(() => {
    if (daysState.data?.dataset) writeDataset(daysState.data.dataset);
  }, [daysState.data]);

  // The newest night carries no date in the address, so a page left open moves on to the next one.
  const search = useCallback((day: string | null) => (day && day !== latest ? `?date=${day}` : ""), [latest]);
  const setDate = useCallback(
    (day: string) => navigate({ pathname: location.pathname, search: search(day) }),
    [navigate, location.pathname, search],
  );
  const link = useCallback((path: string) => `${path}${asked ? search(asked) : ""}`, [asked, search]);
  const currentLink = useCallback(
    (path: string) => `${import.meta.env.BASE_URL.replace(/\/$/, "")}${path}${date ? `?date=${date}` : ""}`,
    [date],
  );

  const value = useMemo<Next>(() => {
    const days = daysState.data?.days ?? [];
    const demo = dataset.mode === "demo";
    const newest = demo ? (dataset.last_day ?? latest ?? taipeiToday()) : taipeiToday();
    const withData = days.filter((day) => day.data_present || day.has_analysis).map((day) => day.date);
    return {
      date,
      latest,
      newest,
      firstDay: withData.length ? withData.reduce((a, b) => (a < b ? a : b)) : null,
      days,
      dayRow: days.find((day) => day.date === date),
      daysState,
      dataset,
      demo,
      gateMode,
      access,
      signIn,
      fleet,
      word: date ? nightWord(date, newest) : "当夜",
      end: date ? nightEnd(date, newest) : "",
      lastNight: date !== null && isLastNight(date, newest),
      setDate,
      link,
      currentLink,
    };
  }, [daysState, dataset, date, latest, gateMode, access, signIn, fleet, setDate, link, currentLink]);

  return <NextContext.Provider value={value}>{children}</NextContext.Provider>;
}

export function useNext(): Next {
  const value = useContext(NextContext);
  if (!value) throw new Error("useNext outside NextProvider");
  return value;
}
