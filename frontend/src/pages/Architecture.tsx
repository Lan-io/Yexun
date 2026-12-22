import { useMemo, useState } from "react";
import type { CSSProperties, ReactNode } from "react";
import { api, useResource } from "../api/client";
import type { FleetPayload } from "../api/types";
import { SystemMap } from "../components/about/SystemMap";
import { nodeFacts } from "../components/about/facts";
import { useNarrow } from "../components/Sheet";
import { Shell } from "../components/Shell";
import { Sky } from "../components/Sky";
import { EDGES, NODES, PHASES, STAGES, type ArchNode, type PhaseKey, layerOf } from "../lib/archmap";
import { fleetTotals } from "../lib/fleet";
import { useDeck } from "../state";

const LINES = [
  ["main", "数据主线"],
  ["data", "数据"],
  ["control", "调度"],
  ["lookup", "查表"],
  ["mirror", "同一份代码"],
] as const;

/** The part that explains an hour best; it is picked together with the hour. */
const LEAD: Record<PhaseKey, string> = { collect: "collect", report: "report", registry: "registration", serve: "spa", assist: "assist", demo: "demo" };

/** 关于夜巡: what runs when, which parts take part, and what each of them never does. */
export default function Architecture() {
  const deck = useDeck();
  const fleet = useResource<FleetPayload>(api.fleet(deck.date)).data;
  // Below this width the names on the map would be too small to read.
  const cards = useNarrow("(max-width: 1239px)");
  const [step, setStep] = useState(0);
  const [picked, setPicked] = useState("collect");
  const totals = useMemo(() => (fleet ? fleetTotals(fleet) : null), [fleet]);
  const phase = PHASES[step].key;
  const detail = (id: string) => {
    const node = NODES.find((n) => n.id === id) ?? NODES[0];
    return <Detail node={node} facts={nodeFacts(node.id, fleet, totals, deck)} />;
  };
  return (
    <Shell crumbs={[{ label: "关于夜巡" }]}>
      <div className="yx-about">
        <Sky title="关于夜巡，每个时段在做什么">
          <Hours
            step={step}
            onStep={(i) => {
              setStep(i);
              setPicked(LEAD[PHASES[i].key]);
            }}
          />
        </Sky>
        <div className="yx-about-top">
          <p>
            <b>对设备只读</b>
            <b>日批不调用模型</b>
            <b>只用非联网的本地模型</b>
          </p>
          {!cards && (
            <p className="yx-lines-legend">
              {LINES.map(([kind, name]) => (
                <span key={kind}>
                  <svg width="30" height="8" aria-hidden="true">
                    <path className="yx-edge" data-on="" data-kind={kind === "main" ? "data" : kind} data-main={kind === "main" || undefined} d="M0 4H30" />
                  </svg>
                  {name}
                </span>
              ))}
            </p>
          )}
        </div>
        {cards ? (
          <Cards phase={phase} detail={detail} />
        ) : (
          <>
            <SystemMap phase={phase} step={step} picked={picked} onPick={setPicked} />
            {detail(picked)}
          </>
        )}
      </div>
    </Shell>
  );
}

const FLOOR = 11;
const PANES = 5;

