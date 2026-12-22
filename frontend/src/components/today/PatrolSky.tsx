import { useLayoutEffect, useMemo, useRef, useState } from "react";
import type { CSSProperties, ReactNode } from "react";
import type { DeviceCard } from "../../api/types";
import { splitHost, type LedgerGroup } from "../../lib/ledger";
import { placeLabels, street, sunk, type House } from "../../lib/sky";
import { codeLabel } from "../../lib/status";

/** Height of the scene above the street, of the tallest house, and between two rows of name tags. */
const SKY = 146;
const ROOF = 52;
const LANE = 23;
const TOP = 22;

function useWidth() {
  const ref = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(0);
  useLayoutEffect(() => {
    const el = ref.current;
    if (!el) return;
    setWidth(el.clientWidth);
    const ro = new ResizeObserver(() => setWidth(el.clientWidth));
    ro.observe(el);
    return () => ro.disconnect();
  }, []);
  return [ref, width] as const;
}

const textWidth = (s: string) => [...s].reduce((n, c) => n + (c.charCodeAt(0) > 255 ? 13 : 7.8), 0);

/** A house: as many lit windows as the device has ports up, from the ground floor. */
function Building({ house: h, width }: { house: House; width: number }) {
  const x = Math.round(h.from * width) + 1;
  const w = Math.max(4, Math.round(h.to * width) - x - 1);
  const tall = Math.round(h.height * ROOF);
  const cols = Math.max(1, Math.floor((w - 3) / 5));
  const rows = Math.max(1, Math.floor((tall - 5) / 6));
  const inset = Math.round((w - (cols * 5 - 2)) / 2);
  const lit = h.lit === null ? 0 : Math.max(h.lit > 0 ? 1 : 0, Math.round(h.lit * cols * rows));
  return (
    <g className="yx-house" data-dark={h.dark || undefined} data-calm={!h.item && !h.dark ? "" : undefined} style={{ "--x": h.from } as CSSProperties}>
      <title>{h.host}</title>
      <rect className="yx-wall" x={h.dark ? x + 0.5 : x} y={SKY - tall + (h.dark ? 0.5 : 0)} width={h.dark ? w - 1 : w} height={tall} />
      {!h.dark &&
        Array.from({ length: cols * rows }, (_, i) => (
          <rect
            key={i}
            className="yx-window"
            data-on={i < lit || undefined}
            x={x + inset + (i % cols) * 5}
            y={SKY - 7 - Math.floor(i / cols) * 6}
            width="3"
            height="3"
          />
        ))}
    </g>
  );
}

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
      <div className="yx-sky-field" ref={ref}>
        <svg width={width} height={SKY} aria-hidden="true">
          {width > 0 && houses.map((h) => <Building key={h.deviceId} house={h} width={width} />)}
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
              aria-pressed={selected?.startsWith(`${h.deviceId}::`) ?? false}
              aria-label={`${h.host}，${row.severity} ${codeLabel(row.code)}`}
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
