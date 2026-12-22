import { useMemo } from "react";
import type { CSSProperties } from "react";
import type { FleetPayload } from "../api/types";
import { Hills } from "../components/Hills";
import { Moon } from "../components/Moon";
import { Town } from "../components/Town";
import type { LedgerGroup } from "../lib/ledger";
import { bySite, storeyNote, storeys } from "../lib/town";
import { vendorCounts } from "./model";

const LEVELS = ["P0", "P1", "P2"];

/** The night as one picture: how many are well, and where in the town the others stand. */
export function OverviewScene({ fleet, groups }: { fleet: FleetPayload; groups: LedgerGroup[] }) {
  const a = fleet.analysis;
  const list = useMemo(() => storeys(fleet.devices, groups), [fleet.devices, groups]);
  const town = useMemo(() => bySite(fleet.devices, list), [fleet.devices, list]);
  if (!a) return null;
  const inspected = a.inspected_count ?? 0;
  const share = inspected ? (a.healthy_devices ?? 0) / inspected : null;
  const vendors = vendorCounts(fleet.devices, inspected);
  const of = (test: (s: (typeof list)[number]) => boolean) => list.filter(test).length;
  const counts: [string, string, number][] = [
    ...LEVELS.map((p): [string, string, number] => [p, p, of((s) => s.state === "trouble" && s.s === p)]),
    ["gap", "没采到", of((s) => s.state === "dark")],
    ["held", "已挂起", of((s) => s.state === "held")],
  ];
  return (
    <div className="wall-now" style={{ "--shine": share ?? 0 } as CSSProperties}>
      <Hills />
      <div className="wall-now-top">
        <Moon share={share} size={236} />
        <div>
          <p className="wall-huge">
            {a.healthy_devices ?? "—"}
            <small>/{inspected}</small>
          </p>
          <p className="wall-cap">
            健康设备率 {typeof a.healthy_rate === "number" ? `${a.healthy_rate}%` : "—"}
            {vendors && <span>{vendors.map(([name, n]) => `${name} ${n} 台`).join("，")}</span>}
          </p>
        </div>
        <dl className="wall-counts">
          {counts
            .filter(([, , n]) => n > 0)
            .map(([key, name, n]) => (
              <div key={key} data-k={key}>
                <dt>{name}</dt>
                <dd>
                  {n}
                  <small> 台</small>
                </dd>
              </div>
            ))}
        </dl>
      </div>
      <div className="wall-town">
        <div className="yx-sky-scene">
          <Town districts={town} selected={null} note={storeyNote} onPick={() => {}} />
        </div>
      </div>
    </div>
  );
}
