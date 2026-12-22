import { useMemo } from "react";
import type { CSSProperties, ReactNode } from "react";
import type { DeviceCard } from "../../api/types";
import { splitHost, type LedgerGroup } from "../../lib/ledger";
import { placeLabels, street, sunk } from "../../lib/sky";
import { codeLabel } from "../../lib/status";
import { useWidth } from "../../lib/useWidth";
import { Building } from "../Building";

/** Height of the scene above the street, of the tallest house, and between two rows of name tags. */
const SKY = 146;
const ROOF = 52;
const LANE = 23;
const TOP = 22;

const textWidth = (s: string) => [...s].reduce((n, c) => n + (c.charCodeAt(0) > 255 ? 13 : 7.8), 0);

/** Every device of the night in patrol order. A problem hangs over its house: the newer, the higher. */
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
      used: Math.max(1, ...placed.map((p) => (p ? p.lane + 1 : 3))),
    };
  }, [houses, width]);
  const low = TOP + used * LANE;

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
                <Building key={h.deviceId} x={x} w={w} tall={Math.round(h.height * ROOF)} ground={SKY} lit={h.lit} calm={h.calm} dark={h.dark} title={h.host} at={h.from} />
              );
            })}
        </svg>
        {houses.map((h) => {
          if (!h.item) return null;
          const { row, kind, id } = h.item;
          const tag = tags.get(h.deviceId);
          const x = (h.from + h.to) / 2;
          const y = h.nights <= 1 ? TOP + (tag?.lane ?? used - 1) * LANE : low + sunk(h.nights) * (SKY - ROOF - 12 - low);
          return (
            <button
              key={h.deviceId}
              type="button"
              className="yx-star"
              style={{ left: `${x * 100}%`, top: `${y}px`, "--x": h.from } as CSSProperties}
              data-s={(row.severity ?? "").toUpperCase()}
              data-kind={kind}
              data-dark={h.dark || undefined}
              data-side={tag?.side ?? (x > 0.7 ? "left" : "right")}
              data-tag={tag ? "" : undefined}
              tabIndex={-1}
              data-on={selected?.startsWith(`${h.deviceId}::`) || undefined}
              onClick={() => onSelect(id)}
            >
              <i />
              <span>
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
