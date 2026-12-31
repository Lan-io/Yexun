import { useMemo, useRef, useState } from "react";
import { Link, useParams } from "react-router";
import type { FleetPayload } from "../../api/types";
import { matching, NO_FILTER, riskBook, type RiskBook, type RiskFilter } from "../lib/risks";
import { buildOverview } from "../lib/overview";
import { HOME } from "../lib/sections";
import { HoldDialog, type HoldAsk } from "../parts/HoldDialog";
import { Loading, Missing } from "../parts/Notes";
import { useEdgeLight } from "../parts/useEdgeLight";
import { useNext } from "../state";
import { Alarms } from "./risks/Alarms";
import { Changes } from "./risks/Changes";
import { Absent, Detail } from "./risks/Detail";
import { RiskList } from "./risks/RiskList";
import { Unparsed } from "./risks/Unparsed";

type Tab = "" | "change" | "alarms" | "parse";
const TABS: [Tab, string][] = [
  ["", "风险条目"],
  ["change", "较前日变化"],
  ["alarms", "告警原文"],
  ["parse", "解析提示"],
];

/** LAN-246: every risk of the night, each with an address of its own. */
export function Risks() {
  const { first = "", code } = useParams();
  const { fleet } = useNext();
  // Kept here, so that it outlives the change to another night or tab.
  const [filter, setFilter] = useState<RiskFilter>(NO_FILTER);
  const book = useMemo(() => (fleet.data ? riskBook(fleet.data) : null), [fleet.data]);
  const tab = code ? "" : (TABS.find(([key]) => key === first)?.[0] ?? "");
  const page = useRef<HTMLDivElement>(null);
  useEdgeLight(page, book !== null && !fleet.error);
  if (fleet.error) return <Missing what="设备与风险" error={fleet.error} onRetry={fleet.retry} />;
  if (!fleet.data || !book) return <Loading what="设备与风险" />;
  return (
    <div className="board risks-page" ref={page}>
      <Tabs tab={tab} book={book} fleet={fleet.data} />
      <Body tab={tab} at={code ? `${first}/${code}` : null} book={book} fleet={fleet.data} filter={filter} onFilter={setFilter} />
    </div>
  );
}

function Tabs({ tab, book, fleet }: { tab: Tab; book: RiskBook; fleet: FleetPayload }) {
  const { link } = useNext();
  const { analysis } = fleet;
  const count: Record<Tab, number | undefined> = {
    "": book.total,
    // New and recovered only; what goes on is no change.
    change: book.comparable ? book.items.filter((item) => item.line === null || item.line.fresh).length : undefined,
    alarms: analysis?.alarm_lines?.length ?? 0,
    parse: analysis?.parse_warnings?.length ?? 0,
  };
  return (
    <nav className="tabs" aria-label="风险">
      {TABS.map(([key, name]) => (
        <Link key={key} to={link(`${HOME}/risks${key && `/${key}`}`)} aria-current={key === tab ? "page" : undefined}>
          {name}
          <span>{(book.hasReport ? count[key] : undefined) ?? "—"}</span>
        </Link>
      ))}
    </nav>
  );
}

function Body({
  tab,
  at,
  book,
  fleet,
  filter,
  onFilter,
}: {
  tab: Tab;
  at: string | null;
  book: RiskBook;
  fleet: FleetPayload;
  filter: RiskFilter;
  onFilter: (next: RiskFilter) => void;
}) {
  const { access, date, latest, word } = useNext();
  const [ask, setAsk] = useState<HoldAsk | null>(null);
  const shown = useMemo(() => matching(book.items, filter), [book, filter]);
  const view = useMemo(() => buildOverview(fleet, word), [fleet, word]);
  if (!book.hasReport) return <p className="pane risk-note">{word}简报未生成，暂无风险条目。</p>;
  if (tab === "change") return <Changes book={book} />;
  if (tab === "alarms") return <Alarms rows={fleet.analysis?.alarm_lines ?? []} fleet={fleet} />;
  if (tab === "parse") return <Unparsed rows={fleet.analysis?.parse_warnings ?? []} fleet={fleet} />;
  if (!at && book.items.length === 0) return <p className="pane risk-note">{word}无风险条目。</p>;
  // A wide window shows the first of the list beside it. A phone shows the list until one is chosen.
  const item = at ? book.items.find((risk) => risk.id === at) : (shown[0] ?? book.items[0]);
  return (
    <div className="risks" data-chosen={at ? "" : undefined}>
      <RiskList book={book} shown={shown} current={item?.id ?? null} chosen={at !== null} filter={filter} onFilter={onFilter} />
      {item ? (
        // A hold starts today, so it can only be set on the newest night.
        <Detail key={`${item.id} ${date}`} item={item} view={view} landed={at !== null} onHold={access.admin && date === latest ? setAsk : null} />
      ) : (
        <Absent key={`${at} ${date}`} at={at ?? ""} fleet={fleet} lost={book.unconfirmed.find((risk) => risk.id === at)} />
      )}
      {ask && <HoldDialog ask={ask} onClose={() => setAsk(null)} />}
    </div>
  );
}
