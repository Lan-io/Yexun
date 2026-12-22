import type { CSSProperties } from "react";
import type { DayRow, FleetPayload } from "../api/types";
import { YexunMark } from "../components/YexunMark";
import { YexunWordmark } from "../components/YexunWordmark";
import { nightShifts, type Shift } from "./model";

/** The jobs of the night at the time they ran, one under the other, down to the morning. */
export function DeliveryScene({ fleet, dayRow }: { fleet: FleetPayload; dayRow: DayRow | undefined }) {
  const { shifts } = nightShifts(fleet, dayRow);
  return (
    <div className="wall-shift">
      <ol>
        {shifts.map((s, i) => (
          <li key={s.key}>
            <div>
              <b>{s.name}</b>
              <span>{s.what}</span>
            </div>
            <Bar s={s} last={i === shifts.length - 1} />
          </li>
        ))}
      </ol>
      <p className="wall-vows">
        <b>对设备只读</b>
        <b>日批不调用模型</b>
        <b>数据留在本机</b>
      </p>
      <p className="wall-sign">
        <YexunMark size={84} />
        <YexunWordmark height={58} />
        <span>夜里它巡，拂晓你看</span>
      </p>
    </div>
  );
}

function Bar({ s, last }: { s: Shift; last: boolean }) {
  // The registry follows the report; no file says when, so it stands behind it without a length.
  const from = s.from ?? (last ? 1 : 0);
  const to = s.to ?? from;
  const side = to < 0.66 ? undefined : from > 0.34 ? "left" : "in";
  return (
    <p className="wall-bar" data-done={s.done || undefined} data-side={side} style={{ "--from": from, "--to": to } as CSSProperties}>
      <i />
      <span>
        <b>{s.when}</b> {s.result}
      </span>
    </p>
  );
}