/** A house per hour with a storey per part at work. The lamp stands at the chosen one. */
function Hours({ step, onStep }: { step: number; onStep: (i: number) => void }) {
  return (
    <div className="yx-hours" role="group" aria-label="选一个时段" style={{ "--at": step, "--n": PHASES.length } as CSSProperties}>
      {PHASES.map((p, i) => {
        const floors = NODES.filter((n) => n.phases.includes(p.key)).length;
        const panes = Array.from({ length: floors * PANES }, (_, k) => `M${5 + (k % PANES) * 10} ${5 + Math.floor(k / PANES) * FLOOR}h7v7h-7z`).join("");
        return (
          <button key={p.name} type="button" aria-pressed={i === step} aria-label={`${p.name}，${p.at}，${floors} 个部件`} onClick={() => onStep(i)}>
            <svg width="57" height={floors * FLOOR + 5} aria-hidden="true">
              <defs>
                <linearGradient id={`hour${i}`} x1="0" y1="0" x2="0" y2="1">
                  <stop offset="0" stopColor="#172135" />
                  <stop offset="1" stopColor="#0c121d" />
                </linearGradient>
              </defs>
              <rect width="57" height="100%" fill={`url(#hour${i})`} />
              <path className="yx-rim" d={`M0 0h57v1H1v${floors * FLOOR + 4}H0z`} />
              <path className="yx-panes" d={panes} />
            </svg>
            <span>
              {p.name} <small>{p.at}</small>
            </span>
          </button>
        );
      })}
      <i className="yx-hours-lamp" aria-hidden="true" />
    </div>
  );
}

/** Where a part's data comes from and goes to; a question and its answer count both ways. */
function flowsOf(id: string): { up: string[]; down: string[] } {
  const title = (x: string) => NODES.find((n) => n.id === x)?.title ?? x;
  const uniq = (list: string[]) => [...new Set(list)];
  return {
    up: uniq(EDGES.filter((e) => e.to === id || (e.both && e.from === id)).map((e) => title(e.to === id ? e.from : e.to))),
    down: uniq(EDGES.filter((e) => e.from === id || (e.both && e.to === id)).map((e) => title(e.from === id ? e.to : e.from))),
  };
}

function Detail({ node, facts }: { node: ArchNode; facts: [string, string][] }) {
  const { up, down } = flowsOf(node.id);
  return (
    <section className="yx-part-detail" aria-label={node.title} aria-live="polite">
      <div>
        <h2>{node.title}</h2>
        <p className="yx-part-src">{node.src}</p>
      </div>
      <div>
        <p>{node.role}</p>
        <dl className="yx-part-flow">
          {up.length > 0 && (
            <div>
              <dt>上游</dt>
              <dd>{up.join("、")}</dd>
            </div>
          )}
          {down.length > 0 && (
            <div>
              <dt>下游</dt>
              <dd>{down.join("、")}</dd>
            </div>
          )}
        </dl>
      </div>
      <dl className="yx-part-facts">
        {facts.map(([k, v]) => (
          <div key={k}>
            <dt>{k}</dt>
            <dd>{v}</dd>
          </div>
        ))}
      </dl>
    </section>
  );
}

/** Narrow windows: the same parts as lists, stage after stage. */
function Cards({ phase, detail }: { phase: PhaseKey; detail: (id: string) => ReactNode }) {
  const [open, setOpen] = useState<string | null>(null);
  const groups = [
    ...STAGES.map((s, i) => ({ name: s.name, note: "", nodes: NODES.filter((n) => layerOf(n) === "main" && n.c === i) })),
    { name: "本地 AI", note: "不进日批，仅供参考", nodes: NODES.filter((n) => layerOf(n) === "ai") },
    { name: "云端演示", note: "只用脱敏数据，不连现场", nodes: NODES.filter((n) => layerOf(n) === "demo") },
  ];
  return (
    <div className="yx-stages-list">
      {groups.map((g) => (
        <section key={g.name}>
          <h2>
            {g.name} {g.note && <small>{g.note}</small>}
          </h2>
          <ul>
            {[...g.nodes]
              .sort((a, b) => (typeof a.r === "number" && typeof b.r === "number" ? a.r - b.r : a.c - b.c))
              .map((n) => (
                <li key={n.id} data-active={n.phases.includes(phase) || undefined}>
                  <button type="button" aria-expanded={open === n.id} onClick={() => setOpen(open === n.id ? null : n.id)}>
                    <b>{n.title}</b>
                    <span>{n.sub}</span>
                  </button>
                  {open === n.id && detail(n.id)}
                </li>
              ))}
          </ul>
        </section>
      ))}
    </div>
  );
}
