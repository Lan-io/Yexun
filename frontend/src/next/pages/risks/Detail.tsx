import { useEffect, useMemo, useRef, type ReactNode } from "react";
import { Link } from "react-router";
import { api, useResource } from "../../../api/client";
import type { AssistPayload, DevicePayload, DeviceTrendPayload, FleetPayload, RiskNight, RiskNightsPayload, RiskRow, TimelinePayload } from "../../../api/types";
import { faultGuideKey, faultGuideView } from "../../../lib/assist";
import { codeLabel } from "../../../lib/status";
import { isHot } from "../../lib/board";
import { monthDay } from "../../lib/dates";
import { missingRiskPorts, portsCut } from "../../lib/device";
import { bandsOf, riskBand, type Night } from "../../lib/nights";
import { vendorName } from "../../lib/find";
import { rank, type FleetRow, type Overview, type RiskLine } from "../../lib/overview";
import { buildPanel, type Part } from "../../lib/panel";
import { ageOf, basisFacts, evidence, type RiskItem } from "../../lib/risks";
import { showFocus } from "../../lib/keys";
import { deviceDetailPath, hardwarePath, historyDevicePath } from "../../lib/loop";
import { HOME } from "../../lib/sections";
import { Chassis } from "../../parts/Chassis";
import { CopyButton } from "../../parts/CopyButton";
import { HoldButton, type HoldAsk } from "../../parts/HoldDialog";
import { Icon } from "../../parts/Icon";
import { RiskInsightsPanel } from "../../parts/InsightsPanel";
import { Missing } from "../../parts/Notes";
import { Nights, NightsAxis } from "../../parts/Nights";
import { PartIcon } from "../../parts/PartIcon";
import { Severity } from "../../parts/Severity";
import { useFront } from "../../parts/useFront";
import { useNext } from "../../state";

/** One risk: the device with this fault on it, its nights, what it means, what it was judged by and the guidance. */
export function Detail({ item, view, onHold, landed = false }: { item: RiskItem; view: Overview; onHold: ((ask: HoldAsk) => void) | null; landed?: boolean }) {
  const { date, immutableDate, word } = useNext();
  const { row, line } = item;
  const nights = useRiskNights(item.deviceId, item.code);
  const trend = useResource<DeviceTrendPayload>(date ? api.deviceTrend(item.deviceId, date, 30) : null, { poll: !immutableDate });
  const before = usePrevious(item);
  const age = ageOf(item, nights.known, word);
  const hot = line !== null && isHot(line);
  const device = view.rows.find((entry) => entry.id === item.deviceId);
  const kind = item.code === "env_fan_fault" ? "fan" : item.code === "env_power_fault" ? "power" : null;
  const lines = useMemo(() => (line ? [line] : NO_LINES), [line]);
  return (
    <Frame
      level={item.level}
      title={item.text}
      place={<Place name={item.name} ip={item.ip} device={device} />}
      deviceId={item.deviceId}
      landed={landed}
      hold={onHold && line && <HoldButton line={line} place={`${item.name}（${item.ip}）`} small onAsk={onHold} />}
      stage={
        <>
          <Front row={device} lines={lines} nights={nights} spare={line && kind && <Siblings deviceId={item.deviceId} kind={kind} />} />
          <div className="risk-run" data-hot={hot || undefined} data-back={!line || undefined}>
            <p>
              <span>{age.label}</span>
              {age.nights !== null && (
                <span className="risk-age">
                  {!line && <small>此前</small>}
                  <strong className="num">{age.nights}</strong>
                  <small>{age.unit}</small>
                </span>
              )}
            </p>
            {nights.error ? <Missing what="这条风险的 30 夜" error={nights.error} onRetry={nights.retry} /> : <Band nights={nights} held={line?.held ?? false} />}
            {age.more.length > 0 && <p className="risk-more">{age.more.join("，")}</p>}
          </div>
        </>
      }
    >
      <div className="risk-notes">
        {(row.impact || row.recommendation) && (
          <section className="pane">
            <Said title="影响" text={row.impact} />
            <Said title="建议" text={row.recommendation} />
          </section>
        )}
        {line && <Basis row={row} />}
        {before.row && <Basis row={before.row} day={before.day} />}
      </div>
      {line && <Guide deviceId={item.deviceId} code={item.code} />}
      <RiskInsightsPanel
        deviceId={item.deviceId}
        code={item.code}
        insights={trend.data?.device_id === item.deviceId && trend.data.end === date ? trend.data.insights : null}
        loading={trend.loading}
        error={trend.error}
        onRetry={trend.retry}
      />
    </Frame>
  );
}

const NO_LINES: RiskLine[] = [];

function Place({ name, ip, device }: { name: string; ip: string; device: FleetRow | undefined }) {
  const model = device ? [vendorName(device.card.vendor), device.card.model].filter(Boolean).join(" ") : "";
  return (
    <>
      <b>{name}</b> ({ip}){model && <span>{model}</span>}
    </>
  );
}

