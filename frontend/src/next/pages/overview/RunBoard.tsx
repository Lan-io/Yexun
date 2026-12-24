import { useMemo, useRef, useState } from "react";
import { Link } from "react-router";
import { lastText, roundText, type Bar, type Run, type Step } from "../../lib/board";
import { ROUND_NAME } from "../../lib/collect";
import { HOME } from "../../lib/sections";
import { Tip, useTip } from "../../parts/Tip";
import { useSize } from "../../parts/useSize";
import { useNext } from "../../state";

const PAD = 14;
const PAUSE = 10;
const TOP = 36;
const FOOT = 12;

/** The run of the night: every session in the order it ran, and how the time added up. */
export function RunBoard({ run, steps, onDevice }: { run: Run; steps: Step[]; onDevice: (id: string) => void }) {
  const { link, word } = useNext();
  const box = useRef<HTMLDivElement>(null);
  const [width, height] = useSize(box);
  const [over, setOver] = useState<string | null>(null);
  const [tip, show] = useTip();
  const { bars, most, span } = run;
  const plot = useMemo(() => drawn(run, width, height), [run, width, height]);
  return (
    <section className="pane runs" aria-label={`${word}巡检过程`}>
      <header>
        <h2>{word}巡检过程</h2>
        <Link className="btn small" to={link(`${HOME}/collect`)}>
          采集详情
        </Link>
      </header>
      <div
        className="runs-plot"
        ref={box}
        role="img"
        aria-label={bars.length ? `${bars.length} 次会话，最长 ${Math.round(most)} 秒${run.last ? `，${lastText(run)}` : ""}${run.failed.length ? `，失败 ${run.failed.length} 次` : ""}` : "没有会话记录"}
        onPointerLeave={() => {
          setOver(null);
          show(null);
        }}
      >
        {bars.length === 0 && <p className="focus-note">没有会话记录。</p>}
        {width > 0 && bars.length > 0 && (
          <svg width={width} height={height}>
            <defs>
              <pattern id="run-standard" width="5" height="5" patternUnits="userSpaceOnUse" patternTransform="rotate(-45)">
                <rect className="stripe-ground" width="5" height="5" />
                <rect className="run-line" width="1.9" height="5" />
              </pattern>
              <linearGradient id="run-fade" gradientUnits="userSpaceOnUse" x1="0" y1={TOP} x2="0" y2={height - FOOT - 20}>
                <stop className="fade-from" />
                <stop className="fade-to" offset="1" />
              </linearGradient>
            </defs>
            <g className="wipe">
              <path d={plot.strokes} stroke="url(#run-fade)" />
              <path className="curve" data-dashed d={plot.line} />
            </g>
            {plot.bars.map(({ bar, x, y, w }, i) => (
              <g
                key={bar.key}
                className="run-bar"
                data-round={bar.round}
                data-failed={bar.failed || undefined}
                data-most={bar === run.slowest || undefined}
                data-dim={(over !== null && over !== bar.key) || undefined}
                onPointerMove={(event) => {
                  setOver(bar.key);
                  show(event, bar.name, roundText(bar));
                }}
                onClick={() => onDevice(bar.id)}
              >
                <rect className="run-hit" x={x - w * 0.125} y={TOP} width={w * 1.25} height={height - FOOT - TOP} />
                <rect className="grow" style={{ animationDelay: `${350 + i * 13}ms` }} x={x} y={y} width={w} height={height - FOOT - y} rx="1.8" />
              </g>
            ))}
            {run.slowest && plot.slowest && width > 420 && (
              <text x={plot.slowest.x} y={plot.slowest.y - 8} textAnchor={plot.slowest.x > width - 90 ? "end" : "start"}>
                最慢 {Math.round(run.slowest.seconds)} 秒
              </text>
            )}
            {plot.end && (
              <>
                <circle className="run-end" cx={plot.end[0]} cy={plot.end[1]} r="3.4" />
                <text x={width - PAD} y={TOP - 14} textAnchor="end">
                  {lastText(run)}
                </text>
              </>
            )}
            <path className="run-ground" d={`M0 ${height - FOOT + 0.5}H${width}`} />
          </svg>
        )}
        {plot.failed && span !== null && (
          <p className="run-failed" style={{ left: plot.failed.x, top: plot.failed.y }}>
            <b>{plot.failed.head}</b> {plot.failed.text}
          </p>
        )}
      </div>
      <dl className="steps">
        {steps.map((step, i) => (
          <div key={step.name}>
            <dt>
              {i < 2 && <i data-round={i ? "standard" : "basic"} />}
              {step.name}
            </dt>
            <dd className={step.seconds === null ? undefined : "num"} data-fault={step.fault || undefined}>
              {step.seconds === null ? step.state : <Length seconds={step.seconds} />}
            </dd>
            <dd>{step.when}</dd>
          </div>
        ))}
      </dl>
      <Tip tip={tip} />
    </section>
  );
}

