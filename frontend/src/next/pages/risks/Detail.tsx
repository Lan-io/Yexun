import { useEffect, useMemo, useRef, type ReactNode } from "react";
import { Link } from "react-router";
import { api, useResource } from "../../../api/client";
import type { AssistPayload, DevicePayload, FleetPayload, RiskNight, RiskNightsPayload, RiskRow, TimelinePayload } from "../../../api/types";
import { faultGuideKey, faultGuideView } from "../../../lib/assist";
import { codeLabel } from "../../../lib/status";
import { monthDay } from "../../lib/dates";
import { bandsOf, riskBand, type Night } from "../../lib/nights";
import { rank } from "../../lib/overview";
import { buildPanel, type Part } from "../../lib/panel";
import { ageText, basisFacts, evidence, type RiskItem } from "../../lib/risks";
import { HOME } from "../../lib/sections";
import { CopyButton } from "../../parts/CopyButton";
import { HoldButton, type HoldAsk } from "../../parts/HoldDialog";
import { Icon } from "../../parts/Icon";
import { Missing } from "../../parts/Notes";
import { Nights } from "../../parts/Nights";
import { PartIcon } from "../../parts/PartIcon";
import { Severity } from "../../parts/Severity";
import { useNext } from "../../state";

/** One risk: its nights, impact, advice, the parts beside it, what it was judged by and the guidance. */
export function Detail({ item, onHold }: { item: RiskItem; onHold: ((ask: HoldAsk) => void) | null }) {
  const { word } = useNext();
  const { row, line } = item;
  const nights = useRiskNights(item.deviceId, item.code);
  const before = usePrevious(item);
  const place = `${item.name}（${item.ip}）`;
  return (
    <Frame level={item.level} title={`${place}${item.text}`} deviceId={item.deviceId} hold={onHold && line && <HoldButton line={line} place={place} onAsk={onHold} />}>
      {nights.error ? (
        <Missing what="这条风险的 30 夜" error={nights.error} onRetry={nights.retry} />
      ) : (
        <Band nights={nights} held={line?.held ?? false} />
      )}
      <p className="risk-cap">
        <span>{nights.band && nights.dates.length ? monthDay(nights.dates[0]) : ""}</span>
        <span>{ageText(item, nights.known, word)}</span>
      </p>
      {!line && <p className="risk-gone">{word}的简报里没有这条风险。</p>}
      {(row.impact || row.recommendation) && (
        <div className="risk-two">
          <Said title="影响" text={row.impact} />
          <Said title="建议" text={row.recommendation} />
        </div>
      )}
      {(item.code === "env_fan_fault" || item.code === "env_power_fault") && line && <Siblings deviceId={item.deviceId} kind={item.code === "env_fan_fault" ? "fan" : "power"} />}
      {line && <Basis row={row} />}
      {before.row && <Basis row={before.row} day={before.day} />}
      {line && <Guide deviceId={item.deviceId} code={item.code} />}
    </Frame>
  );
}

function Basis({ row, day }: { row: RiskRow; day?: string | null }) {
  const facts = basisFacts(row);
  return (
    <>
      <h2>{day ? `${monthDay(day)}的判定依据` : "判定依据"}</h2>
      <div className="source">
        {evidence(row).map((text) => (
          <div key={text}>{text}</div>
        ))}
      </div>
      {facts.length > 0 && (
        <dl className="facts">
          {facts.map(([name, text]) => (
            <div key={name}>
              <dt>{name}</dt>
              <dd>{text}</dd>
            </div>
          ))}
        </dl>
      )}
    </>
  );
}

/** A recovered risk is only a name in this report; what it was judged by is in the one before. */
function usePrevious(item: RiskItem): { row: RiskRow | null; day: string | null } {
  const { fleet } = useNext();
  const day = item.line ? null : (fleet.data?.analysis?.trend?.previous_date ?? null);
  const loaded = useResource<DevicePayload>(day ? api.device(item.deviceId, day) : null);
  const device = day && loaded.data?.date === day && loaded.data.card.device_id === item.deviceId ? loaded.data : null;
  const same = device?.analysis.risks?.filter((risk) => risk.code === item.code) ?? [];
  return { row: same.find((risk) => risk.problem === item.row.problem) ?? same[0] ?? null, day };
}

