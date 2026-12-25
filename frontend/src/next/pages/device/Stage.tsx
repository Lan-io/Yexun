import { useMemo, type ReactNode } from "react";
import type { DevicePayload } from "../../../api/types";
import { frontOf, hotPortsOf, portCounts } from "../../lib/chassis";
import { monthDay } from "../../lib/dates";
import { gapsOf, lastText, noFront, panelNote, portsCut } from "../../lib/device";
import type { RiskLine } from "../../lib/overview";
import { buildPanel, PORT_TEXT, type Panel } from "../../lib/panel";
import { Chassis } from "../../parts/Chassis";
import { Missing } from "../../parts/Notes";

export interface Before {
  /** The last night with data, and what it holds; only looked up when this night has none. */
  day: string | null;
  data: DevicePayload | null;
  loading: boolean;
  error: Error | null;
  retry: () => void;
  /** The 30 nights could not be read, so nobody knows whether there is such a night. */
  unknown: boolean;
}

/** The device itself: its front with the faults of the night on it, and what is plugged in. */
export function Stage({
  head,
  device,
  name,
  lines,
  faults,
  ghost,
  before,
  word,
  active,
  onPick,
}: {
  head: ReactNode;
  device: DevicePayload;
  name: string;
  lines: readonly RiskLine[];
  faults: ReadonlyMap<string, string>;
  /** Nothing was collected from the device this night: only an outline. */
  ghost: boolean;
  before: Before;
  word: string;
  active: string | undefined;
  onPick: (key: string) => void;
}) {
  const shown = ghost ? before.data : device;
  const panel = useMemo(() => {
    if (!shown || portsCut(shown)) return null;
    const built = buildPanel(shown, ghost ? new Map() : faults);
    return frontOf(built).length ? built : null;
  }, [shown, ghost, faults]);
  const cut = portsCut(device);
  const gap = ghost || !panel ? "" : panelNote(device, word, before.day);
  const why = ghost
    ? before.unknown
      ? "近 30 夜未取到，没有可参照的面板。"
      : `没有可参照的面板。${lastText(before.day)}。`
    : cut
      ? `这一夜只存了 ${cut.kept}/${cut.total} 个接口，画不全，请看下面「接口」里的清单。`
      : noFront(device, word, before.day);
  return (
    <section className="pane device-stage" aria-label="设备面板">
      {head}
      <div className="device-front">
        {ghost && before.error ? (
          <Missing what={before.day ? `${monthDay(before.day)} 的面板` : "设备面板"} error={before.error} onRetry={before.retry} />
        ) : panel ? (
          <Chassis bare name={name} panel={panel} lines={lines} ghostOf={ghost && before.day ? monthDay(before.day) : undefined} word={word} active={active} onPick={onPick} />
        ) : (
          !(ghost && before.loading) && <p className="device-why">{why}</p>
        )}
      </div>
      {panel && (
        <footer>
          {ghost ? <span>{panelNote(device, word, before.day) || `${word}没有数据。${lastText(before.day)}。`}</span> : <Counts panel={panel} hot={hotPortsOf(lines)} />}
          {gap && !gapsOf(device).ports && <span>{gap}</span>}
        </footer>
      )}
    </section>
  );
}

/** How many physical ports the device has in each state (management ports included). */
function Counts({ panel, hot }: { panel: Panel; hot: ReadonlySet<string> }) {
  const { all, management } = useMemo(() => portCounts(panel, hot), [panel, hot]);
  return (
    <>
      {(["up", "down", "off", "other"] as const).map(
        (state) =>
          (all[state] > 0 || state === "up" || state === "down") && (
            <span key={state}>
              <i data-port={state} />
              {PORT_TEXT[state]} {all[state]} 口
            </span>
          ),
      )}
      {all.hot > 0 && (
        <span>
          <i data-hot="" />
          有风险 {all.hot} 口
        </span>
      )}
      {management.length > 0 && <span>其中管理口 {management.map((port) => `${port.name} ${PORT_TEXT[port.state]}`).join("，")}</span>}
    </>
  );
}
