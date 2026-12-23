import { useState, type CSSProperties } from "react";
import { AI_BAND, DEMO_BAND, EDGES, layerOf, NODES, pathD, STAGES, VIEW_H, type ArchNode, type Layer } from "../../lib/archmap";
import { flowsOf, FOLDER_NOTE, layerOfEdge, LAYERS, MAP, nodeOf, pickFor, stagesOf } from "../lib/arch";

const percent = (value: number, whole: number) => `${((value / whole) * 100).toFixed(3)}%`;

/** LAN-211 in the new cockpit: devices on the left, the cockpit on the right. On a phone the same parts as a list. */
export function Arch() {
  const [layer, setLayer] = useState<Layer | "">("");
  const [picked, setPicked] = useState("storage");
  const onLayer = (next: Layer | "") => {
    setLayer(next);
    setPicked((was) => pickFor(next, was));
  };
  return (
    <>
      <header className="page-head arch-head">
        <div>
          <h1>系统架构</h1>
          <p className="arch-how">夜间日批从左到右，粗线是主线，虚线是查命令表或部署同一套代码。</p>
        </div>
        <div className="segments" role="group" aria-label="按部分筛选">
          {([["", "全部"], ...LAYERS] as const).map(([key, name]) => (
            <button key={key} type="button" aria-pressed={layer === key} onClick={() => onLayer(key)}>
              {name}
            </button>
          ))}
        </div>
      </header>
      <Drawing layer={layer} picked={picked} onPick={setPicked} />
      <div className="arch-detail" aria-live="polite">
        <h2>{nodeOf(picked).title}</h2>
        <About node={nodeOf(picked)} />
      </div>
      <div className="arch-list">
        {LAYERS.filter(([key]) => !layer || layer === key).map(([key, name]) => (
          <section key={key}>
            <h2>{name}</h2>
            {stagesOf(key).map(({ stage, nodes }) => (
              <div key={stage} className="arch-stage">
                <h3>{stage}</h3>
                <div>
                  {nodes.map((node) => (
                    <details key={node.id}>
                      <summary>{node.title}</summary>
                      <About node={node} />
                    </details>
                  ))}
                </div>
              </div>
            ))}
          </section>
        ))}
      </div>
    </>
  );
}

function Drawing({ layer, picked, onPick }: { layer: Layer | ""; picked: string; onPick: (id: string) => void }) {
  const { w, cols, boxes, paths } = MAP;
  const off = (of: Layer) => (layer !== "" && layer !== of) || undefined;
  const place = ({ x, y, w: width, h }: { x: number; y: number; w: number; h: number }): CSSProperties => ({
    left: percent(x, w),
    top: percent(y, VIEW_H),
    width: percent(width, w),
    height: percent(h, VIEW_H),
  });
  const hot = (edge: { from: string; to: string }) => edge.from === picked || edge.to === picked;
  return (
    <div className="arch-map" role="group" aria-label="系统架构图">
      {STAGES.map((stage, i) => (
        <span key={stage.name} className="arch-stage-name" style={{ left: percent(cols[i], w) }}>
          {stage.name}
        </span>
      ))}
      {([[AI_BAND, "本地 AI"], [DEMO_BAND, "云端演示"]] as const).map(([band, name]) => (
        <div key={name} className="arch-band" style={{ top: percent(band.y, VIEW_H), height: percent(band.h, VIEW_H) }}>
          {name}
        </div>
      ))}
      <svg viewBox={`0 0 ${w} ${VIEW_H}`} preserveAspectRatio="none" aria-hidden="true">
        {/* Lines of the selected component last, so nothing is drawn over them. */}
        {[...EDGES].sort((a, b) => Number(hot(a)) - Number(hot(b))).map((edge) => (
          <path
            key={edge.id}
            d={pathD(paths[edge.id])}
            data-main={edge.main}
            data-dashed={edge.kind === "lookup" || edge.kind === "mirror" || undefined}
            data-hot={hot(edge) || undefined}
            data-off={off(layerOfEdge(edge))}
          />
        ))}
      </svg>
      {NODES.map((node) => (
        <button
          key={node.id}
          type="button"
          className="arch-node"
          style={place(boxes[node.id])}
          aria-pressed={node.id === picked}
          data-off={off(layerOf(node))}
          onClick={() => onPick(node.id)}
        >
          <b>{node.title}</b>
          {node.lines?.map(([folder, note]) => (
            <span key={folder}>
              <code>{folder}</code>
              {FOLDER_NOTE[folder] ?? note}
            </span>
          ))}
        </button>
      ))}
    </div>
  );
}

function About({ node }: { node: ArchNode }) {
  const { from, to, both } = flowsOf(node.id);
  const flows = [
    ["来自", from],
    ["送到", to],
    ["双向", both],
  ] as const;
  return (
    <>
      <p>{node.role}</p>
      <dl>
        <div>
          <dt>位置</dt>
          <dd className="mono">{node.src}</dd>
        </div>
        {flows.map(
          ([name, titles]) =>
            titles.length > 0 && (
              <div key={name}>
                <dt>{name}</dt>
                <dd>{titles.join("、")}</dd>
              </div>
            ),
        )}
      </dl>
    </>
  );
}