/** An address of a risk that this night does not have: says why, and still shows its nights. */
export function Absent({ at, fleet, lost }: { at: string; fleet: FleetPayload; /** Known from the night before. */ lost: RiskItem | undefined }) {
  const { end, word } = useNext();
  const [deviceId, code = ""] = at.split("/");
  const card = fleet.devices.find((item) => item.device_id === deviceId);
  const nights = useRiskNights(deviceId, code.replace(/~\d+$/, ""));
  const last = nights.known?.[nights.known.length - 1]?.state;
  const when = end === "昨夜" ? word : end;
  return (
    <Frame
      level={lost?.level ?? ""}
      title={`${card ? `${card.hostname ?? deviceId}（${card.management_ip ?? "—"}）` : `${deviceId} `}${lost?.text ?? codeLabel(code.replace(/~\d+$/, ""))}`}
      deviceId={card ? deviceId : null}
    >
      <p className="risk-gone">
        {!card ? "设备清单里没有这台设备。" : last === "not_collected" ? `${when}没有采到这台设备，不知道这个问题还在不在。` : last === "not_evaluated" ? `${when}没有读出这一项，不知道这个问题还在不在。` : `${when}的简报里没有这条风险。`}
      </p>
      {card && nights.known?.some((night) => night.state === "present") && (
        <>
          <Band nights={nights} held={false} />
          <p className="risk-cap">
            <span>{nights.dates.length ? monthDay(nights.dates[0]) : ""}</span>
            <span>{end}</span>
          </p>
        </>
      )}
    </Frame>
  );
}

function Frame({ level, title, deviceId, hold, children }: { level: string; title: string; deviceId: string | null; hold?: ReactNode; children: ReactNode }) {
  const { link } = useNext();
  const box = useRef<HTMLElement>(null);
  const head = useRef<HTMLHeadingElement>(null);
  useEffect(() => {
    // Chosen further down the list: the risk starts at its top. On a phone the list is gone by now.
    if (box.current && box.current.getBoundingClientRect().top < 0) box.current.scrollIntoView({ block: "start" });
    if (document.activeElement === document.body && window.matchMedia("(max-width: 900px)").matches) head.current?.focus({ preventScroll: true });
  }, []);
  return (
    <article className="risk" ref={box}>
      <Link className="btn small risk-back" to={link(`${HOME}/risks`)}>
        <Icon name="left" />
        返回列表
      </Link>
      {rank(level) < 4 && <Severity level={level} />}
      <h1 ref={head} tabIndex={-1}>
        {title}
      </h1>
      <div className="risk-acts">
        {deviceId && (
          <Link className="btn main" to={link(`${HOME}/device/${encodeURIComponent(deviceId)}`)}>
            查看设备
          </Link>
        )}
        {hold}
      </div>
      {children}
    </article>
  );
}

function Said({ title, text }: { title: string; text: string | undefined }) {
  return (
    <div>
      <h2>{title}</h2>
      <p>{text || "—"}</p>
    </div>
  );
}

interface RiskNights {
  /** As the server tells them; null until known. */
  known: RiskNight[] | null;
  band: Night[] | null;
  dates: string[];
  error: Error | null;
  retry: () => void;
}

