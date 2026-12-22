import { useMemo } from "react";
import { Moon } from "../components/Moon";
import type { LedgerGroup } from "../lib/ledger";
import { codeLabel } from "../lib/status";
import { problems, type Problem } from "./model";

const ROW = 98;
const HOSTS = 2;

/** What has to be done, one line per kind of problem with the devices it concerns. */
export function RisksScene({ groups, height }: { groups: LedgerGroup[]; height: number }) {
  const list = useMemo(() => problems(groups), [groups]);
  const hints = useMemo(() => {
    const by = new Map<string, number>();
    for (const r of groups.find((g) => g.kind === "hint")?.rows ?? []) by.set(codeLabel(r.row.code), (by.get(codeLabel(r.row.code)) ?? 0) + 1);
    return [...by].sort((a, b) => b[1] - a[1]);
  }, [groups]);
  const room = Math.floor((height - 64) / ROW);
  const shown = list.slice(0, room);
  const rest = list.slice(room);
  return (
    <div className="wall-risks">
      {list.length === 0 ? (
        <div className="wall-state">
          <Moon share={1} size={236} />
          <p>没有 P0 到 P2 的问题</p>
        </div>
      ) : (
        <ul>
          {shown.map((p) => (
            <Row key={p.key} p={p} />
          ))}
        </ul>
      )}
      <p className="wall-rest">
        {rest.length > 0 && (
          <span>
            还有 {rest.length} 类：{rest.map((p) => `${p.label} ${p.devices} 台`).join("，")}
          </span>
        )}
        {rest.length === 0 && hints.length > 0 && (
          <span>
            提示 P3，不影响健康率：{hints.slice(0, 5).map(([name, n]) => `${name} ${n}`).join("，")}
          </span>
        )}
      </p>
    </div>
  );
}

function Row({ p }: { p: Problem }) {
  const hosts = [...new Set(p.rows.map((r) => r.row.hostname ?? r.row.device_id))];
  // The last line says how many more there are, unless it can name the last one itself.
  const named = hosts.length > HOSTS ? hosts.slice(0, HOSTS - 1) : hosts;
  return (
    <li style={{ height: ROW }}>
      <b className="wall-sev" data-k={p.s}>
        {p.s}
      </b>
      <p className="wall-problem">
        {p.label}
        <small>
          {p.devices} 台{p.fresh > 0 && <em>，{p.fresh === p.rows.length ? "今夜新增" : `${p.fresh} 台新增`}</em>}
        </small>
      </p>
      <p className="wall-hosts">
        {named.map((h) => (
          <span key={h}>{h}</span>
        ))}
        {hosts.length > named.length && <small>和另外 {hosts.length - named.length} 台</small>}
      </p>
      <p className="wall-advice">{p.advice}</p>
    </li>
  );
}
