import { useCallback, useEffect, useMemo, useState, type MouseEvent } from "react";
import { useSearchParams } from "react-router";
import { api, useResource } from "../api/client";
import type { FleetPayload, TimelinePayload } from "../api/types";
import { Moon } from "../components/Moon";
import { YexunMark } from "../components/YexunMark";
import { YexunWordmark } from "../components/YexunWordmark";
import { dayChanges } from "../lib/changes";
import { weekday } from "../lib/format";
import { ledger } from "../lib/ledger";
import { useDeck } from "../state";
import { DeliveryScene } from "./DeliveryScene";
import { FleetScene } from "./FleetScene";
import { OverviewScene } from "./OverviewScene";
import { RisksScene } from "./RisksScene";
import { TrendScene } from "./TrendScene";
import { WALL_SCENES, buildShortNameMap, formatHM, parseSceneId } from "./model";
import "./wall.css";

interface StagePlacement {
  scale: number;
  left: number;
  top: number;
}

function computePlacement(): StagePlacement {
  if (typeof window === "undefined") {
    return { scale: 1, left: 0, top: 0 };
  }
  const vw = window.innerWidth;
  const vh = window.innerHeight;
  const scale = Math.min(vw / 1920, vh / 1080);
  const left = Math.floor((vw - 1920 * scale) / 2);
  const top = Math.floor((vh - 1080 * scale) / 2);
  return { scale, left, top };
}

/** Free height for a scene; the locked stage has no footer. */
const BODY = { open: 780, locked: 848 };