function useRiskNights(deviceId: string, code: string): RiskNights {
  const { date, firstDay } = useNext();
  const risks = useResource<RiskNightsPayload>(date ? api.deviceRisks(deviceId, date, 30) : null);
  const timeline = useResource<TimelinePayload>(date ? api.timeline(date, 30) : null);
  return useMemo(() => {
    const data = risks.data?.device_id === deviceId && risks.data.end === date ? risks.data : null;
    const known = data ? (data.risks.find((risk) => risk.code === code)?.nights ?? null) : null;
    const device = timeline.data ? bandsOf(timeline.data, firstDay).find((band) => band.device_id === deviceId)?.nights : undefined;
    return {
      known,
      band: known && device?.length === known.length ? riskBand(known, device, code) : null,
      dates: known?.map((night) => night.date) ?? [],
      error: risks.error ?? timeline.error,
      retry: () => {
        risks.retry();
        timeline.retry();
      },
    };
  }, [risks, timeline, deviceId, code, date, firstDay]);
}

function Band({ nights, held }: { nights: RiskNights; held: boolean }) {
  const { end } = useNext();
  return <div className="risk-nights">{nights.band && <Nights nights={nights.band} dates={nights.dates} end={end} held={held} single />}</div>;
}

/** The other fans or power supplies of the device, so that one look says how many are left. */
function Siblings({ deviceId, kind }: { deviceId: string; kind: Part["kind"] }) {
  const { date } = useNext();
  const loaded = useResource<DevicePayload>(date ? api.device(deviceId, date) : null);
  const device = loaded.data?.card.device_id === deviceId && loaded.data.date === date ? loaded.data : null;
  const parts = useMemo(() => {
    if (!device) return [];
    return buildPanel(device, new Map()).units.flatMap((unit) => {
      const number = /^\d+/.exec(unit.label)?.[0];
      return unit.parts.filter((part) => part.kind === kind).map((part) => ({ ...part, key: `${unit.key} ${part.key}`, name: number ? `${number}/${part.name}` : part.name }));
    });
  }, [device, kind]);
  const title = kind === "fan" ? "同机风扇" : "同机电源";
  if (loaded.error) return <Missing what={title} error={loaded.error} onRetry={loaded.retry} />;
  if (!parts.length) return null;
  return (
    <>
      <h2>{title}</h2>
      <div className="parts risk-parts">
        <ul>
          {parts.map((part) => (
            <li key={part.key} data-state={part.state} title={part.detail || undefined}>
              <PartIcon part={part} />
              <span>{part.name}</span>
              <span>{part.text}</span>
            </li>
          ))}
        </ul>
      </div>
    </>
  );
}

/** 故障指导: text of the local model, as plain text. Commands passed the read-only check on the server. */
function Guide({ deviceId, code }: { deviceId: string; code: string }) {
  const { date } = useNext();
  const assist = useResource<AssistPayload>(date ? api.assist(date) : null);
  const payload = assist.data?.day === date ? assist.data : null;
  const view = faultGuideView(payload, deviceId, code);
  const guide = payload?.fault_guides?.[faultGuideKey(deviceId, code)];
  if (assist.error) return <Missing what="故障指导" error={assist.error} onRetry={assist.retry} />;
  if (!view.show || !guide) return null;
  const commands = guide.commands ?? [];
  return (
    <section className="guide" aria-label="故障指导">
      <header>
        <h2>故障指导</h2>
        <span>AI 解读 · 仅供参考</span>
        {view.since && <span>{monthDay(guide.from_day)}生成，风险未变</span>}
      </header>
      {view.note ? (
        <p className="quiet">{view.note}。</p>
      ) : (
        <>
          <h3>可能原因</h3>
          <ul>
            {(guide.causes ?? []).map((text) => (
              <li key={text}>{text}</li>
            ))}
          </ul>
          <h3>排查步骤</h3>
          <ol>
            {(guide.steps ?? []).map((text) => (
              <li key={text}>{text}</li>
            ))}
          </ol>
          {commands.length > 0 && (
            <>
              <h3>排查命令，人工登录执行</h3>
              <ul className="commands">
                {commands.map((row) => (
                  <li key={`${row.device_id} ${row.command}`}>
                    <b>{row.hostname}</b>
                    <code>{row.command}</code>
                    <CopyButton text={row.command} />
                  </li>
                ))}
              </ul>
            </>
          )}
        </>
      )}
    </section>
  );
}
