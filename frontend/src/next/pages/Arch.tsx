import { useEffect, useRef, useState, type CSSProperties } from "react";
import type { ArchNode } from "../../lib/archmap";
import wide from "../assets/arch-wide.webp";
import phone from "../assets/arch-phone.webp";
import { flowsOf, LIST, litOf, nodeOf, numberOf, PARTS, STEPS, type Part, type Scope } from "../lib/arch";
import { Icon } from "../parts/Icon";
import { useStill } from "../parts/useStill";
import type { ArchScene } from "./arch/scene";

/** How long one step of the night stays before the next. */
const STEP_MS = 5200;

/** "flat": no WebGL, the scene did not load, or the browser took it back. Then a picture taken in advance stands there. */
type Mode = "opening" | "space" | "flat";

/** LAN-257: the platform on three plates in space. The list holds the same components for keyboard, reader and phone. */
export function Arch() {
  const [scope, setScope] = useState<Scope>({ part: "all", step: -1 });
  const [playing, setPlaying] = useState(false);
  const [picked, setPicked] = useState<string | null>(null);
  const [mode, setMode] = useState<Mode>("opening");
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
  const play = () => {
    setPicked(null);
    setPlaying(!playing);
    setScope({ part: "all", step: playing ? -1 : 0 });
  };

  const onPick = useRef(pick);
  useEffect(() => {
    onPick.current = pick;
  });

  // The scene is a part of its own: nobody loads it who does not come here.
  useEffect(() => {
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
  }, []);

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
              <p className="arch-flat">立体图没有打开，这是一张静态图。</p>
              <picture>
                <source media="(max-width: 723px)" srcSet={phone} />
                <img src={wide} alt="系统架构：夜间日批、本地 AI、云端演示三层，模块见下面的清单" />
              </picture>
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
  const list = useRef<HTMLOListElement>(null);
  // On a phone the steps are wider than the screen: the current one comes into sight, the page stays.
  useEffect(() => {
    const row = list.current;
    const item = row?.children[step] as HTMLElement | undefined;
    if (row && item) row.scrollLeft = item.offsetLeft - row.offsetLeft - 12;
  }, [step]);
  return (
    <div className="arch-night" data-playing={playing || undefined} style={{ "--step": `${STEP_MS}ms` } as CSSProperties}>
      <button type="button" className="btn white" onClick={onPlay} aria-label={playing ? "停止播放" : "播放一夜"}>
        <Icon name={playing ? "stop" : "play"} />
        <span>{playing ? "停止" : "播放一夜"}</span>
      </button>
      <ol ref={list}>
        {STEPS.map(({ at, name }, i) => (
          <li key={name}>
            <button type="button" aria-pressed={i === step} data-past={(playing && i < step) || undefined} onClick={() => onStep(i)}>
              <span className="num">{at}</span> <span>{name}</span>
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
