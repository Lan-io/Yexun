import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { useLocation, useNavigate, useSearchParams } from "react-router";
import { api, REFRESH_MS, useAutoRefresh, useGateMode, useResource, type Resource } from "../api/client";
import type { Dataset, DayRow, DaysPayload, FleetPayload, PipelinePayload } from "../api/types";
import { accessOf, type Access, type GateMode, type Me } from "../lib/access";
import { parseYmd } from "../lib/calendar";
import { readDataset, writeDataset } from "../lib/dataset";
import { isImmutableHistoricalDate } from "../lib/polling";
import { needsBatch, newestNight, nothingToWaitFor } from "./lib/batch";
import { cockpitLink, isLastNight, nightEnd, nightWord, otherNight, taipeiToday } from "./lib/dates";

interface Next {
  /** The night on screen, or null until the list of days is here. */
  date: string | null;
  /** The newest finished night: with a report, or without one when none will come any more. */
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
  /** That question itself, to say why it failed and to ask again. */
  signInState: Resource<unknown>;
  /** Devices and risks of the night on screen; the menu count and the finder read it on every page. */
  fleet: Resource<FleetPayload>;
  /** Tonight's batch. Never read for a demo dataset, which has none. */
  pipeline: PipelinePayload | null;
  /** The request for it failed: then nothing is known of the batch, which is not the same as no batch. */
  batchError: Error | null;
  retryBatch: () => void;
  /** 「昨夜」 or 「当夜」 for the night on screen. */
  word: "昨夜" | "当夜";
  /** 「昨夜」 or the date of the night on screen. */
  end: string;
  lastNight: boolean;
  /** True when viewing a clearly immutable historical date (skips periodic polling). */
  immutableDate: boolean;
  historyDays: 30 | 90;
  setHistoryDays: (days: 30 | 90) => void;
  setDate: (date: string) => void;
  /** Address inside the cockpit that stays on the night on screen. */
  link: (path: string) => string;
}

const NextContext = createContext<Next | null>(null);

export function NextProvider({ children }: { children: ReactNode }) {
  const daysState = useResource<DaysPayload>(api.days());
  const gateMode = useGateMode();
  const me = useResource<Me>(gateMode === "accounts" ? api.me() : null);
  const known = daysState.data !== null;
  const access = useMemo(() => accessOf(gateMode, known, me.data), [gateMode, known, me.data]);
  const asking = known ? (gateMode === "accounts" ? me : null) : daysState;
  const signIn = asking === null || (known && me.data) ? "done" : asking.error ? "failed" : "loading";
  const [params] = useSearchParams();
  const location = useLocation();
  const navigate = useNavigate();
  const [historyDays, setHistoryDays] = useState<30 | 90>(() => (params.get("days") === "90" ? 90 : 30));

  useEffect(() => {
    if (/\/history$/.test(location.pathname) && params.get("days") === "90") {
      setHistoryDays(90);
    }
  }, [location.pathname, params]);

  const raw = params.get("date");
  const asked = raw && parseYmd(raw) ? raw : null;

  const dataset = useMemo<Dataset>(
    () => daysState.data?.dataset ?? readDataset() ?? { mode: "local", sanitized: false },
    [daysState.data],
  );
  useEffect(() => {
    if (daysState.data?.dataset) writeDataset(daysState.data.dataset);
  }, [daysState.data]);

  const demo = dataset.mode === "demo";
  const batch = useResource<PipelinePayload>(known && !demo ? api.pipeline() : null);
  const newest = demo ? (dataset.last_day ?? daysState.data?.latest ?? taipeiToday()) : taipeiToday();
  const latest = useMemo(() => {
    const days = daysState.data?.days;
    if (!days) return null;
    // Wait for the batch state only when it decides the night; without it the page would jump.
    if (!demo && needsBatch(days, newest) && !batch.data && !batch.error) return null;
    return newestNight(days, newest, demo || nothingToWaitFor(batch.data, newest)) ?? daysState.data?.latest ?? null;
  }, [daysState.data, demo, newest, batch.data, batch.error]);
  const date = asked ?? latest;
  const immutableDate = isImmutableHistoricalDate({ date, newest, latest, asked, demo });
  // LAN-288: pause periodic auto-refresh while staying on an immutable historical date.
  useAutoRefresh(REFRESH_MS, !immutableDate);
  const loaded = useResource<FleetPayload>(date ? api.fleet(date) : null, { poll: !immutableDate });
  // While another night loads, the resource still holds the previous one: never show it under this date.
  const fleet = useMemo(
    () => (loaded.data && loaded.data.date !== date ? { ...loaded, data: null, loading: !loaded.error } : loaded),
    [loaded, date],
  );

  // The newest night carries no date in the address, so a page left open moves on to the next one.
  const setDate = useCallback(
    (day: string) => navigate({ pathname: location.pathname, search: otherNight(location.search, day === latest ? null : day) }),
    [navigate, location.pathname, location.search, latest],
  );
  const link = useCallback((path: string) => cockpitLink(path, asked, latest, historyDays), [asked, latest, historyDays]);
  const value = useMemo<Next>(() => {
    const days = daysState.data?.days ?? [];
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
      signInState: asking ?? me,
      fleet,
      pipeline: batch.data,
      batchError: batch.error,
      retryBatch: batch.retry,
      word: date ? nightWord(date, newest) : "当夜",
      end: date ? nightEnd(date, newest) : "",
      lastNight: date !== null && isLastNight(date, newest),
      immutableDate,
      historyDays,
      setHistoryDays,
      setDate,
      link,
    };
  }, [daysState, dataset, demo, newest, date, latest, gateMode, access, signIn, asking, me, fleet, batch.data, batch.error, batch.retry, immutableDate, historyDays, setDate, link]);

  return <NextContext.Provider value={value}>{children}</NextContext.Provider>;
}

export function useNext(): Next {
  const value = useContext(NextContext);
  if (!value) throw new Error("useNext outside NextProvider");
  return value;
}
