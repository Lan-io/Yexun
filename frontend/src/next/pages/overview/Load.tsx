import { memo, useMemo, useRef, useState, type MouseEvent } from "react";
import { highest, METRICS, type Load as LoadRow, type Metric } from "../../lib/board";
import { Roll } from "../../parts/Roll";
import { useSize } from "../../parts/useSize";

const text = (value: number | null, unit: string): string => (value === null ? "—" : `${Math.round(value)}${unit}`);

/** Processor, memory and heat of every device as a dot matrix: two columns a device, more on a wide panel, a dot for each step of the scale. */
export function Load({ loads, onDevice }: { loads: LoadRow[]; onDevice: (id: string) => void }) {
  const [metric, setMetric] = useState<Metric>("cpu");
  const [over, setOver] = useState<number | null>(null);
  const box = useRef<HTMLDivElement>(null);
  const [width, height] = useSize(box);
  const at = (event: MouseEvent): number => {
    const { left, width: wide } = event.currentTarget.getBoundingClientRect();
    return Math.max(0, Math.min(loads.length - 1, Math.floor(((event.clientX - left) / wide) * loads.length)));
  };
  const top = highest(loads, metric);
  const shown = over === null ? top : loads[over];
  const [, name, unit] = METRICS.find(([key]) => key === metric) ?? METRICS[0];
  const value = shown?.values[metric] ?? null;
  return (
    <section className="pane load" aria-label="设备负载">
      <header>
        <p>{over === null ? `${name} 最高`.replace(/(?<=\p{Script=Han}) /u, "") : name}</p>
        <strong className="num">
          {value === null ? "—" : <Roll value={Math.round(value)} quick={over !== null} />}
          {value !== null && unit}
        </strong>
        <p data-hot={(shown?.hot[metric] ?? false) || undefined}>
          {shown ? shown.name : "没有数据"}
          {shown?.failed && "，采集失败"}
        </p>
      </header>
      <div className="segments" role="group" aria-label="指标">
        {METRICS.map(([key, label]) => (
          <button key={key} type="button" aria-pressed={metric === key} onClick={() => setMetric(key)}>
            {label}
          </button>
        ))}
      </div>
      <div
        className="load-dots"
        ref={box}
        aria-hidden="true"
        onPointerMove={(event) => setOver(at(event))}
        onPointerLeave={() => setOver(null)}
        // By its own place: a finger presses without having pointed first.
        onClick={(event) => loads.length > 0 && onDevice(loads[at(event)].id)}
      >
        {width > 0 && loads.length > 0 && <Dots key={metric} loads={loads} metric={metric} over={over} width={width} height={height} />}
      </div>
      <table className="sr">
        <caption>每台设备的 CPU、内存和最高温度</caption>
        <tbody>
          {loads.map((load) => (
            <tr key={load.id}>
              <th scope="row">{load.name}</th>
              {METRICS.map(([key, label, sign]) => (
                <td key={key}>
                  {label} {text(load.values[key], sign)}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  );
}

/** The chosen metric is lit; the other two stand behind it in two greys. */
const Dots = memo(function Dots({ loads, metric, over, width, height }: { loads: LoadRow[]; metric: Metric; over: number | null; width: number; height: number }) {
  const columns = Math.max(2, Math.round(width / loads.length / 11));
  const pitch = width / (loads.length * columns);
  const rows = Math.max(1, Math.floor(height / pitch));
  const size = pitch * 0.76;
  const others = useMemo(() => METRICS.map(([key]) => key).filter((key) => key !== metric), [metric]);
  const steps = (value: number | null) => (value === null ? 0 : Math.max(1, Math.round((Math.min(100, value) / 100) * rows)));
  return (
    <svg width={width} height={height}>
      {loads.map((load, i) => {
        const own = steps(load.values[metric]);
        const behind = others.map((key) => steps(load.values[key]));
        const none = load.values[metric] === null;
        return (
          <g key={load.id} data-dim={(over !== null && over !== i) || undefined} style={{ animationDelay: `${i * 22}ms` }}>
            {Array.from({ length: rows * columns }, (_, k) => {
              const row = Math.floor(k / columns);
              // A device without a value is a column with every other step missing.
              const lit = none ? row % 2 || undefined : row < own ? (load.hot[metric] ? "hot" : "on") : behind.filter((n) => row < n).length || undefined;
              return <rect key={k} data-lit={lit} x={(i * columns + (k % columns)) * pitch + (pitch - size) / 2} y={height - (row + 1) * pitch + (pitch - size)} width={size} height={size} rx={size * 0.18} />;
            })}
          </g>
        );
      })}
    </svg>
  );
});
