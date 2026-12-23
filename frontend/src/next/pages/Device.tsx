import { useMemo, useState, type ReactNode } from "react";
import { Link, useParams } from "react-router";
import { api, ApiError, useResource } from "../../api/client";
import type { DevicePayload, DeviceTrendPayload, RiskNightsPayload, TimelinePayload } from "../../api/types";
import { facts, lastCollected, lastText, membersOf } from "../lib/device";
import { kindName, vendorName } from "../lib/find";
import { bandsOf, riskBand, type Night } from "../lib/nights";
import { buildOverview, rank, type FleetRow, type Overview } from "../lib/overview";
import { HOME } from "../lib/sections";
import { Empty, Loading, Missing } from "../parts/Notes";
import { useNext } from "../state";
import { Panel } from "./device/Panel";
import { Problems } from "./device/Problems";
import { Sections } from "./device/Sections";
import { Trends } from "./device/Trends";

/** LAN-245: everything the cockpit knows about one device on one night. */
export function Device() {
  const { id = "" } = useParams();
  const { date, fleet, word } = useNext();
  const loaded = useResource<DevicePayload>(date ? api.device(id, date) : null);
  // Sections stay as they were put while walking through the nights, also from device to device.
  const [open, setOpen] = useState<Record<string, boolean>>({});
  const view = useMemo(() => (fleet.data ? buildOverview(fleet.data, word) : null), [fleet.data, word]);
  // The resource still holds the previous device or night while the next one loads.
  const device = loaded.data && loaded.data.card.device_id === id && loaded.data.date === date ? loaded.data : null;

  if (loaded.error) {
    if (loaded.error instanceof ApiError && loaded.error.status === 404) return <Unknown id={id} />;
    return <Missing what="设备数据" error={loaded.error} onRetry={loaded.retry} />;
  }
  if (fleet.error) return <Missing what="设备与风险" error={fleet.error} onRetry={fleet.retry} />;
  if (!device || !view) return <Loading what="设备数据" />;
  return <Page key={`${id} ${device.date}`} device={device} view={view} open={open} onOpen={setOpen} />;
}

function Unknown({ id }: { id: string }) {
  const { link } = useNext();
  return (
    <>
      <Empty>没有编号为 {id} 的设备，或者这一夜还没有纳管它。</Empty>
      <Link className="btn" to={link(HOME)}>
        回到总览
      </Link>
    </>
  );
}

function Page({
  device,
  view,
  open,
  onOpen,
}: {
  device: DevicePayload;
  view: Overview;
  open: Record<string, boolean>;
  onOpen: (next: Record<string, boolean>) => void;
}) {
  const { end, firstDay, link, word } = useNext();
  const { card, date } = device;
  const id = card.device_id;
  const trend = useResource<DeviceTrendPayload>(api.deviceTrend(id, date, 30));
  const timeline = useResource<TimelinePayload>(api.timeline(date, 30));
  const risks = useResource<RiskNightsPayload>(api.deviceRisks(id, date, 30));

  const row = view.rows.find((item) => item.id === id);
  const dates = useMemo(() => timeline.data?.series.map((night) => night.date) ?? [], [timeline.data]);
  const nights = useMemo(
    () => (timeline.data ? (bandsOf(timeline.data, firstDay).find((band) => band.device_id === id)?.nights ?? []) : []),
    [timeline.data, firstDay, id],
  );
  const bands = useMemo(() => {
    const known = risks.data?.end === date && nights.length ? risks.data.risks : [];
    return new Map<string, Night[]>(known.map((risk) => [risk.code, riskBand(risk.nights, nights, risk.code)]));
  }, [risks.data, nights, date]);

  const points = useMemo(() => trend.data?.points ?? [], [trend.data]);
  const last = lastCollected(points, date);
  const failed = card.status === "collect_failed";
  // What a device is does not change overnight, so a failed night may show it with its date.
  const before = useResource<DevicePayload>(failed && !device.identity && last ? api.device(id, last) : null);
  const members = membersOf(device);
  const faults = useMemo(() => portFaults(row), [row]);
  return (
    <div className="device-page">
      <header className="device-head">
        <div>
          <h1>{card.hostname ?? id}</h1>
          <p>
            <span>{[vendorName(card.vendor), card.model].filter(Boolean).join(" ")}</span>
            <span>{kindName(card)}</span>
            {members?.badge && <span>{members.badge}</span>}
            <span className="mono">{card.management_ip}</span>
          </p>
        </div>
        <Neighbours id={id} rows={view.rows} />
      </header>
      <Problems device={device} row={row} view={view} bands={bands} dates={dates} />
      {risks.error && row && row.lines.length > 0 && <Missing what="每条风险的 30 夜" error={risks.error} onRetry={risks.retry} />}
      <Panel device={device} faults={faults.text} last={last} />
      <div className="device-two">
        <section>
          <h2>近 30 夜</h2>
          {timeline.error || trend.error ? (
            <Missing
              what="近 30 夜"
              error={(timeline.error ?? trend.error) as Error}
              onRetry={() => {
                timeline.retry();
                trend.retry();
              }}
            />
          ) : (
            <Trends device={device} nights={nights} points={points} held={row?.group === "held"} end={end} />
          )}
        </section>
        <section>
          <h2>硬件与配置</h2>
          <dl className="facts">
            {facts(device, word, points).map(([name, fact]) => (
              <div key={name}>
                <dt>{name}</dt>
                <dd>
                  {name === "配置备份" ? (
                    <Link to={link(`${HOME}/backups`)} title={fact.more}>
                      {fact.text}
                    </Link>
                  ) : (
                    <Bold on={fact.bad}>{fact.text}</Bold>
                  )}
                  {name !== "配置备份" && fact.more && <span className="quiet">{fact.more}</span>}
                </dd>
              </div>
            ))}
          </dl>
          {failed && trend.data && <p className="quiet device-last">{lastText(last)}</p>}
        </section>
      </div>
      <Sections
        device={device}
        before={before.data}
        members={members}
        levelOf={faults.level}
        open={open}
        onOpen={onOpen}
      />
    </div>
  );
}

const Bold = ({ on, children }: { on?: boolean; children: ReactNode }) => (on ? <b>{children}</b> : <>{children}</>);

/** Ports named by the risks of the night: what is wrong, and how badly. */
function portFaults(row: FleetRow | undefined): { text: Map<string, string>; level: Map<string, string> } {
  const text = new Map<string, string>();
  const level = new Map<string, string>();
  for (const line of row?.lines ?? []) {
    const ports = line.row.ports?.length ? line.row.ports : line.row.port ? [line.row.port] : [];
    for (const port of ports) {
      text.set(port, text.has(port) ? `${text.get(port)}；${line.text}` : line.text);
      if (rank(line.level) < rank(level.get(port))) level.set(port, line.level);
    }
  }
  return { text, level };
}

/** The devices before and after this one, in the order of the overview: the most urgent first. */
function Neighbours({ id, rows }: { id: string; rows: readonly FleetRow[] }) {
  const { link } = useNext();
  const at = rows.findIndex((row) => row.id === id);
  if (at < 0) return null;
  const to = (row: FleetRow | undefined, text: string) =>
    row ? (
      <Link className="btn" to={link(`${HOME}/device/${encodeURIComponent(row.id)}`)} title={row.name}>
        {text}
      </Link>
    ) : (
      <button type="button" className="btn" disabled>
        {text}
      </button>
    );
  return (
    <nav className="device-nav" aria-label="按总览的顺序换一台设备">
      {to(rows[at - 1], "上一台")}
      {to(rows[at + 1], "下一台")}
    </nav>
  );
}
