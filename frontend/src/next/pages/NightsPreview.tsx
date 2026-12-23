import { useMemo } from "react";
import { Link } from "react-router";
import { api, useResource } from "../../api/client";
import type { TimelinePayload } from "../../api/types";
import { bandsOf, NIGHT_TEXT, type DeviceBand, type Night } from "../lib/nights";
import { HOME } from "../lib/sections";
import { Loading, Missing } from "../parts/Notes";
import { Nights, NightsAxis, NightsLegend } from "../parts/Nights";
import { Severity } from "../parts/Severity";
import { Table, type Column } from "../parts/Table";
import { useNext } from "../state";

const LEVEL: Partial<Record<Night, string>> = { p0: "P0", p1: "P1", p2: "P2", p3: "P3" };

/**
 * LAN-243 stand-in for the overview: every device with its 30 nights, so the frame, the band and the
 * table can be checked on real data. LAN-244 puts the overview here.
 */
export function NightsPreview() {
  const { date, end, firstDay, fleet, link } = useNext();
  const timeline = useResource<TimelinePayload>(date ? api.timeline(date, 30) : null);
  const bands = useMemo(() => (timeline.data ? bandsOf(timeline.data, firstDay) : []), [timeline.data, firstDay]);
  const address = useMemo(
    () => new Map(fleet.data?.devices.map((device) => [device.device_id, device.management_ip])),
    [fleet.data],
  );

  if (timeline.error) return <Missing what="近 30 夜" error={timeline.error} onRetry={timeline.retry} />;
  if (!timeline.data) return <Loading what="近 30 夜" />;

  const dates = timeline.data.series.map((night) => night.date);
  const columns: Column<DeviceBand>[] = [
    {
      key: "device",
      head: "设备",
      cell: (row) => (
        <Link className="device-name" to={link(`${HOME}/device/${encodeURIComponent(row.device_id)}`)}>
          <b>{row.hostname}</b>
          <span>{address.get(row.device_id)}</span>
        </Link>
      ),
    },
    {
      key: "nights",
      head: <NightsAxis dates={dates} end={end} />,
      fit: true,
      cell: (row) => <Nights nights={row.nights} dates={dates} end={end} />,
    },
    {
      key: "last",
      head: "状态",
      label: "状态",
      right: true,
      cell: (row) => <LastNight night={row.nights[row.nights.length - 1]} />,
    },
  ];
  return (
    <>
      <header className="page-head">
        <h1>设备近 30 夜</h1>
        <p>总览还没有做好，这里先列出每台设备的 30 夜。</p>
      </header>
      <Table caption="每台设备近 30 夜的状态" columns={columns} rows={bands} rowKey={(row) => row.device_id} />
      <NightsLegend />
    </>
  );
}

function LastNight({ night }: { night: Night }) {
  const level = LEVEL[night];
  if (level) return <Severity level={level} />;
  return <span className={night === "ok" ? "quiet" : undefined}>{NIGHT_TEXT[night]}</span>;
}
