import type { ReactNode } from "react";
import type { DeviceCard, FleetPayload } from "../../api/types";
import { splitHost } from "../../lib/ledger";
import { PASS_NAME, rounds } from "../../lib/rounds";
import { useWidth } from "../../lib/useWidth";

const SKY = 146;
const TOP = 34;

/** Both passes on one clock. A house is one device's session, as wide as it took; a window is one command. */
export function RoundSky({
  devices,
  runs,
  selected,
  onSelect,
  children,
}: {
  devices: DeviceCard[];
  runs: FleetPayload["runs"];
  selected: string | null;
  onSelect: (id: string) => void;
  children: ReactNode;
}) {
  const [ref, width] = useWidth();
  const list = rounds(devices, runs, Math.max(0, width), width < 500 ? 14 : 36);
  const most = Math.max(1, ...list.flatMap((r) => r.visits.map((v) => v.total)));
  const floor = Math.min(15, Math.floor((SKY - TOP - 6) / most));
  return (
    <>
      <div className="yx-sky-field" ref={ref} aria-hidden="true">
        <svg width={width} height={SKY}>
          {list.map((r) =>
            r.visits.map((v) => {
              const w = Math.max(3, v.to - v.from - 1.5);
              const tall = (v.total || 3) * floor + 4;
              return (
                <g key={`${r.pass}-${v.id}`} className="yx-house" data-calm={v.failed ? undefined : ""} data-dark={v.failed || undefined} opacity={selected && selected !== v.id ? 0.4 : 1}>
                  <rect className="yx-wall" x={v.from} y={SKY - tall} width={w} height={tall} />
                  {w > 5 &&
                    Array.from({ length: v.total }, (_, i) => (
                      <rect key={i} className="yx-window" data-on={i < v.ok || undefined} x={v.from + 2.5} y={SKY - (i + 1) * floor} width={w - 5} height={floor - 4} />
                    ))}
                </g>
              );
            }),
          )}
        </svg>
        {width > 0 &&
          list.flatMap((r) =>
            r.visits.map((v) => (
              <button
                key={`${r.pass}-${v.id}`}
                type="button"
                tabIndex={-1}
                className="yx-lot"
                data-on={selected === v.id || undefined}
                data-side={v.from > width * 0.66 ? "left" : "right"}
                style={{ left: v.from, width: Math.max(3, v.to - v.from), height: (v.total || 3) * floor + 26 }}
                onClick={() => onSelect(v.id)}
              >
                {v.failed && (
                  <span className="yx-star" data-s="P1" data-dark>
                    <i />
                  </span>
                )}
                <span className="yx-lot-tag">
                  <b>{splitHost(v.host).tail}</b> {r.pass === "basic" ? "基础" : "标准"} {v.ok}/{v.total}
                </span>
              </button>
            )),
          )}
        {list.map((r) => (
          <span key={r.pass} className="yx-pass" style={{ left: r.from }}>
            {PASS_NAME[r.pass]}
          </span>
        ))}
        {list.length > 0 && <span className="yx-patrol" />}
      </div>
      <div className="yx-ground">{children}</div>
    </>
  );
}
