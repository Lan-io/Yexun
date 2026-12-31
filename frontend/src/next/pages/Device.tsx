import { useEffect, useMemo, useRef, useState } from "react";
import { Link, useParams } from "react-router";
import { api, ApiError, useResource } from "../../api/client";
import type { DevicePayload, DeviceTrendPayload, RiskNightsPayload, TimelinePayload } from "../../api/types";
import { isHot } from "../lib/board";
import { gapsOf, lastCollected, membersOf, portFaults } from "../lib/device";
import { kindName, vendorName } from "../lib/find";
import { bandsOf, riskBand, type Night } from "../lib/nights";
import { buildOverview, type FleetRow, type Overview } from "../lib/overview";
import { showFocus } from "../lib/keys";
import { HOME } from "../lib/sections";
import { Empty, Loading, Missing } from "../parts/Notes";
import { DeviceInsightsPanel } from "../parts/InsightsPanel";
import { useEdgeLight } from "../parts/useEdgeLight";
import type { NightPick } from "../parts/useNightPick";
import { useNext } from "../state";
import { Hardware } from "./device/Hardware";
import { Problems } from "./device/Problems";
import { Alarms, Sections } from "./device/Sections";
import { Stage } from "./device/Stage";
import { MoreTiles, Tiles } from "./device/Tiles";

/** LAN-245: everything the cockpit knows about one device on one night. */
export function Device() {
  const { id = "" } = useParams();
  const { date, fleet, immutableDate, word } = useNext();
  const loaded = useResource<DevicePayload>(date ? api.device(id, date) : null, { poll: !immutableDate });
  // The drawer stays as it was put while walking through the nights, also from device to device.
  const [open, setOpen] = useState<string | null>(null);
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

const AXIS: Night[] = [];

function Page({ device, view, open, onOpen }: { device: DevicePayload; view: Overview; open: string | null; onOpen: (next: string) => void }) {
  const { end, firstDay, immutableDate, setDate, word } = useNext();
  const { card, date } = device;
  const id = card.device_id;
  const poll = { poll: !immutableDate };
  const trend = useResource<DeviceTrendPayload>(api.deviceTrend(id, date, 30), poll);
  const timeline = useResource<TimelinePayload>(api.timeline(date, 30), poll);
  const risks = useResource<RiskNightsPayload>(api.deviceRisks(id, date, 30), poll);

  const row = view.rows.find((item) => item.id === id);
  const lines = row?.lines ?? [];
  const dates = useMemo(() => timeline.data?.series.map((night) => night.date) ?? [], [timeline.data]);
  const nights = useMemo(
    () => (timeline.data ? (bandsOf(timeline.data, firstDay).find((band) => band.device_id === id)?.nights ?? AXIS) : AXIS),
    [timeline.data, firstDay, id],
  );
  const bands = useMemo(() => {
    const known = risks.data?.end === date && nights.length ? risks.data.risks : [];
    return new Map<string, Night[]>(known.map((risk) => [risk.code, riskBand(risk.nights, nights, risk.code)]));
  }, [risks.data, nights, date]);

  const points = useMemo(() => trend.data?.points ?? [], [trend.data]);
  const last = lastCollected(points, date);
  // Nothing at all from the device: its shape and identity do not change overnight, so the last night shows them with its date.
  const gaps = gapsOf(device);
  const ghost = gaps.ports && gaps.parts;
  const before = useResource<DevicePayload>((ghost || !device.identity) && last ? api.device(id, last) : null, { poll: false });
  const members = membersOf(device);
  const faults = useMemo(() => portFaults(row), [row]);

  const [key, setKey] = useState("");
  const active = (lines.find((line) => line.key === key) ?? lines[0])?.key;
  const hot = useMemo(() => {
    const codes = (row?.lines ?? []).filter(isHot).map((line) => line.row.code ?? "");
    return new Set([codes.some((code) => /^cpu_/.test(code)) && "CPU", codes.some((code) => /^mem/.test(code)) && "内存", codes.some((code) => /^temp/.test(code)) && "最高温度"].filter((name) => name !== false));
  }, [row]);

  const [at, setAt] = useState<number | null>(null);
  const pick = useMemo<NightPick>(
    () => ({
      at: at !== null && at < points.length ? at : null,
      count: Math.max(1, points.length),
      onPoint: setAt,
      onOpen: (i) => {
        if (i !== points.length - 1 && points[i] && nights[i] !== "absent") setDate(points[i].date);
      },
    }),
    [at, points, nights, setDate],
  );
  const page = useRef<HTMLDivElement>(null);
  const title = useRef<HTMLHeadingElement>(null);
  useEdgeLight(page);
  useEffect(() => {
    if (document.activeElement === document.body) showFocus(title.current);
  }, []);
  const lost = (timeline.error ?? trend.error) as Error | null;
  const name = card.hostname ?? id;
  return (
    <div className="board device-page" ref={page}>
      <Stage
        head={
          <header>
            <div>
              <h1 ref={title} tabIndex={-1}>
                {name} <span>({card.management_ip ?? "—"})</span>
              </h1>
              <p>{[[vendorName(card.vendor), card.model].filter(Boolean).join(" "), kindName(card), members?.badge].filter(Boolean).join("，")}</p>
            </div>
            <Neighbours id={id} rows={view.rows} />
          </header>
        }
        device={device}
        name={name}
        lines={lines}
        faults={faults.text}
        ghost={ghost}
        before={{
          day: last,
          data: before.data,
          loading: trend.loading || before.loading,
          error: before.error,
          retry: before.retry,
          unknown: trend.error !== null,
        }}
        word={word}
        active={active}
        onPick={setKey}
      />
      <div className="device-side">
        <Problems device={device} row={row} view={view} bands={bands} dates={dates} active={active} onPick={setKey} error={risks.error} onRetry={risks.retry} />
        <Hardware device={device} lines={lines} points={points} ghost={ghost} />
      </div>
      {lost && (
        <section className="pane device-lost">
          <Missing
            what={trend.error && timeline.error ? "近 30 夜" : trend.error ? "近 30 夜的数字" : "近 30 夜的风险"}
            error={lost}
            onRetry={() => {
              timeline.retry();
              trend.retry();
            }}
          />
        </section>
      )}
      <Tiles device={device} nights={nights} points={points} lost={{ curves: trend.error !== null, nights: timeline.error !== null }} held={row?.group === "held"} end={end} hot={hot} pick={pick} />
      <DeviceInsightsPanel
        deviceId={id}
        insights={trend.data?.end === date && trend.data.device_id === id ? trend.data.insights : null}
        loading={trend.loading}
        error={trend.error}
        onRetry={trend.retry}
      />
      <Alarms device={device} />
      <Sections device={device} before={before.data} members={members} levelOf={faults.level} more={<MoreTiles points={points} pick={pick} />} open={open} onOpen={onOpen} />
    </div>
  );
}

/** The devices before and after this one, in the order of the overview: the most urgent first. */
function Neighbours({ id, rows }: { id: string; rows: readonly FleetRow[] }) {
  const { link } = useNext();
  const at = rows.findIndex((row) => row.id === id);
  if (at < 0) return null;
  const to = (row: FleetRow | undefined, text: string) =>
    row ? (
      <Link className="btn small" to={link(`${HOME}/device/${encodeURIComponent(row.id)}`)} title={row.name}>
        {text}
      </Link>
    ) : (
      <button type="button" className="btn small" disabled>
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
