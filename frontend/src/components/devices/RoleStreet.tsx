import { useMemo } from "react";
import type { CSSProperties } from "react";
import type { DeviceCard } from "../../api/types";
import { splitHost, type LedgerGroup } from "../../lib/ledger";
import { street } from "../../lib/sky";
import { codeLabel, roleLabel } from "../../lib/status";
import { useWidth } from "../../lib/useWidth";
import { Building } from "../Building";

const SKY = 146;
const GAP = 22;
const ROLES = ["core", "border", "aggregation", "access", "management"];
const rank = (r: string) => (ROLES.includes(r) ? ROLES.indexOf(r) : ROLES.length);

/** All devices as one street, a block per role. Taller = more ports; the block's name filters the list. */
export function RoleStreet({
  devices,
  groups,
  judged,
  shown,
  role,
  selected,
  onRole,
  onSelect,
}: {
  devices: DeviceCard[];
  groups: LedgerGroup[];
  /** False when the night has no report: then nothing may look healthy. */
  judged: boolean;
  /** Devices the list below shows; the others step back. */
  shown: ReadonlySet<string>;
  role: string;
  selected: string | null;
  onRole: (role: string) => void;
  onSelect: (id: string) => void;
}) {
  const [ref, width] = useWidth();
  const blocks = useMemo(() => {
    const cards = new Map(devices.map((d) => [d.device_id, d]));
    const most = Math.max(1, ...devices.map((d) => d.interfaces?.total ?? 0));
    const by = new Map<string, { id: string; tall: number; house: ReturnType<typeof street>[number] }[]>();
    for (const house of street(devices, groups)) {
      const d = cards.get(house.deviceId);
      const key = d?.role ?? "";
      const tall = 22 + Math.round(52 * Math.sqrt((d?.interfaces?.total ?? 0) / most));
      by.set(key, [...(by.get(key) ?? []), { id: house.deviceId, tall, house }]);
    }
    return [...by.entries()]
      .sort((a, b) => rank(a[0]) - rank(b[0]) || a[0].localeCompare(b[0]))
      .map(([key, list]) => ({ key, list: list.sort((a, b) => b.tall - a.tall || a.id.localeCompare(b.id)) }));
  }, [devices, groups]);

  const gap = width < 500 ? 12 : GAP;
  const step = devices.length ? (width - gap * (blocks.length - 1)) / devices.length : 0;
  let x = 0;
  const lots = blocks.map((b) => {
    const from = x;
    const houses = b.list.map((h, i) => ({ ...h, x: from + i * step }));
    x += b.list.length * step + gap;
    return { ...b, from, houses };
  });

  return (
    <>
      <div className="yx-sky-field" ref={ref} aria-hidden="true">
        <svg width={width} height={SKY}>
          {width > 0 &&
            lots.flatMap((b) =>
              b.houses.map(({ id, tall, house, x: left }) => (
                <g key={id} opacity={shown.has(id) ? 1 : 0.35}>
                  <Building
                    x={Math.round(left) + 1}
                    w={Math.max(5, Math.round(step) - 3)}
                    tall={tall}
                    ground={SKY}
                    lit={house.lit}
                    calm={judged && house.calm}
                    dark={house.dark}
                    at={left / width}
                  />
                </g>
              )),
            )}
        </svg>
        {width > 0 &&
          lots.flatMap((b) =>
            b.houses.map(({ id, tall, house, x: left }) => (
              <button
                key={id}
                type="button"
                tabIndex={-1}
                className="yx-lot"
                data-on={selected === id || undefined}
                data-off={shown.has(id) ? undefined : ""}
                data-side={left > width * 0.66 ? "left" : "right"}
                style={{ left, width: step, height: tall + 30, "--x": left / width } as CSSProperties}
                onClick={() => onSelect(id)}
              >
                {house.item && (
                  <span className="yx-star" data-s={(house.item.row.severity ?? "").toUpperCase()} data-kind={house.item.kind} data-dark={house.dark || undefined}>
                    <i />
                  </span>
                )}
                <span className="yx-lot-tag">
                  <b>{splitHost(house.host).tail}</b> {house.item ? codeLabel(house.item.row.code) : house.dark ? "没采到" : ""}
                </span>
              </button>
            )),
          )}
      </div>
      <div className="yx-ground" role="group" aria-label="按角色筛选">
        {width > 0 &&
          lots.map((b) => (
            <button key={b.key} type="button" className="yx-block" style={{ left: b.from }} aria-pressed={role === b.key} onClick={() => onRole(role === b.key ? "" : b.key)}>
              {roleLabel(b.key)} <b>{b.list.length}</b>
            </button>
          ))}
      </div>
    </>
  );
}
