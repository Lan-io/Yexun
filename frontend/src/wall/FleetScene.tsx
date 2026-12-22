import { useMemo } from "react";
import type { CSSProperties } from "react";
import type { FleetPayload } from "../api/types";
import type { LedgerGroup } from "../lib/ledger";
import { codeLabel, roleLabel } from "../lib/status";
import { districts, roleRank, storeys, type Storey } from "../lib/town";
import { CELL, cellGap, planCells } from "./model";

const WIDTH = 1500;
const BETWEEN = 34;
/** Height of a role's name and count. */
const HEAD = 79;
const kind = (s: Storey) => (s.state === "trouble" ? s.s : s.state);
const LEGEND = [
  ["calm", "正常"],
  ["P2", "P2"],
  ["P1", "P1"],
  ["P0", "P0"],
  ["held", "已挂起"],
  ["dark", "没采到"],
  ["unsure", "没有结论"],
] as const;

/** Every device by role. Few devices carry their name and problem; many become plain windows. */
export function FleetScene({ fleet, groups, shortNames, height }: { fleet: FleetPayload; groups: LedgerGroup[]; shortNames: Map<string, string>; height: number }) {
  const list = useMemo(() => storeys(fleet.devices, groups, fleet.analysis !== null), [fleet, groups]);
  const roles = useMemo(() => districts(fleet.devices, list, (d) => d.role ?? "", roleLabel, roleRank), [fleet.devices, list]);
  const hints = useMemo(() => new Map(fleet.devices.map((d) => [d.device_id, d.status === "info" ? d.risk_codes?.[0] : undefined])), [fleet.devices]);
  const h = planCells(roles.map((r) => r.storeys.length), WIDTH, height - 72, BETWEEN, HEAD);
  const named = h >= 60;
  const told = h >= 92;
  const seen = new Set(list.map(kind));
  return (
    <div className="wall-fleet" style={{ "--h": `${h}px`, "--w": `${h * CELL}px`, "--g": `${cellGap(h)}px`, "--between": `${BETWEEN}px` } as CSSProperties}>
      {roles.map((r) => {
        const open = r.storeys.filter((s) => s.state === "trouble" || s.state === "dark").length;
        return (
          <section key={r.key}>
            <h2>
              {r.label}
              <small>
                {r.storeys.length} 台{open > 0 && `，${open} 台要处理`}
              </small>
            </h2>
            <ul>
              {r.storeys.map((s) => {
                const hint = hints.get(s.id);
                return (
                  <li key={s.id} className="wall-cell" data-k={kind(s)} data-named={named || undefined}>
                    {named && <b>{shortNames.get(s.id) ?? s.id}</b>}
                    {told && <span>{s.item ? codeLabel(s.item.row.code) : s.state === "dark" ? "没采到" : hint ? codeLabel(hint) : ""}</span>}
                    <i />
                  </li>
                );
              })}
            </ul>
          </section>
        );
      })}
      <p className="wall-legend">
        {LEGEND.filter(([k]) => seen.has(k)).map(([k, name]) => (
          <span key={k} className="wall-cell" data-k={k}>
            <i />
            {name}
          </span>
        ))}
      </p>
    </div>
  );
}
