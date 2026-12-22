import { type RefObject, useLayoutEffect, useMemo, useRef, useState } from "react";
import { AI_BAND, DEMO_BAND, EDGES, MIN_W, NODES, STAGES, VIEW_H, type ArchNode, type Box, type MapLayout, type PhaseKey, type Pt, layerOf, layoutMap, pathD, segLengths } from "../../lib/archmap";

/** Readable labels at the low end, no oversized boxes at the high end. */
const MIN_SCALE = 0.84;
const MAX_SCALE = 1.35;
/** Height kept free under the map for the strip that explains the picked part. */
const DETAIL_H = 132;

/** The scale comes from the free height of the window; the drawing then takes the whole width. */
function useFit(ref: RefObject<HTMLDivElement>): { scale: number; layout: MapLayout } {
  const [fit, setFit] = useState({ scale: 1, w: MIN_W });
  useLayoutEffect(() => {
    const el = ref.current;
    if (!el) return;
    const measure = () => {
      const width = el.clientWidth;
      if (!width) return;
      const top = el.getBoundingClientRect().top + window.scrollY;
      const scale = Math.min(width / MIN_W, MAX_SCALE, Math.max(MIN_SCALE, (window.innerHeight - top - DETAIL_H) / VIEW_H));
      const w = Math.round(width / scale);
      setFit((f) => (f.w === w && Math.abs(f.scale - scale) < 0.001 ? f : { scale, w }));
    };
    measure();
    const ro = new ResizeObserver(measure);
    ro.observe(el);
    window.addEventListener("resize", measure);
    return () => {
      ro.disconnect();
      window.removeEventListener("resize", measure);
    };
  }, [ref]);
  return { scale: fit.scale, layout: useMemo(() => layoutMap(fit.w), [fit.w]) };
}

/** Every part and every path. The parts at work in the chosen hour are in ink, the others step back. */
export function SystemMap({ phase, step, picked, onPick }: { phase: PhaseKey; step: number; picked: string; onPick: (id: string) => void }) {
  const box = useRef<HTMLDivElement>(null);
  const { scale, layout } = useFit(box);
  const { w, nodeW, cols, boxes, paths } = layout;
  const [over, setOver] = useState<string | null>(null);

  const near = useMemo(() => {
    if (!over) return null;
    return new Set([over, ...EDGES.flatMap((e) => (e.from === over ? [e.to] : e.to === over ? [e.from] : []))]);
  }, [over]);
  const active = useMemo(() => new Set(EDGES.filter((e) => (over ? e.from === over || e.to === over : e.phases.includes(phase))).map((e) => e.id)), [phase, over]);
  // The lit paths are drawn last, so no grey line runs over them.
  const edges = [...EDGES].sort((a, b) => Number(active.has(a.id)) - Number(active.has(b.id)));

  return (
    <div className="yx-map-fit" ref={box}>
      <svg className="yx-map" viewBox={`0 0 ${w} ${VIEW_H}`} style={{ height: Math.round(VIEW_H * scale), transform: `translateX(${Math.round(32 * (1 - scale))}px)` }} role="group" aria-label="夜巡的部件和它们之间的数据" onMouseLeave={() => setOver(null)}>
        <defs>
          <marker id="yx-arrow" viewBox="0 0 10 10" refX="9" refY="5" markerUnits="userSpaceOnUse" markerWidth="10" markerHeight="10" orient="auto-start-reverse">
            <path d="M0 1L9.5 5L0 9Z" fill="context-stroke" />
          </marker>
        </defs>
        {STAGES.map((s, i) => (
          <g key={s.name} transform={`translate(${cols[i]} 0)`}>
            <text className="yx-map-stage" x={0} y={31}>
              {s.name}
            </text>
            <path className="yx-map-rule" d={`M0 43.5H${nodeW}`} />
          </g>
        ))}
        <rect className="yx-map-band" x={12} y={AI_BAND.y} width={w - 24} height={AI_BAND.h} />
        <text className="yx-map-stage" x={cols[0]} y={AI_BAND.y + 26}>
          本地 AI
        </text>
        <text className="yx-map-note" x={cols[0]} y={AI_BAND.y + AI_BAND.h - 16}>
          不进日批，仅供参考
        </text>
        <text className="yx-map-note" x={cols[1] + nodeW / 2 + 14} y={AI_BAND.y + AI_BAND.h - 16}>
          先化名再发给模型，回答检查通过才落盘
        </text>
        <rect className="yx-map-band" x={12} y={DEMO_BAND.y} width={w - 24} height={DEMO_BAND.h} />
        <text className="yx-map-stage" x={cols[0]} y={DEMO_BAND.y + 42}>
          云端演示
        </text>
        <text className="yx-map-note" x={cols[0]} y={DEMO_BAND.y + 64}>
          只用脱敏数据，不连现场，不采集
        </text>

        {edges.map((e) => {
          const on = active.has(e.id);
          return (
            <path
              // A new hour draws its paths afresh.
              key={on ? `${e.id} ${step}` : e.id}
              className="yx-edge"
              data-kind={e.kind}
              data-main={e.main || undefined}
              data-on={on || undefined}
              data-dim={(near && !on) || undefined}
              d={pathD(paths[e.id])}
              markerEnd="url(#yx-arrow)"
              markerStart={e.both ? "url(#yx-arrow)" : undefined}
            />
          );
        })}
        {NODES.map((n) => (
          <Part key={n.id} n={n} box={boxes[n.id]} active={n.phases.includes(phase)} picked={picked === n.id} dim={near !== null && !near.has(n.id)} onOver={setOver} onPick={onPick} />
        ))}
        {EDGES.filter((e) => e.label).map((e) => (
          <EdgeLabel key={e.id} label={e.label!} pts={paths[e.id]} on={active.has(e.id)} dim={near !== null && !active.has(e.id)} />
        ))}
      </svg>
    </div>
  );
}