function Length({ seconds }: { seconds: number }) {
  const whole = Math.round(seconds);
  return (
    <>
      {whole >= 60 && (
        <>
          {Math.floor(whole / 60)}
          <small>分</small>
        </>
      )}
      {whole >= 60 ? String(whole % 60).padStart(2, "0") : whole}
      <small>秒</small>
    </>
  );
}

interface Drawn {
  bars: { bar: Bar; x: number; y: number; w: number }[];
  line: string;
  strokes: string;
  end: [number, number] | null;
  slowest: { x: number; y: number } | null;
  failed: { x: number; y: number; head: string; text: string } | null;
}

/** Bars take the lower half; the dashed line is the time since the start, also over the pause between the rounds. */
function drawn({ bars, most, span, slowest, failed }: Run, width: number, height: number): Drawn {
  const base = height - FOOT;
  const second = bars.findIndex((bar) => bar.round === "standard");
  const pause = second > 0 ? PAUSE : 0;
  const pitch = (width - PAD * 2 - pause) / Math.max(1, bars.length);
  const left = (i: number) => PAD + i * pitch + (second > 0 && i >= second ? pause : 0);
  const placed = bars.map((bar, i) => ({ bar, x: left(i) + pitch * 0.1, y: base - (bar.seconds / most) * (base - TOP) * 0.5, w: pitch * 0.8 }));
  const points: [number, number][] = [];
  if (span) {
    const y = (end: number) => base - 26 - (end / span) * (base - 26 - TOP);
    points.push([PAD, base - 26]);
    let highest = 0;
    bars.forEach((bar, i) => {
      if (bar.end === null) return;
      highest = Math.max(highest, bar.end);
      points.push([left(i) + pitch, y(highest)]);
    });
  }
  const known = points.length > 1;
  let strokes = "";
  if (known) {
    let k = 0;
    for (let x = PAD + 3; x < width - PAD; x += 6.6) {
      while (k < points.length - 2 && points[k + 1][0] < x) k += 1;
      const [a, b] = [points[k], points[k + 1]];
      const y = a[1] + (b[1] - a[1]) * Math.max(0, Math.min(1, (x - a[0]) / (b[0] - a[0] || 1)));
      strokes += `M${x.toFixed(1)} ${y.toFixed(1)}V${base}`;
    }
  }
  const at = (bar: Bar | null | undefined) => placed.find((item) => item.bar === bar) ?? null;
  const first = at(failed[0]);
  const same = new Set(failed.map((bar) => bar.id)).size === 1;
  return {
    bars: placed,
    line: known ? `M${points.map((p) => p.map((v) => v.toFixed(1)).join(" ")).join("L")}` : "",
    strokes,
    end: known ? points[points.length - 1] : null,
    slowest: at(slowest),
    failed: first && {
      x: Math.min(first.x + pitch * 1.4, width - 250),
      y: Math.max(TOP, first.y - 12),
      head: same ? `${Math.round(failed[0].seconds)} 秒` : `${failed.length} 次会话失败`,
      text: same ? `${failed[0].why}${failed.length > 1 && failed.every((bar) => bar.why === failed[0].why) ? "，两次" : failed.length > 1 ? `；${ROUND_NAME[failed[1].round]} ${failed[1].why}` : ""}` : "",
    },
  };
}