export default function Wall() {
  const {
    date,
    dataset,
    days,
    daysLoading,
    daysError,
    retryDays,
    hasValidDateParam,
    dateReady,
    dayRow,
  } = useDeck();

  const [searchParams, setSearchParams] = useSearchParams();
  const sceneId = parseSceneId(searchParams.get("scene"));
  const sceneIndex = WALL_SCENES.findIndex((s) => s.id === sceneId);
  const activeScene = WALL_SCENES[sceneIndex] ?? WALL_SCENES[0];
  const locked = searchParams.get("lock") === "1";

  const [helpOpen, setHelpOpen] = useState(false);
  const [placement, setPlacement] = useState<StagePlacement>(computePlacement);

  const fleet = useResource<FleetPayload>(dateReady ? api.fleet(date) : null);
  const timeline = useResource<TimelinePayload>(dateReady ? api.timeline(date, 14) : null);

  useEffect(() => {
    const update = () => setPlacement(computePlacement());
    window.addEventListener("resize", update);
    const vv = window.visualViewport;
    vv?.addEventListener("resize", update);
    return () => {
      window.removeEventListener("resize", update);
      vv?.removeEventListener("resize", update);
    };
  }, []);

  const goTo = useCallback(
    (index: number) => {
      if (locked) return;
      const target = WALL_SCENES[(index + WALL_SCENES.length) % WALL_SCENES.length];
      const next = new URLSearchParams(searchParams);
      next.set("scene", target.id);
      setSearchParams(next, { replace: true });
    },
    [locked, searchParams, setSearchParams],
  );

  // Error priority & targeted retry:
  // 1) daysError blocks only when URL has no valid ?date=
  // 2) fleet.error
  // 3) timeline.error on trend scene
  const blockingDaysError = !hasValidDateParam ? daysError : null;
  const activeError =
    blockingDaysError ??
    fleet.error ??
    (sceneId === "trend" ? timeline.error : null);

  const retryActiveError = useCallback(() => {
    if (blockingDaysError) {
      retryDays();
    } else if (fleet.error) {
      fleet.retry();
    } else if (sceneId === "trend" && timeline.error) {
      timeline.retry();
    }
  }, [blockingDaysError, retryDays, fleet, sceneId, timeline]);

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.ctrlKey || e.metaKey || e.altKey) return;
      const k = e.key;
      const lower = k.toLowerCase();

      if (lower === "h" || k === "?") {
        e.preventDefault();
        setHelpOpen((prev) => !prev);
        return;
      }
      if (k === "Escape") {
        setHelpOpen(false);
        return;
      }
      if (lower === "f") {
        e.preventDefault();
        try {
          if (document.fullscreenElement) {
            document.exitFullscreen().catch(() => {});
          } else {
            document.documentElement.requestFullscreen?.().catch(() => {});
          }
        } catch {
          // silent per spec
        }
        return;
      }
      if (lower === "r" && activeError) {
        e.preventDefault();
        retryActiveError();
        return;
      }
      if (locked) return;

      if (k === "ArrowRight" || k === "PageDown" || k === " ") {
        if (e.repeat) return;
        e.preventDefault();
        goTo(sceneIndex + 1);
      } else if (k === "ArrowLeft" || k === "PageUp") {
        if (e.repeat) return;
        e.preventDefault();
        goTo(sceneIndex - 1);
      } else if (/^[1-5]$/.test(k)) {
        if (e.repeat) return;
        goTo(Number(k) - 1);
      }
    };

    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [locked, sceneIndex, goTo, activeError, retryActiveError]);

  const onViewportClick = useCallback(
    (e: MouseEvent<HTMLDivElement>) => {
      const target = e.target as HTMLElement | null;
      if (helpOpen) {
        if (!target?.closest(".wall-help")) {
          setHelpOpen(false);
        }
        return;
      }
      if (locked) return;
      if (target?.closest(".wall-foot, .wall-help, button")) return;
      const vw = window.innerWidth;
      if (vw <= 0) return;
      const ratio = e.clientX / vw;
      if (ratio > 2 / 3) goTo(sceneIndex + 1);
      else if (ratio < 1 / 3) goTo(sceneIndex - 1);
    },
    [helpOpen, locked, goTo, sceneIndex],
  );

  const shortNames = useMemo(
    () => buildShortNameMap(fleet.data?.devices ?? []),
    [fleet.data?.devices],
  );

  const groups = useMemo(() => {
    const f = fleet.data;
    return f?.analysis ? ledger(dayChanges(f.analysis, f.devices, f.holds?.items), f.analysis) : [];
  }, [fleet.data]);

  const latestAnalysisDay = useMemo(
    () => days.find((d) => d.has_analysis)?.date ?? null,
    [days],
  );

  const isLoading =
    (!hasValidDateParam && daysLoading) ||
    (!activeError && (!dateReady || (fleet.loading && !fleet.data))) ||
    (!activeError && sceneId === "trend" && timeline.loading && !timeline.data);

  const generatedHM = formatHM(fleet.data?.analysis?.generated_at);

  const height = locked ? BODY.locked : BODY.open;
  let body = null;
  if (activeError) {
    body = (
      <div className="wall-state" role="alert">
        <p>数据没有读到</p>
        <span>{activeError.message}</span>
        <span>
          按 <kbd>R</kbd> 再读一次
        </span>
      </div>
    );
  } else if (!isLoading && fleet.data) {
    if (!fleet.data.analysis) {
      body = (
        <div className="wall-state">
          <Moon share={null} size={236} />
          <p>这一夜没有简报</p>
          {latestAnalysisDay && <span>最近一份是 {latestAnalysisDay}</span>}
        </div>
      );
    } else if (sceneId === "overview") {
      body = <OverviewScene fleet={fleet.data} groups={groups} />;
    } else if (sceneId === "fleet") {
      body = <FleetScene fleet={fleet.data} groups={groups} shortNames={shortNames} height={height} />;
    } else if (sceneId === "risks") {
      body = <RisksScene groups={groups} height={height} />;
    } else if (sceneId === "trend" && timeline.data) {
      body = <TrendScene timeline={timeline.data} date={date} />;
    } else if (sceneId === "delivery") {
      body = <DeliveryScene fleet={fleet.data} dayRow={dayRow} />;
    }
  }

  return (
    <div className="wall-viewport" onClick={onViewportClick}>
      <div
        className="wall-stage"
        data-scene={sceneId}
        data-locked={locked || undefined}
        style={{
          left: `${placement.left}px`,
          top: `${placement.top}px`,
          transform: `scale(${placement.scale})`,
        }}
      >
        <div className="wall-frame">
          <header className="wall-top">
            <YexunMark size={44} />
            <YexunWordmark height={30} />
            <h1>{activeScene.name}</h1>
            <p>
              {dataset.mode === "demo" && <span className="wall-demo">{dataset.kind === "sample" ? "示例数据，不是现场" : "演示数据，已脱敏"}</span>}
              {(hasValidDateParam || dateReady) && (
                <b>
                  {date} {weekday(date)}
                </b>
              )}
              {generatedHM !== "—" && <span>简报 {generatedHM} 生成</span>}
            </p>
          </header>

          <main className="wall-main">{body}</main>

          {!locked && (
            <footer className="wall-foot">
              {WALL_SCENES.map((s, idx) => (
                <button
                  key={s.id}
                  type="button"
                  aria-current={s.id === sceneId || undefined}
                  onClick={(ev) => {
                    ev.stopPropagation();
                    goTo(idx);
                  }}
                >
                  {s.name}
                </button>
              ))}
              <span>
                <kbd>H</kbd> 操作说明
              </span>
            </footer>
          )}
        </div>

        {helpOpen ? (
          <div className="wall-help" role="dialog" aria-label="展示模式操作说明">
            <h2>展示模式怎么用</h2>
            <ul>
              <li>
                <kbd>→</kbd> <kbd>PgDn</kbd>{" "}
                <kbd>空格</kbd> 下一屏，<kbd>←</kbd>{" "}
                <kbd>PgUp</kbd> 上一屏。翻页笔可直接用，也可点击画面左右两侧翻页。
              </li>
              <li>
                <kbd>1</kbd>–<kbd>5</kbd> 直接跳到某一屏，
                <kbd>F</kbd> 切换全屏，<kbd>H</kbd> /{" "}
                <kbd>Esc</kbd> 关闭说明。
              </li>
              <li>
                多块屏一起放：每块屏开一个窗口，地址里加参数锁定一屏，例如{" "}
                <code>/wall?scene=fleet&amp;lock=1</code>。锁定后没有页脚，也不翻页。
              </li>
              <li>不会自己翻页。</li>
            </ul>
          </div>
        ) : null}
      </div>
    </div>
  );
}
