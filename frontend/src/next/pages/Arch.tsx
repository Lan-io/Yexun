import { useEffect, useRef, useState, type CSSProperties } from "react";
import type { ArchNode } from "../../lib/archmap";
import wide from "../assets/arch-wide.webp";
import phone from "../assets/arch-phone.webp";
import { flowsOf, LIST, litOf, nodeOf, numberOf, PARTS, STEPS, type Part, type Scope } from "../lib/arch";
import { SPOTS } from "../lib/archStill";
import { canSpace } from "../lib/space";
import { Icon } from "../parts/Icon";
import { useStill } from "../parts/useStill";
import type { ArchScene } from "./arch/scene";
import { StepIcon } from "../parts/StepIcon";

/** How long one step of the night stays before the next. */
const STEP_MS = 5200;

/** "flat": no graphics card, no WebGL, the scene did not load, or the browser took it back. Then a picture taken in advance stands there. */
type Mode = "opening" | "space" | "flat";

/** LAN-257: the platform on three plates in space. The list holds the same components for keyboard, reader and phone. */
export function Arch() {
  const [scope, setScope] = useState<Scope>({ part: "all", step: -1 });
  const [playing, setPlaying] = useState(false);
  const [picked, setPicked] = useState<string | null>(null);
  const [mode, setMode] = useState<Mode>(() => (canSpace() ? "opening" : "flat"));
  const still = useStill();
  const frame = useRef<HTMLElement>(null);
  const holder = useRef<HTMLDivElement>(null);
  const names = useRef<HTMLDivElement>(null);
  const scene = useRef<ArchScene | null>(null);
  /** What was pressed to open the details, to go back there when they close. */
  const from = useRef<HTMLElement | null>(null);

  const pick = (id: string | null, by: HTMLElement | null) => {
    from.current = by;
    setPlaying(false);
    setPicked(id);
  };
  const close = () => {
    from.current?.focus();
    pick(null, null);
  };
  const choose = (part: Part) => {
    setPlaying(false);
    setPicked(null);
    setScope({ part, step: -1 });
  };
  const goTo = (step: number) => {
    setPlaying(false);
    setPicked(null);
    setScope({ part: "all", step: step === scope.step && !playing ? -1 : step });
  };
  // Pausing keeps the step that is on; going on starts from it.
  const play = () => {
    setPicked(null);
    setPlaying(!playing);
    setScope({ part: "all", step: Math.max(0, scope.step) });
  };

  const onPick = useRef(pick);
  useEffect(() => {
    onPick.current = pick;
  });

  // The scene is a part of its own: nobody loads it who does not come here, or whose computer cannot draw it.
  const [spacious] = useState(mode === "opening");
  useEffect(() => {
    if (!spacious) return;
    // A canvas that lost its context cannot be used again, so every opening brings its own.
    const canvas = document.createElement("canvas");
    canvas.tabIndex = 0;
    canvas.setAttribute("role", "application");
    canvas.setAttribute("aria-label", "立体架构图，方向键转动，加减号缩放，模块见后面的清单");
    holder.current!.prepend(canvas);
    let left = false;
    import("./arch/scene")
      .then(({ openScene }) => (left ? null : openScene(canvas, names.current!, (id) => onPick.current(id, canvas), () => setMode("flat"))))
      .then((opened) => {
        if (left) return opened?.dispose();
        scene.current = opened;
        setMode("space");
      })
      .catch(() => {
        if (!left) setMode("flat");
      });
    return () => {
      left = true;
      scene.current?.dispose();
      scene.current = null;
      canvas.remove();
    };
  }, [spacious]);

  useEffect(() => {
    if (mode !== "flat") return;
    scene.current?.dispose();
    scene.current = null;
    holder.current?.querySelector("canvas")?.remove();
  }, [mode]);
  useEffect(() => scene.current?.setStill(still), [mode, still]);
  useEffect(() => scene.current?.show({ scope, picked }), [mode, scope, picked]);

  useEffect(() => {
    if (!playing) return;
    const timer = window.setTimeout(() => {
      const next = scope.step + 1;
      if (next < STEPS.length) return setScope({ part: "all", step: next });
      setPlaying(false);
      setScope({ part: "all", step: -1 });
    }, STEP_MS);
    return () => window.clearTimeout(timer);
  }, [playing, scope]);

  useEffect(() => {
    if (!picked) return;
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") close();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  });

  const lit = litOf(scope, picked).nodes;
  return (
    <div className="arch-page" data-mode={mode}>
      <section className="arch pane on-dark" ref={frame} data-picked={picked !== null || undefined}>
        <h1>系统架构</h1>
        <div className="segments" role="group" aria-label="看哪一部分">
          {PARTS.map(([part, name]) => (
            <button key={part} type="button" aria-pressed={scope.step < 0 && scope.part === part} onClick={() => choose(part)}>
              {name}
            </button>
          ))}
        </div>
        <div className="arch-view" ref={holder}>
          {mode === "flat" && (
            <>
              {/* Only where the view in space was to be had: without a card nothing is missing here. */}
              {spacious && <p className="arch-flat">立体图没有打开，这是一张静态图。</p>}
              <div className="arch-still">
                <div>
                  <picture>
                    <source media="(max-width: 723px)" srcSet={phone} />
                    <img src={wide} alt="系统架构：夜间日批、本地 AI、云端演示三层，模块见下面的清单" />
                  </picture>
                  {/* For the pointer only, like the components in space: keyboard and readers have the list. */}
                  <div aria-hidden="true" data-narrowed={scope.part !== "all" || scope.step >= 0 || picked !== null || undefined}>
                    {Object.entries(SPOTS).map(([id, [x, y, px, py]]) => (
                      <button
                        key={id}
                        type="button"
                        tabIndex={-1}
                        title={nodeOf(id).title}
                        data-lit={lit.has(id) || undefined}
                        data-on={id === picked || undefined}
                        style={{ "--x": `${x}%`, "--y": `${y}%`, "--px": `${px}%`, "--py": `${py}%` } as CSSProperties}
                        onClick={(event) => pick(id === picked ? null : id, event.currentTarget)}
                      />
                    ))}
                  </div>
                </div>
              </div>
            </>
          )}
          {mode === "opening" && (
            <p className="note loading" role="status">
              正在打开架构图
            </p>
          )}
          <div className="arch-names" ref={names} aria-hidden="true" />
          {mode === "space" && (
            <div className="arch-zoom" role="group" aria-label="缩放">
              <button type="button" aria-label="放大" onClick={() => scene.current?.zoom(0.8)}>
                <Icon name="plus" />
              </button>
              <button type="button" aria-label="缩小" onClick={() => scene.current?.zoom(1.25)}>
                <Icon name="minus" />
              </button>
              <button type="button" aria-label="回到原位" onClick={() => scene.current?.home()}>
                <Icon name="fit" />
              </button>
            </div>
          )}
        </div>
        <Night step={scope.step} playing={playing} onPlay={play} onStep={goTo} />
        {picked && <Card key={picked} node={nodeOf(picked)} onPick={setPicked} onClose={close} />}
      </section>
      <nav className="arch-list" aria-label="模块清单">
        {LIST.map(({ part, name, stages }) => (
          <section key={part}>
            <h2>{name}</h2>
            {stages.map(({ stage, nodes }) => (
              <div key={stage}>
                {stage && <h3>{stage}</h3>}
                <ul>
                  {nodes.map((node) => (
                    <li key={node.id}>
                      <button
                        type="button"
                        aria-pressed={node.id === picked}
                        data-off={!lit.has(node.id) || undefined}
                        onFocus={(event) => event.currentTarget.matches(":focus-visible") && scene.current?.setHover(node.id)}
                        onBlur={() => scene.current?.setHover(null)}
                        onClick={(event) => {
                          pick(node.id === picked ? null : node.id, event.currentTarget);
                          if (node.id !== picked) bringIn(frame.current);
                        }}
                      >
                        <i className="num">{numberOf(node.id)}</i>
                        {node.title}
                      </button>
                    </li>
                  ))}
                </ul>
              </div>
            ))}
          </section>
        ))}
      </nav>
    </div>
  );
}

/** From the list on a phone up to the picture and the details, unless they are in sight. */
function bringIn(frame: HTMLElement | null): void {
  if (frame && frame.getBoundingClientRect().top < 0) frame.scrollIntoView({ block: "start" });
}

function Night({ step, playing, onPlay, onStep }: { step: number; playing: boolean; onPlay: () => void; onStep: (step: number) => void }) {
  const play = playing ? "暂停" : "播放一夜";
  return (
    <div className="arch-night" data-playing={playing || undefined} style={{ "--step": `${STEP_MS}ms` } as CSSProperties}>
      <button type="button" className="arch-play" onClick={onPlay} aria-label={play} title={play}>
        <Icon name={playing ? "pause" : "play"} />
      </button>
      <ol>
        {STEPS.map(({ key, name }, i) => (
          <li key={key} data-past={(step >= 0 && i < step) || undefined}>
            <button type="button" aria-pressed={i === step} onClick={() => onStep(i)}>
              <StepIcon step={key} />
              <span className="arch-step">
                <span>{name[0]}</span>
                {/^\w/.test(name[0]) && " "}
                <span>{name[1]}</span>
              </span>
            </button>
          </li>
        ))}
      </ol>
    </div>
  );
}

function Card({ node, onPick, onClose }: { node: ArchNode; onPick: (id: string) => void; onClose: () => void }) {
  const { from, to, both } = flowsOf(node.id);
  // The card is what was asked for: from the list, and from one component to the next.
  const title = useRef<HTMLHeadingElement>(null);
  useEffect(() => title.current?.focus({ preventScroll: true }), []);
  const flows = (
    [
      ["从哪里来", from],
      ["到哪里去", to],
      ["来回都走", both],
    ] as const
  ).filter(([, nodes]) => nodes.length > 0);
  return (
    <article className="arch-card">
      <h2 ref={title} tabIndex={-1}>
        {node.title}
      </h2>
      <button type="button" className="arch-close" aria-label="关闭" onClick={onClose}>
        <Icon name="close" />
      </button>
      <p>{node.role}</p>
      {node.lines && (
        <dl>
          {node.lines.map(([folder, note]) => (
            <div key={folder}>
              <dt>{folder}</dt>
              <dd>{note.replace(" · ", "、")}</dd>
            </div>
          ))}
        </dl>
      )}
      {flows.map(([name, nodes]) => (
        <div key={name}>
          <h3>{name}</h3>
          <ul>
            {nodes.map((other) => (
              <li key={other.id}>
                <button type="button" onClick={() => onPick(other.id)}>
                  {other.title}
                </button>
              </li>
            ))}
          </ul>
        </div>
      ))}
      <h3>代码位置</h3>
      <p className="arch-src">{node.src}</p>
    </article>
  );
}