/** Rough text width: full-width glyphs take one em, the others 0.6 em. */
const textWidth = (text: string, size: number) => [...text].reduce((sum, ch) => sum + (ch.charCodeAt(0) > 0x2e7f ? size : size * 0.6), 0);

function EdgeLabel({ label, pts, on, dim }: { label: string; pts: Pt[]; on: boolean; dim: boolean }) {
  const { lens } = segLengths(pts);
  const best = lens.indexOf(Math.max(...lens));
  const x = (pts[best][0] + pts[best + 1][0]) / 2;
  const y = (pts[best][1] + pts[best + 1][1]) / 2;
  const w = textWidth(label, 13) + 10;
  // A path between two stacked boxes is shorter than its label: the label stands beside it.
  const left = lens.length === 1 && pts[0][0] === pts[1][0] ? x + 10 : x - w / 2;
  return (
    <g className="yx-edge-label" data-on={on || undefined} data-dim={dim || undefined} transform={`translate(${left} ${y - 10})`}>
      <rect width={w} height={20} />
      <text x={w / 2} y={14.5} textAnchor="middle">
        {label}
      </text>
    </g>
  );
}

function Part({ n, box, active, picked, dim, onOver, onPick }: { n: ArchNode; box: Box; active: boolean; picked: boolean; dim: boolean; onOver: (id: string | null) => void; onPick: (id: string) => void }) {
  const head = n.lines ? 62 : box.h;
  return (
    <g
      className="yx-part"
      transform={`translate(${box.x} ${box.y})`}
      data-active={active || undefined}
      data-dim={dim || undefined}
      data-layer={layerOf(n)}
      tabIndex={0}
      role="button"
      aria-pressed={picked}
      aria-label={`${n.title}，${n.sub}`}
      onMouseEnter={() => onOver(n.id)}
      onFocus={() => onOver(n.id)}
      onBlur={() => onOver(null)}
      onClick={() => onPick(n.id)}
      onKeyDown={(e) => {
        if (e.key !== "Enter" && e.key !== " ") return;
        e.preventDefault();
        onPick(n.id);
      }}
    >
      <rect width={box.w} height={box.h} />
      <text className="yx-part-t" x={14} y={head / 2 - 4}>
        {n.title}
      </text>
      <text className="yx-part-s" x={14} y={head / 2 + 16}>
        {n.sub}
      </text>
      {n.lines?.map(([name, what], i) => (
        <g key={name} transform={`translate(14 ${head + 16 + i * 20})`}>
          <text className="yx-part-f">{name}</text>
          <text className="yx-part-s" x={box.w - 28} textAnchor="end">
            {what}
          </text>
        </g>
      ))}
    </g>
  );
}
