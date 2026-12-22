import { useMemo } from "react";
import type { CSSProperties, ReactNode } from "react";
import type { DeviceCard } from "../../api/types";
import { splitHost, type LedgerGroup } from "../../lib/ledger";
import { placeLabels, street } from "../../lib/sky";
import { codeLabel } from "../../lib/status";
import { useWidth } from "../../lib/useWidth";
import { Building } from "../Building";

/** Height of the scene above the street, of a row of name flags, and the most a house may have. */
const SKY = 146;
const LANE = 23;
const TOP = 8;
const ROOF = 96;

const textWidth = (s: string) => [...s].reduce((n, c) => n + (c.charCodeAt(0) > 255 ? 13 : 7.8), 0);

/** Every device of the night in patrol order. A problem lights floors of its own house; a new one also flies a name. */
export function PatrolSky({
  devices,
  groups,
  selected,
  onSelect,
  children,
}: {
  devices: DeviceCard[];
  groups: LedgerGroup[];
  selected: string | null;
  onSelect: (id: string) => void;
  /** Goes under the street. */
  children?: ReactNode;
}) {
  const [ref, width] = useWidth();
  const houses = useMemo(() => street(devices, groups), [devices, groups]);
  const { tags, used } = useMemo(() => {
    const named = houses.filter((h) => h.item && h.nights <= 1);
    const spots = named.map((h) => ({ x: ((h.from + h.to) / 2) * width, w: textWidth(`${splitHost(h.host).tail} ${codeLabel(h.item?.row.code)}`) }));
    const placed = placeLabels(spots, width, 3);
    return {
      tags: new Map(named.map((h, i) => [h.deviceId, placed[i]])),
      used: Math.max(0, ...placed.map((p) => (p ? p.lane + 1 : 0))),
    };
  }, [houses, width]);
  const roof = Math.min(ROOF, SKY - TOP - used * LANE - 10);

  return (
    <>
      {/* The list under the picture has the same rows, so readers and the Tab key get them once. */}
      <div className="yx-sky-field" ref={ref} aria-hidden="true">
        <svg width={width} height={SKY}>
          {width > 0 &&
            houses.map((h) => {
              const x = Math.round(h.from * width) + 1;
              const w = Math.max(4, Math.round(h.to * width) - x - 1);
              return (
                <Building
                  key={h.deviceId}
                  x={x}
                  w={w}
                  tall={Math.round(h.height * roof)}
                  ground={SKY}
                  lit={h.lit}
                  calm={h.calm}
                  dark={h.dark}
                  trouble={h.item && { severity: h.item.row.severity, held: h.item.kind === "held", old: h.nights > 1 }}
                  title={h.host}
                  at={h.from}
                />
              );
            })}
        </svg>
        {houses.map((h) => {
          if (!h.item) return null;
          const { row, id } = h.item;
          const tag = tags.get(h.deviceId);
          const tall = Math.round(h.height * roof);
          // From the roof up to the flag's own row.
          const pole = tag ? SKY - tall - TOP - tag.lane * LANE : 0;
          return (
            <button
              key={h.deviceId}
              type="button"
              className="yx-lot"
              style={{ left: `${h.from * 100}%`, width: `${(h.to - h.from) * 100}%`, height: tall, "--x": h.from, "--pole": `${pole}px` } as CSSProperties}
              data-flag={tag ? "" : undefined}
              data-side={tag?.side ?? (h.from > 0.7 ? "left" : "right")}
              tabIndex={-1}
              data-on={selected?.startsWith(`${h.deviceId}::`) || undefined}
              onClick={() => onSelect(id)}
            >
              <span className="yx-lot-tag">
                <b>{splitHost(h.host).tail}</b> {codeLabel(row.code)}
              </span>
            </button>
          );
        })}
        <i className="yx-patrol" />
      </div>
      <div className="yx-ground">{children}</div>
    </>
  );
}
