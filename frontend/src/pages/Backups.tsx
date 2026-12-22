import { useCallback, useMemo } from "react";
import type { CSSProperties } from "react";
import { useSearchParams } from "react-router";
import { api, useResource } from "../api/client";
import type { BackupsPayload } from "../api/types";
import { Baseline } from "../components/config/Baseline";
import { BackupPanel, MonthPanel } from "../components/config/ConfigPanels";
import { VersionLines } from "../components/config/VersionLines";
import { DatePicker } from "../components/DatePicker";
import { Load } from "../components/Load";
import { NightStrip } from "../components/NightStrip";
import { Seg } from "../components/Seg";
import { Sheet, useNarrow } from "../components/Sheet";
import { Shell } from "../components/Shell";
import { Sky } from "../components/Sky";
import { formatDiffParam, parseDiffParam, parseMonthParam } from "../lib/backups";
import { configNights } from "../lib/months";
import { useDeck } from "../state";

export default function Backups() {
  const { date } = useDeck();
  const [params] = useSearchParams();
  const month = parseMonthParam(params.get("month")) ?? date.slice(0, 7);
  const res = useResource<BackupsPayload>(api.backups(month));
  // LAN-172: the previous month stays in ``res`` while the next one loads; never draw it under this month's name.
  const data = res.data && res.data.month === month ? res.data : null;
  return (
    <Shell crumbs={[{ label: "配置备份" }]}>
      <Load res={{ ...res, data }} what="配置备份">
        {(d) => <Body data={d} />}
      </Load>
    </Shell>
  );
}

function Body({ data }: { data: BackupsPayload }) {
  const deck = useDeck();
  const [params, setParams] = useSearchParams();
  const narrow = useNarrow();
  const { month, dates, today } = data;
  const patch = useCallback(
    (change: Record<string, string | null>) =>
      setParams(
        (prev) => {
          const next = new URLSearchParams(prev);
          for (const [k, v] of Object.entries(change)) {
            if (v === null) next.delete(k);
            else next.set(k, v);
          }
          return next;
        },
        { replace: true },
      ),
    [setParams],
  );
  const changedOnly = params.get("changed") === "1";
  const sel = parseDiffParam(params.get("diff"));
  const night = dates.includes(params.get("night") ?? "") ? params.get("night") : null;
  const demo = data.dataset.mode === "demo";
  const nights = useMemo(() => configNights(dates, data.devices, today), [dates, data.devices, today]);
  const devices = useMemo(() => (changedOnly ? data.devices.filter((d) => d.month_changes > 0) : data.devices), [data.devices, changedOnly]);
  const device = sel ? (data.devices.find((d) => d.device_id === sel.deviceId) ?? null) : null;
  const open = (deviceId: string, date: string) => patch({ diff: formatDiffParam({ deviceId, date }) });
  const list = <MonthPanel nights={nights} picked={night} onPick={open} />;
  const detail = sel && (
    <BackupPanel
      key={formatDiffParam(sel)}
      sel={sel}
      device={device}
      cell={device?.days.find((c) => c.date === sel.date) ?? null}
      today={today}
      files={deck.access.canDownload && !demo}
      onClose={() => patch({ diff: null })}
      to={(id) => deck.link(`/deck/device/${id}`)}
    />
  );
  const s = data.summary;
  const cols = data.devices.length > 26 ? 3 : 2;
  const cell = Math.min(8, Math.floor(104 / Math.max(1, Math.ceil(data.devices.length / cols))));

  return (
    <div className="yx-today">
      <div className="yx-left">
        <Sky title={`配置备份，${month}，${s.changed_devices} 台设备改过配置`}>
          <NightStrip
            className="yx-towers"
            label="每夜改过配置的设备"
            current={night ?? ""}
            onNight={(d) => patch({ night: d, diff: null })}
            nights={nights.map((n) => ({
              date: n.date,
              off: n.ahead || n.empty,
              say: n.ahead ? "还没到" : n.empty ? "没有采集" : `${n.changed.length} 台改过配置${n.missing.length ? `，${n.missing.length} 台没有备份` : ""}`,
              // The same window is the same device in every tower; it is lit on the night it changed.
              mark: (
                <span className="yx-tower" style={{ "--cols": cols, "--cell": `${cell}px` } as CSSProperties} data-ahead={n.ahead || undefined} data-empty={n.empty || undefined}>
                  {n.missing.length > 0 && (
                    <span className="yx-star" data-s="P1" data-dark>
                      <i />
                    </span>
                  )}
                  {!n.ahead && !n.empty && data.devices.map((d) => <i key={d.device_id} data-k={d.days.find((c) => c.date === n.date)?.status} />)}
                </span>
              ),
            }))}
          />
        </Sky>
        <div className="yx-span yx-month">
          <DatePicker
            mode="month"
            value={month}
            onChange={(next) => patch({ month: next, night: null, diff: null })}
            days={deck.days}
            latest={deck.latest}
            loading={deck.daysLoading}
            ariaLabel={`选择月份 ${month}`}
          />
          <p>
            {s.changed_events > 0 && `${s.changed_devices} 台改了 ${s.changed_events} 次`}
            {s.missing_events > 0 && <b>缺 {s.missing_events} 份备份</b>}
          </p>
          <div className="yx-filter yx-filter-in">
            {night && (
              <button type="button" onClick={() => patch({ night: null })}>
                看全月改动
              </button>
            )}
          </div>
          <Seg
            label="看哪些设备"
            options={[
              { key: "", label: "全部" },
              { key: "1", label: "改过的" },
            ]}
            value={changedOnly ? "1" : ""}
            onChange={(v) => patch({ changed: v || null })}
          />
        </div>
        {devices.length ? (
          <VersionLines
            dates={dates}
            today={today}
            current={night ?? sel?.date ?? today}
            devices={devices}
            selected={sel ? formatDiffParam(sel) : null}
            onSelect={open}
            to={(id) => deck.link(`/deck/device/${id}`)}
          />
        ) : (
          <p className="yx-none">{changedOnly ? "这个月没有设备改过配置。" : "设备清单是空的。"}</p>
        )}
        <p className="yx-legend yx-lines-key">
          <span>
            <i data-k="unchanged" />
            没有改动
          </span>
          <span>
            <i data-k="changed" />
            改了
          </span>
          <span>
            <i data-k="changed" data-weak />
            大小变了，当天没有分析
          </span>
          <span>
            <i data-k="missing" />
            采了但没有备份
          </span>
          <span>空白是没有采集</span>
        </p>
        <Baseline date={deck.date} />
      </div>
      <aside className="yx-side" aria-label={detail && !narrow ? "一份备份" : "本月改动"}>
        {narrow ? list : (detail ?? list)}
      </aside>
      {narrow && detail && (
        <Sheet label="一份备份" onClose={() => patch({ diff: null })}>
          {detail}
        </Sheet>
      )}
    </div>
  );
}