/** The device, with this risk alone pointed at. Where it cannot be drawn, the fans or power supplies in words. */
function Front({ row, lines, nights, spare }: { row: FleetRow | undefined; lines: readonly RiskLine[]; nights: RiskNights; spare: ReactNode }) {
  const { date, word } = useNext();
  const { panel, data, ghostOf, waiting, why, what, error, retry } = useFront(row, date, word, nights.device ?? undefined, nights.days, nights.device ? "ok" : nights.error ? "missing" : "loading");
  if (!row) return null;
  if (error) return <Missing what={what} error={error} onRetry={retry} />;
  if (panel || waiting) return <div className="risk-front">{panel && <Chassis bare titled name={row.name} panel={panel} lines={lines} ghostOf={ghostOf} word={word} active={lines[0]?.key} />}</div>;
  const line = lines[0];
  const cut = data ? portsCut(data) : null;
  const missing =
    data && cut && line ? missingRiskPorts(data, line.row.ports?.length ? line.row.ports : line.row.port ? [line.row.port] : []) : [];
  const note = missing.length > 0 && cut ? `${why}${missing.join("、")} 未在当夜已存的 ${cut.kept}/${cut.total} 行接口清单中。` : why;
  return (
    <>
      <p className="risk-why">{note}</p>
      {spare}
    </>
  );
}

function Basis({ row, day }: { row: RiskRow; day?: string | null }) {
  const facts = basisFacts(row);
  return (
    <section className="pane">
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
    </section>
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
  const last = nights.known?.[nights.known.length - 1]?.state ?? lost?.row.reason;
  const when = end === "昨夜" ? word : end;
  return (
    <Frame
      level={lost?.level ?? ""}
      title={lost?.text ?? codeLabel(code.replace(/~\d+$/, ""))}
      place={card ? <Place name={card.hostname ?? deviceId} ip={card.management_ip ?? "—"} device={undefined} /> : <b>{deviceId}</b>}
      deviceId={card ? deviceId : null}
      stage={
        <>
      <p className="risk-gone">
        {!card ? "设备清单里没有这台设备。" : last === "not_collected" ? `${when}没有采到这台设备，不知道这个问题还在不在。` : last === "not_evaluated" ? `${when}没有读出这一项，不知道这个问题还在不在。` : `${when}的简报里没有这条风险。`}
      </p>
      {card && nights.known?.some((night) => night.state === "present") && (
            <div className="risk-run">
              <Band nights={nights} held={false} />
            </div>
          )}
        </>
      }
    />
  );
}

function Frame({
  level,
  title,
  place,
  deviceId,
  landed = false,
  hold,
  stage,
  children,
}: {
  level: string;
  title: string;
  place: ReactNode;
  deviceId: string | null;
  /** Opened from an address, not the first row beside the list. */
  landed?: boolean;
  hold?: ReactNode;
  stage: ReactNode;
  children?: ReactNode;
}) {
  const { link } = useNext();
  const box = useRef<HTMLElement>(null);
  const head = useRef<HTMLHeadingElement>(null);
  useEffect(() => {
    // Chosen further down the list: the risk starts at its top. On a phone the list is gone by now.
    if (box.current && box.current.getBoundingClientRect().top < 0) box.current.scrollIntoView({ block: "start" });
    const phone = window.matchMedia("(max-width: 900px)").matches;
    if ((landed || phone) && document.activeElement === document.body) showFocus(head.current);
  }, [landed]);
  return (
    <article className="risk" ref={box}>
      <Link className="btn small risk-back" to={link(`${HOME}/risks`)}>
        <Icon name="left" />
        返回列表
      </Link>
      <section className="pane risk-stage">
        <header>
          <div>
            <h1 ref={head} tabIndex={-1}>
              {rank(level) < 4 && <Severity level={level} />}
              {title}
            </h1>
            <p>{place}</p>
          </div>
          <div className="risk-acts">
            {hold}
            {deviceId && (
              <Link className="btn small" to={link(historyDevicePath(deviceId))}>
                历史
              </Link>
            )}
            {deviceId && (
              <Link className="btn small" to={link(hardwarePath(deviceId))}>
                硬件
              </Link>
            )}
            {deviceId && (
              <Link className="btn small main" to={link(deviceDetailPath(deviceId))}>
                查看设备
              </Link>
            )}
          </div>
        </header>
        {stage}
      </section>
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
  /** The nights of the device itself, with their days. */
  device: readonly Night[] | null;
  days: string[];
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
      device: device ?? null,
      days: timeline.data?.series.map((night) => night.date) ?? [],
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
  return (
    <div className="risk-nights">
      {nights.band && (
        <>
          <Nights nights={nights.band} dates={nights.dates} end={end} held={held} single />
          <NightsAxis dates={nights.dates} end={end} />
        </>
      )}
    </div>
  );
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
      <h2 className="risk-parts-head">{title}</h2>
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
    <section className="pane guide" aria-label="故障指导">
      <header>
        <h2>故障指导</h2>
        <span>AI 解读 · 仅供参考</span>
        {view.since && <span>{monthDay(guide.from_day)}生成，风险未变</span>}
      </header>
      {view.note ? (
        <p className="quiet">{view.note}。</p>
      ) : (
        <>
          <div className="guide-two">
            <div>
              <h3>可能原因</h3>
              <ul>
                {(guide.causes ?? []).map((text) => (
                  <li key={text}>{text}</li>
                ))}
              </ul>
            </div>
            <div>
              <h3>排查步骤</h3>
              <ol>
                {(guide.steps ?? []).map((text) => (
                  <li key={text}>{text}</li>
                ))}
              </ol>
            </div>
          </div>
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
