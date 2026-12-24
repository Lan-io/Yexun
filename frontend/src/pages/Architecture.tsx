import { type ReactNode, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { api, useResource } from "../api/client";
import type { FleetPayload } from "../api/types";
import { YexunMark } from "../components/YexunMark";
import { MODULES, Shell } from "../components/Shell";
import { PageHead } from "../components/ui";
import {
  AI_BAND,
  DEMO_BAND,
  EDGES,
  GRID_BOTTOM,
  MIN_W,
  NODES,
  PHASES,
  STAGES,
  VIEW_H,
  type ArchEdge,
  type ArchNode,
  type Box,
  type MapLayout,
  type PhaseKey,
  type Pt,
  layerOf,
  layoutMap,
  pathD,
  pointAt,
  segLengths,
} from "../lib/archmap";
import { nightlyChain } from "../lib/chain";
import { type FleetTotals, fleetTotals, riskDeviceCount } from "../lib/fleet";
import { bytes, duration, num, timeOf } from "../lib/format";
import { DAY_RISK_LABEL } from "../lib/status";
import { useDeck } from "../state";

const STEP_MS = 2800;
/** Below this window width the map's labels would be too small: show the stages as cards instead. */
const CARDS_QUERY = "(max-width: 1239px)";
/** Drawing scale limits: readable labels at the low end, no oversized boxes at the high end. */
const MIN_SCALE = 0.84;
const MAX_SCALE = 1.35;
/** Height kept free under the map for the detail strip. */
const DETAIL_H = 128;

function reducedMotion(): boolean {
  try {
    return window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  } catch {
    return false;
  }
}

function useMedia(query: string): boolean {
  const [hit, setHit] = useState(() => window.matchMedia(query).matches);
  useEffect(() => {
    const m = window.matchMedia(query);
    const on = () => setHit(m.matches);
    on();
    m.addEventListener("change", on);
    return () => m.removeEventListener("change", on);
  }, [query]);
  return hit;
}

export default function Architecture() {
  const deck = useDeck();
  const fleet = useResource<FleetPayload>(api.fleet(deck.date));
  const cards = useMedia(CARDS_QUERY);
  const [phase, setPhase] = useState(0);
  const [playing, setPlaying] = useState(() => !reducedMotion());
  const [hover, setHover] = useState<string | null>(null);
  const [picked, setPicked] = useState<string>("collect");

  useEffect(() => {
    if (!playing) return;
    const t = window.setInterval(() => setPhase((p) => (p + 1) % PHASES.length), STEP_MS);
    return () => window.clearInterval(t);
  }, [playing]);

  const totals = useMemo(() => (fleet.data ? fleetTotals(fleet.data) : null), [fleet.data]);
  const current = PHASES[phase];
  const focus = hover ?? picked;
  const detail = (id: string) => <NodeDetail node={NODES.find((n) => n.id === id) ?? NODES[0]} fleet={fleet.data} totals={totals} />;

  return (
    <Shell crumbs={[{ label: "系统架构" }]}>
      <div className="page arch-page">
        <PageHead code={`06 / ARCHITECTURE · ${NODES.length} COMPONENTS · ${EDGES.length} PATHS`} title="系统架构">
          <span className="arch-principle">对设备只读</span>
          <span className="arch-principle">日批不调用模型</span>
          <span className="arch-principle">只用非联网本地模型</span>
        </PageHead>

        <section className="arch-deck">
          <div className="arch-phasebar">
            <div className="arch-clock">
              <b key={phase} className="arch-clock-v">{current.at}</b>
              <span className="arch-clock-n">
                <i className="mono">{current.en}</i>
                {current.name}
              </span>
            </div>
            <ol className="arch-phases">
              {PHASES.map((p, i) => (
                <li key={p.en}>
                  <button
                    className={i === phase ? "on" : i < phase ? "past" : ""}
                    aria-pressed={i === phase}
                    onClick={() => {
                      setPhase(i);
                      setPlaying(false);
                    }}
                  >
                    <span className="num">{p.at}</span>
                    <span className="arch-phase-name">{p.name}</span>
                    {i === phase && playing && <i key={phase} className="arch-phase-fill" style={{ animationDuration: `${STEP_MS}ms` }} />}
                  </button>
                </li>
              ))}
            </ol>
            <button className="btn arch-play" onClick={() => setPlaying((v) => !v)} aria-label={playing ? "暂停" : "播放"}>
              {playing ? "❚❚ 暂停" : "▶ 播放"}
            </button>
          </div>

          {cards ? (
            <StageCards phaseKey={current.key} picked={picked} onPick={setPicked} detail={detail} />
          ) : (
            <>
              <ArchMap phaseKey={current.key} hover={hover} picked={picked} onHover={setHover} onPick={setPicked} />
              {detail(focus)}
            </>
          )}
        </section>
      </div>
    </Shell>
  );
}

/* ------------------------------------------------------------------ map */

/**
 * Fit the drawing to the deck: the scale comes from the free window height (so the map and its
 * detail strip share one screen where possible), and the canvas then takes the full deck width.
 */
function useFit(ref: React.RefObject<HTMLDivElement>): { scale: number; layout: MapLayout } {
  const [fit, setFit] = useState({ scale: 1, w: MIN_W });
  useLayoutEffect(() => {
    const el = ref.current;
    if (!el) return;
    const measure = () => {
      const width = el.clientWidth;
      if (!width) return;
      const top = el.getBoundingClientRect().top + window.scrollY;
      const byHeight = (window.innerHeight - top - DETAIL_H) / VIEW_H;
      const scale = Math.min(width / MIN_W, MAX_SCALE, Math.max(MIN_SCALE, byHeight));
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
  const layout = useMemo(() => layoutMap(fit.w), [fit.w]);
  return { scale: fit.scale, layout };
}

interface Particle {
  edge: ArchEdge;
  pts: Pt[];
  lens: number[];
  total: number;
  offset: number;
  reverse: boolean;
}

const LEGEND = [
  ["main", "数据主线"],
  ["data", "数据流"],
  ["control", "调度 / 触发"],
  ["lookup", "查表"],
  ["mirror", "同一代码部署"],
] as const;

function ArchMap({
  phaseKey,
  hover,
  picked,
  onHover,
  onPick,
}: {
  phaseKey: PhaseKey;
  hover: string | null;
  picked: string;
  onHover: (id: string | null) => void;
  onPick: (id: string) => void;
}) {
  const box = useRef<HTMLDivElement>(null);
  const { scale, layout } = useFit(box);
  const { w, nodeW, cols, boxes, paths } = layout;

  const touching = useMemo(() => {
    if (!hover) return null;
    const ids = new Set<string>([hover]);
    EDGES.forEach((e) => {
      if (e.from === hover) ids.add(e.to);
      if (e.to === hover) ids.add(e.from);
    });
    return ids;
  }, [hover]);

  const activeEdges = useMemo(
    () => new Set(EDGES.filter((e) => (hover ? e.from === hover || e.to === hover : e.phases.includes(phaseKey))).map((e) => e.id)),
    [phaseKey, hover],
  );

  const particles = useMemo<Particle[]>(
    () =>
      EDGES.flatMap((edge) => {
        const pts = paths[edge.id];
        const { lens, total } = segLengths(pts);
        const n = edge.kind === "data" ? Math.max(1, Math.round(total / 130)) : 1;
        const list: Particle[] = [];
        for (let i = 0; i < n; i++) list.push({ edge, pts, lens, total, offset: i / n, reverse: false });
        if (edge.both) for (let i = 0; i < n; i++) list.push({ edge, pts, lens, total, offset: (i + 0.5) / n, reverse: true });
        return list;
      }),
    [paths],
  );

  const dots = useRef<(SVGGElement | null)[]>([]);
  const lit = useRef(activeEdges);
  lit.current = activeEdges;

  // One rAF loop moves every packet by writing transforms directly: no React render
  // per frame, so it runs at the display refresh rate (60 / 120 / 144 Hz).
  useEffect(() => {
    if (reducedMotion()) return;
    let raf = 0;
    const speed = 150; // canvas units per second
    const loop = (now: number) => {
      const s = now / 1000;
      for (let i = 0; i < particles.length; i++) {
        const el = dots.current[i];
        if (!el) continue;
        const p = particles[i];
        if (!lit.current.has(p.edge.id)) {
          if (el.style.opacity !== "0") el.style.opacity = "0";
          continue;
        }
        let t = ((s * speed) / p.total + p.offset) % 1;
        if (p.reverse) t = 1 - t;
        const [x, y] = pointAt(p.pts, p.lens, p.total, t);
        const edgeFade = Math.min(1, t * 8, (1 - t) * 8);
        el.setAttribute("transform", `translate(${x.toFixed(1)} ${y.toFixed(1)})`);
        el.style.opacity = edgeFade.toFixed(2);
      }
      raf = requestAnimationFrame(loop);
    };
    raf = requestAnimationFrame(loop);
    return () => cancelAnimationFrame(raf);
  }, [particles]);

  return (
    <div className="arch-fit" ref={box}>
      <svg
        className="arch-map"
        viewBox={`0 0 ${w} ${VIEW_H}`}
        style={{ height: Math.round(VIEW_H * scale) }}
        role="group"
        aria-label="夜巡 系统架构图"
        onMouseLeave={() => onHover(null)}
      >
        <defs>
          <pattern id="arch-grid" width="24" height="24" patternUnits="userSpaceOnUse">
            <path d="M24 0H0V24" fill="none" stroke="var(--grid)" strokeWidth="1" />
          </pattern>
          <marker id="arch-arrow" viewBox="0 0 10 10" refX="9" refY="5" markerUnits="userSpaceOnUse" markerWidth="11" markerHeight="11" orient="auto-start-reverse">
            <path d="M0 1L9.5 5L0 9Z" fill="context-stroke" />
          </marker>
        </defs>

        <rect width={w} height={VIEW_H} fill="url(#arch-grid)" />

        {/* stage lanes */}
        {STAGES.map((h, i) => (
          <g key={h.en} transform={`translate(${cols[i]} 0)`} className="arch-col">
            <rect x={-12} y={44} width={nodeW + 24} height={GRID_BOTTOM - 32} />
            <text className="arch-col-no" x={0} y={30}>
              {String(i + 1).padStart(2, "0")}
            </text>
            <text className="arch-col-name" x={26} y={31}>
              {h.name}
            </text>
            <text className="arch-col-en" x={nodeW} y={30} textAnchor="end">
              {h.en}
            </text>
            {i < STAGES.length - 1 && <path className="arch-col-next" d={`M${nodeW + 12} 26H${cols[i + 1] - cols[i] - 12}`} markerEnd="url(#arch-arrow)" />}
          </g>
        ))}

        {/* local AI band (LAN-201, LAN-209) */}
        <g className="arch-band arch-band-ai">
          <rect x={12} y={AI_BAND.y} width={w - 24} height={AI_BAND.h} />
          <text className="arch-band-k" x={cols[0]} y={AI_BAND.y + 25}>
            本地 AI · 旁路解读与问答
          </text>
          <text className="arch-band-n" x={cols[0]} y={AI_BAND.y + AI_BAND.h - 16}>
            不进日批 · 仅供参考
          </text>
          <text className="arch-band-n" x={cols[1] + nodeW / 2 + 14} y={AI_BAND.y + AI_BAND.h - 16}>
            先化名再发给模型，回答检查通过才落盘
          </text>
        </g>

        {/* cloud demo band */}
        <g className="arch-band">
          <rect x={12} y={DEMO_BAND.y} width={w - 24} height={DEMO_BAND.h} />
          <text className="arch-band-k" x={cols[0]} y={DEMO_BAND.y + 34}>
            云端演示 · 脱敏数据
          </text>
          <g transform={`translate(${cols[0]} ${DEMO_BAND.y + 50})`}>
            {["不采集", "不连现场", "门禁码访问", "只放行 GET"].map((t, i) => (
              <g key={t} transform={`translate(${i * 122} 0)`}>
                <rect className="arch-chip" width={112} height={26} />
                <rect x={10} y={10} width={6} height={6} fill="var(--signal)" />
                <text className="arch-chip-t" x={25} y={17.5}>
                  {t}
                </text>
              </g>
            ))}
          </g>
        </g>

        {/* legend: in the free part of the first lane */}
        <g className="arch-legend" transform={`translate(${cols[0]} 168)`}>
          <text className="arch-legend-k" x={0} y={8}>
            图例
          </text>
          {LEGEND.map(([k, l], i) => (
            <g key={k} transform={`translate(0 ${30 + i * 21})`}>
              <line className={`arch-edge-base ${k === "main" ? "k-data main" : `k-${k}`}`} x1={0} x2={40} y1={0} y2={0} />
              <text className="arch-legend-t" x={52} y={4.5}>
                {l}
              </text>
            </g>
          ))}
        </g>

        {/* edges */}
        {EDGES.map((e) => {
          const on = activeEdges.has(e.id);
          const dim = touching ? !on : false;
          const d = pathD(paths[e.id]);
          return (
            <g key={e.id} className={`arch-edge k-${e.kind}`} data-on={on || undefined} data-dim={dim || undefined}>
              <path className={`arch-edge-base k-${e.kind}${e.main ? " main" : ""}`} d={d} markerEnd="url(#arch-arrow)" markerStart={e.both ? "url(#arch-arrow)" : undefined} />
              <path className="arch-edge-flow" d={d} />
            </g>
          );
        })}

        {/* nodes */}
        {NODES.map((n) => (
          <NodeBox
            key={n.id}
            n={n}
            box={boxes[n.id]}
            active={n.phases.includes(phaseKey)}
            picked={picked === n.id}
            dim={touching ? !touching.has(n.id) : false}
            onHover={onHover}
            onPick={onPick}
          />
        ))}

        {/* packets */}
        <g className="arch-packets" aria-hidden>
          {particles.map((p, i) => (
            <g
              key={`${p.edge.id}-${i}`}
              ref={(el) => {
                dots.current[i] = el;
              }}
              style={{ opacity: 0 }}
            >
              <rect x={-6} y={-6} width={12} height={12} className="arch-packet-halo" />
              <rect x={-2.75} y={-2.75} width={5.5} height={5.5} className={`arch-packet k-${p.edge.kind}`} />
            </g>
          ))}
        </g>

        {/* labels last, so neither lines nor packets run over them */}
        {EDGES.filter((e) => e.label).map((e) => (
          <EdgeLabel key={e.id} label={e.label!} pts={paths[e.id]} on={activeEdges.has(e.id)} dim={touching ? !activeEdges.has(e.id) : false} />
        ))}
      </svg>
    </div>
  );
}

/** Rough text width: full-width glyphs take one em, Latin in the mono face 0.6 em. */
function textWidth(text: string, size: number): number {
  return [...text].reduce((sum, ch) => sum + (ch.charCodeAt(0) > 0x2e7f ? size : size * 0.62), 0);
}

function EdgeLabel({ label, pts, on, dim }: { label: string; pts: Pt[]; on: boolean; dim: boolean }) {
  const { lens } = segLengths(pts);
  const best = lens.indexOf(Math.max(...lens));
  const x = (pts[best][0] + pts[best + 1][0]) / 2;
  const y = (pts[best][1] + pts[best + 1][1]) / 2;
  const w = textWidth(label, 11.5) + 12;
  // A link between two stacked boxes is shorter than the label needs: sit beside it, not on it.
  const left = lens.length === 1 && pts[0][0] === pts[1][0] ? x + 12 : x - w / 2;
  return (
    <g className="arch-edge-label" data-on={on || undefined} data-dim={dim || undefined} transform={`translate(${left} ${y - 10})`}>
      <rect width={w} height={20} />
      <text x={w / 2} y={14} textAnchor="middle">
        {label}
      </text>
    </g>
  );
}

function NodeBox({
  n,
  box,
  active,
  picked,
  dim,
  onHover,
  onPick,
}: {
  n: ArchNode;
  box: Box;
  active: boolean;
  picked: boolean;
  dim: boolean;
  onHover: (id: string | null) => void;
  onPick: (id: string) => void;
}) {
  const { w, h } = box;
  const head = n.lines ? 62 : h;
  return (
    <g
      className="arch-node"
      transform={`translate(${box.x} ${box.y})`}
      data-active={active || undefined}
      data-picked={picked || undefined}
      data-dim={dim || undefined}
      data-layer={layerOf(n)}
      tabIndex={0}
      role="button"
      aria-pressed={picked}
      aria-label={`${n.title} · ${n.sub}`}
      onMouseEnter={() => onHover(n.id)}
      onFocus={() => onHover(n.id)}
      onBlur={() => onHover(null)}
      onClick={() => onPick(n.id)}
      onKeyDown={(e) => {
        if (e.key === "Enter" || e.key === " ") {
          e.preventDefault();
          onPick(n.id);
        }
      }}
    >
      <rect className="an-glow" x={-4} y={-4} width={w + 8} height={h + 8} />
      <rect className="an-box" width={w} height={h} />
      <rect className="an-tick" x={0} y={head / 2 - 19} width={3} height={18} />
      <path className="an-crop" d={`M0 8V0H8M${w - 8} ${h}H${w}V${h - 8}`} />
      <text className="an-no" x={w - 9} y={16} textAnchor="end">
        {n.no}
      </text>
      <text className="an-title" x={14} y={head / 2 - 4}>
        {n.title}
      </text>
      <text className="an-sub" x={14} y={head / 2 + 17}>
        {n.sub}
      </text>
      {n.lines?.map(([name, note], i) => (
        <g key={name} className="an-line" transform={`translate(14 ${head + 16 + i * 20})`}>
          <text x={0} y={0}>
            {name}
          </text>
          <text className="an-line-note" x={w - 28} y={0} textAnchor="end">
            {note}
          </text>
        </g>
      ))}
    </g>
  );
}

/* ---------------------------------------------------------- stage cards */

/** Where a node's output goes, by title; request / answer pairs count both ways. */
function flowsOf(id: string): { up: string[]; down: string[] } {
  const title = (x: string) => NODES.find((n) => n.id === x)?.title ?? x;
  const uniq = (list: string[]) => [...new Set(list)];
  return {
    up: uniq(EDGES.filter((e) => e.to === id || (e.both && e.from === id)).map((e) => title(e.to === id ? e.from : e.to))),
    down: uniq(EDGES.filter((e) => e.from === id || (e.both && e.to === id)).map((e) => title(e.from === id ? e.to : e.from))),
  };
}

/** Narrow windows: the same components as cards, one per stage in flow order, then the two bands. */
function StageCards({
  phaseKey,
  picked,
  onPick,
  detail,
}: {
  phaseKey: PhaseKey;
  picked: string;
  onPick: (id: string) => void;
  detail: (id: string) => ReactNode;
}) {
  const [open, setOpen] = useState(false);
  const groups = [
    ...STAGES.map((s, i) => ({ key: s.en, no: String(i + 1).padStart(2, "0"), name: s.name, en: s.en, band: false, nodes: NODES.filter((n) => layerOf(n) === "main" && n.c === i) })),
    { key: "ai", no: "AI", name: "本地 AI", en: "不进日批 · 仅供参考", band: true, nodes: NODES.filter((n) => layerOf(n) === "ai") },
    { key: "demo", no: "DEMO", name: "云端演示", en: "脱敏数据 · 不连现场", band: true, nodes: NODES.filter((n) => layerOf(n) === "demo") },
  ];
  return (
    <div className="arch-cards">
      {groups.map((g) => (
        <section key={g.key} className="arch-card" data-band={g.band || undefined}>
          <h2>
            <span className="num">{g.no}</span>
            {g.name}
            <small>{g.en}</small>
          </h2>
          <ul>
            {[...g.nodes].sort((a, b) => (typeof a.r === "number" && typeof b.r === "number" ? a.r - b.r : a.c - b.c)).map((n) => {
              const shown = open && picked === n.id;
              const { down } = flowsOf(n.id);
              return (
                <li key={n.id}>
                  <button
                    className="arch-item"
                    data-active={n.phases.includes(phaseKey) || undefined}
                    aria-expanded={shown}
                    onClick={() => {
                      setOpen(!shown);
                      onPick(n.id);
                    }}
                  >
                    <b>{n.title}</b>
                    <span className="mono">{n.sub}</span>
                    {down.length > 0 && <span className="arch-item-to">→ {down.join(" · ")}</span>}
                  </button>
                  {shown && detail(n.id)}
                </li>
              );
            })}
          </ul>
        </section>
      ))}
    </div>
  );
}

/* --------------------------------------------------------------- detail */

function NodeDetail({ node, fleet, totals }: { node: ArchNode; fleet: FleetPayload | null; totals: FleetTotals | null }) {
  const deck = useDeck();
  const facts = nodeFacts(node.id, fleet, totals, deck);
  const { up, down } = flowsOf(node.id);
  return (
    <div className="arch-detail" key={node.id}>
      <div className="ad-id">
        <YexunMark size={58} />
        <div>
          <span className="mono ad-no">
            {node.no}
            {layerOf(node) === "ai" ? " · 本地 AI" : layerOf(node) === "demo" ? " · 云端演示" : ` · ${STAGES[node.c].name}`}
          </span>
          <h3>{node.title}</h3>
          <span className="mono ad-src">{node.src}</span>
        </div>
      </div>
      <div className="ad-role">
        <p>{node.role}</p>
        <div className="ad-flow mono">
          <span>上游</span>
          <b>{up.length ? up.join(" · ") : "—"}</b>
          <span>下游</span>
          <b>{down.length ? down.join(" · ") : "—"}</b>
        </div>
      </div>
      <dl className="ad-facts">
        {facts.map(([k, v]) => (
          <div key={k}>
            <dt className="label">{k}</dt>
            <dd className="num">{v}</dd>
          </div>
        ))}
      </dl>
    </div>
  );
}

type Deck = ReturnType<typeof useDeck>;

/** Live readouts for the selected component, all from the selected day's files. */
function nodeFacts(id: string, fleet: FleetPayload | null, t: FleetTotals | null, deck: Deck): [string, string][] {
  const a = fleet?.analysis;
  const dash = "—";
  const reportDays = deck.days.filter((d) => d.has_analysis).length;
  const chain = nightlyChain(fleet, deck.dayRow);
  const profileCmds = (k: "basic" | "standard") =>
    fleet ? num(fleet.devices.reduce((s, d) => s + (d.collect[k]?.commands_total ?? 0), 0)) : dash;
  switch (id) {
    case "devices":
      return [
        ["设备", t ? `${t.devices}` : dash],
        ["厂商", t ? `${t.vendors.length}` : dash],
        ["接口", t ? num(t.ifTotal) : dash],
      ];
    case "inventory":
      return [
        ["登记", `${fleet?.day.counts.inventory_total ?? dash}`],
        ["已巡检", `${fleet?.day.counts.inspected ?? dash}`],
        ["角色", t ? `${t.roles.length}` : dash],
      ];
    case "scheduler":
      return [
        ["阶段", "4"],
        ["已完成", `${chain.filter((c) => c.done).length}/4`],
        ["首段", chain[0].actual ?? chain[0].at],
      ];
    case "lock":
      return [
        ["冲突", "EXIT 3"],
        ["策略", "SKIP"],
        ["共享", "4 WRAPPERS"],
      ];
    case "ssh":
      return [
        ["命令", t ? num(t.cmdTotal) : dash],
        ["成功", t ? num(t.cmdOk) : dash],
        ["原始输出", t ? bytes(t.rawBytes) : dash],
      ];
    case "collect": {
      const b = fleet?.runs.basic;
      const s = fleet?.runs.standard;
      return [
        ["BASIC", b ? `${b.succeeded_count}/${b.eligible_count} · ${duration(b.duration_s)}` : dash],
        ["STANDARD", s ? `${s.succeeded_count}/${s.eligible_count} · ${duration(s.duration_s)}` : dash],
      ];
    }
    case "vendors":
      return t ? t.vendors.map(([v, n]) => [v, `${n} 台`] as [string, string]) : [["厂商", dash]];
    case "profiles":
      return [
        ["BASIC 命令", profileCmds("basic")],
        ["STANDARD 命令", profileCmds("standard")],
      ];
    case "parsers":
      return [
        ["接口", t ? num(t.ifTotal) : dash],
        ["温度", t ? `${t.sensors}` : dash],
        ["电源 / 风扇", t ? `${t.psuCount} / ${t.fanCount}` : dash],
        ["待确认", `${a?.counts?.parse_warning_devices ?? 0}`],
      ];
    case "storage":
      return [
        ["原始输出", t ? bytes(t.rawBytes) : dash],
        ["配置备份", t ? bytes(t.backupBytes) : dash],
        ["日期目录", `${deck.days.filter((d) => d.data_present).length}`],
      ];
    case "report":
      return [
        ["生成", a ? timeOf(a.generated_at) : dash],
        ["风险", `${a?.risks?.length ?? dash}`],
        ["建议", `${a?.recommendations?.length ?? dash}`],
      ];
    case "analysis": {
      const riskDevs = fleet ? riskDeviceCount(fleet) : null;
      return [
        ["健康设备率", typeof a?.healthy_rate === "number" ? `${a.healthy_rate}%` : dash],
        ["等级", a?.risk_level ? DAY_RISK_LABEL[a.risk_level] ?? a.risk_level : dash],
        ["风险设备", riskDevs !== null ? `${riskDevs}` : dash],
      ];
    }
    case "registration":
      return [["今日", deck.dayRow?.has_registration_xlsx ? "已生成" : deck.dayRow?.withheld_exports?.includes("registration.xlsx") ? "演示不发布" : "未生成"]];
    case "index":
      return [
        ["拂晓简报天数", `${reportDays}`],
        ["最早", deck.days.length ? deck.days[deck.days.length - 1].date.slice(5) : dash],
        ["最新", deck.latest?.slice(5) ?? dash],
      ];
    case "api":
      return [
        ["绑定", "127.0.0.1"],
        ["方法", "GET"],
        ["数据", deck.dataset.mode === "demo" ? (deck.dataset.kind === "sample" ? "SAMPLE" : "DEMO") : "LOCAL"],
      ];
    case "spa":
      return [
        ["模块", String(MODULES.length)],
        ["运行时", "NO NODE"],
      ];
    case "entry":
      return [
        ["锁定", "5 次 / 15 分钟"],
        ["会话", "最长 8 小时，闲置 2 小时"],
        ["端口", "443"],
      ];
    case "demo":
      return [
        ["模式", deck.dataset.mode === "demo" ? (deck.dataset.kind === "sample" ? "SAMPLE · FIXTURES" : "SANITIZED") : "本机 · 未启用"],
        ["截至", deck.dataset.last_day ?? dash],
      ];
    case "gate":
      return [
        ["锁定", "2 次 / 24H"],
        ["会话", "8H HMAC"],
      ];
    case "cloud":
      return [
        ["设备", `${deck.dataset.device_count ?? dash}`],
        ["采集", "NONE"],
      ];
    case "llm":
      return [
        ["级别", "摘要 · 日志"],
        ["配置级", "不收"],
        ["访问", "令牌 · 仅 aiom"],
      ];
    case "assist":
      return [
        ["时段", "每天 13:00 · 一轮"],
        ["日批", "不参与"],
      ];
    case "queue":
      return [
        ["重试", "最多 3 次"],
        ["过期", "7 天"],
      ];
    case "briefing":
      return [
        ["风险等级", "不改"],
        ["显示", "纯文本"],
      ];
    case "faultcard":
      return [
        ["每天", "最多 10 条"],
        ["命令", "只读 · 人工执行"],
      ];
    case "qa":
      return [
        ["范围", "平台 · 设计 · 设备"],
        ["准入", "按账号开通"],
        ["无资料", "回「无数据」"],
      ];
    default:
      return [];
  }
}

