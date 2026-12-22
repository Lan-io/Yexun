import { useEffect, useMemo, useState } from "react";
import { Link, useNavigate, useParams } from "react-router";
import { ApiError, api, useResource } from "../api/client";
import type { DevicePayload, DeviceTrendPayload, FleetPayload } from "../api/types";
import { Copy } from "../components/Copy";
import { Facade } from "../components/device/Facade";
import {
  Backup,
  Clock,
  CommandLog,
  Environment,
  Identity,
  Logs,
  Memory,
  Ports,
  Problems,
  SECTIONS,
  Section,
  Stack,
} from "../components/device/Sections";
import { doubts } from "../components/devices/DevicePanels";
import { Load } from "../components/Load";
import { NightStrip } from "../components/NightStrip";
import { Shell } from "../components/Shell";
import { Sky } from "../components/Sky";
import { DeviceNow } from "../components/today/RiskPanel";
import { Trend } from "../components/Trend";
import { deviceNights } from "../lib/devices";
import { bytes, timeOf, uptimeShort } from "../lib/format";
import { splitHost } from "../lib/ledger";
import { nightAxis } from "../lib/nights";
import { codeLabel, roleLabel, typeLabel } from "../lib/status";
import { useDeck } from "../state";

const SPANS = [14, 30, 60, 90];

export default function Device() {
  const { id = "" } = useParams();
  const { date, link } = useDeck();
  const dossier = useResource<DevicePayload>(api.device(id, date));
  const missing = dossier.error instanceof ApiError && dossier.error.status === 404;
  // The previous device stays on screen for a moment; do not show it under the new address.
  const data = dossier.data && dossier.data.card.device_id === id ? dossier.data : null;
  return (
    <Shell crumbs={[{ label: "设备", to: link("/deck/fleet") }, { label: data?.card.hostname ?? id }]}>
      {missing ? (
        <div className="yx-state">
          <h1>没有这台设备</h1>
          <p>
            设备清单里没有 {id}，或者 {date} 没有它的记录。
          </p>
          <Link className="yx-btn" to={link("/deck/fleet")}>
            看全部设备
          </Link>
        </div>
      ) : (
        <Load res={{ ...dossier, data }} what="设备">
          {(d) => <Body d={d} />}
        </Load>
      )}
    </Shell>
  );
}

function Body({ d }: { d: DevicePayload }) {
  const { date, setDate, access, link } = useDeck();
  const navigate = useNavigate();
  const [span, setSpan] = useState(30);
  const [hover, setHover] = useState<number | null>(null);
  const c = d.card;
  const trend = useResource<DeviceTrendPayload>(api.deviceTrend(c.device_id, date, span)).data;
  const fleet = useResource<FleetPayload>(api.fleet(date)).data;
  const host = c.hostname ?? c.device_id;
  const { lead, tail } = splitHost(host);
  const risks = d.analysis.risks ?? [];

  const dates = useMemo(() => nightAxis(date, span), [date, span]);
  const points = useMemo(() => {
    const by = new Map((trend?.device_id === c.device_id ? trend.points : []).map((p) => [p.date, p]));
    return dates.map((day) => by.get(day));
  }, [trend, dates, c.device_id]);
  const marks = useMemo(
    () =>
      new Map(
        deviceNights(
          dates,
          points.flatMap((p) => (p?.status ? [{ date: p.date, status: p.status, parse_warning: false, risk_level: p.risk_level ?? undefined }] : [])),
        ).map((m) => [m.i, m.k]),
      ),
    [dates, points],
  );
  const say = (i: number) => {
    const k = marks.get(i);
    return k === undefined ? "没有问题" : k === "gap" ? "没有数据" : k === "odd" ? "没采到或没解析出来" : `最高 ${k}`;
  };

  const ids = fleet?.devices.map((x) => x.device_id) ?? [];
  const pos = ids.indexOf(c.device_id);
  const go = (step: number) => {
    const next = ids[pos + step];
    if (pos >= 0 && next) navigate(link(`/deck/device/${next}`));
  };
  useEffect(() => {
    document.title = `${tail}，夜巡`;
    return () => {
      document.title = "夜巡";
    };
  }, [tail]);

  const p = c.interfaces;
  const curves: { name: string; unit?: string; pick: (q: NonNullable<(typeof points)[number]>) => number | null | undefined; floor?: number; ceil?: number; limits?: number[]; format?: (v: number) => string }[] = [
    { name: "CPU", unit: "%", pick: (q) => q.cpu, floor: 0, ceil: 100, limits: [80, 90] },
    { name: "内存", unit: "%", pick: (q) => q.memory, floor: 0, ceil: 100, limits: [80, 90] },
    { name: "最高温度", unit: "°C", pick: (q) => q.temp_max },
    { name: "设备分", pick: (q) => q.device_score, floor: 0, ceil: 104 },
    { name: "端口 up", pick: (q) => q.if_up },
    { name: "活跃告警", pick: (q) => q.alarms_active },
    { name: "24 小时日志", pick: (q) => q.logs_24h },
    { name: "配置大小", pick: (q) => q.backup_bytes, format: bytes },
  ];
  const notes = doubts(c);

  return (
    <div className="yx-today yx-device">
      <div className="yx-left">
        <Sky
          title={`${host}${risks.length ? `，${risks.length} 条问题` : ""}`}
          className="yx-sky-dev"
          figure={
            <>
              <small>{lead.replace(/-$/, "")}</small>
              {tail}
            </>
          }
          caption={[c.vendor, c.model, roleLabel(c.role)].filter((v) => v && v !== "—").join(" ")}
        >
          <Facade card={c} risks={risks} judged={d.analysis.present} />
          <div className="yx-ground">
            {p?.total ? (
              <span>
                {p.total} 个端口，up {p.up ?? "—"}
              </span>
            ) : (
              <span>没有端口数据</span>
            )}
            <span>运行 {uptimeShort(c.uptime_minutes)}</span>
            {c.collect.basic?.started_at && <span>{timeOf(c.collect.basic.started_at)} 巡到</span>}
          </div>
        </Sky>

        <div className="yx-span">
          <h2>近 {span} 夜</h2>
          <div className="yx-seg" role="group" aria-label="看多少夜">
            {SPANS.map((n) => (
              <button key={n} type="button" aria-pressed={span === n} onClick={() => setSpan(n)}>
                {n}
              </button>
            ))}
          </div>
        </div>
        <NightStrip
          className="yx-strip-dev"
          label={`近 ${span} 夜的问题`}
          current={date}
          onNight={setDate}
          nights={dates.map((day, i) => ({ date: day, say: say(i), off: marks.get(i) === "gap", mark: <i data-k={marks.get(i) ?? "ok"} /> }))}
        />
        <div className="yx-trends">
          {curves.map((x) => (
            <Trend
              key={x.name}
              {...x}
              values={points.map((q) => (q ? x.pick(q) : null))}
              dates={dates}
              hover={hover}
              onHover={setHover}
              onNight={(day) => points[dates.indexOf(day)] && day !== date && setDate(day)}
            />
          ))}
        </div>

        <Section k="risk" note={d.analysis.present && typeof c.device_score === "number" ? `设备分 ${c.device_score}` : undefined}>
          <Problems d={d} days={(r) => (r.trend === "new" ? "这一夜新出现" : r.consecutive_days ? `连续第 ${r.consecutive_days} 夜` : "")} />
        </Section>
        <Section k="env">
          <Environment d={d} />
        </Section>
        <Section k="if">
          <Ports d={d} />
        </Section>
        <Section k="log">
          <Logs d={d} />
        </Section>
        <Section k="res">
          <Memory d={d} />
        </Section>
        <Section k="clock">
          <Clock d={d} />
        </Section>
        <Section k="stack">
          <Stack d={d} />
        </Section>
        <Section k="cfg">
          <Backup d={d} date={date} canDownload={access.canDownload} />
        </Section>
        <Section k="id">
          <Identity d={d} />
        </Section>
        <Section k="cmd">
          <CommandLog d={d} />
        </Section>
      </div>

      <aside className="yx-side" aria-label="设备读数和目录">
        <article className="yx-risk">
          <nav className="yx-pager" aria-label="相邻设备">
            <Link className="yx-back" to={link("/deck/fleet")}>
              全部设备
            </Link>
            <span>
              <button type="button" className="yx-step" disabled={pos <= 0} aria-label="上一台设备" onClick={() => go(-1)}>
                <svg viewBox="0 0 8 12" width="7" height="11" aria-hidden="true">
                  <path d="M6.5 1L1.5 6l5 5" fill="none" stroke="currentColor" strokeWidth="1.7" />
                </svg>
              </button>
              {pos >= 0 && `${pos + 1}/${ids.length}`}
              <button type="button" className="yx-step" disabled={pos < 0 || pos >= ids.length - 1} aria-label="下一台设备" onClick={() => go(1)}>
                <svg viewBox="0 0 8 12" width="7" height="11" aria-hidden="true">
                  <path d="M1.5 1l5 5-5 5" fill="none" stroke="currentColor" strokeWidth="1.7" />
                </svg>
              </button>
            </span>
          </nav>
          <header>
            <h2 className="yx-dev-t">{host}</h2>
            <p className="yx-risk-host">
              {c.management_ip && (
                <span>
                  {c.management_ip} <Copy text={c.management_ip} what="地址" />
                </span>
              )}
              <small>{[c.vendor, c.model_full ?? c.model, typeLabel(c.device_type), c.site].filter((v) => v && v !== "—").join("　")}</small>
              <small>{c.software_version}</small>
            </p>
          </header>
          {risks.length > 0 && (
            <section>
              <h3>问题</h3>
              <ul className="yx-links">
                {risks.map((r, i) => (
                  <li key={i}>
                    <Link to={`${link("/deck")}&risk=${encodeURIComponent(`${r.device_id}::${r.code ?? ""}`)}`}>
                      <span className="yx-sev" data-s={(r.severity ?? "").toUpperCase()}>
                        {r.severity}
                      </span>
                      {codeLabel(r.code)}
                    </Link>
                  </li>
                ))}
              </ul>
            </section>
          )}
          <section>
            <h3>当夜读数</h3>
            <DeviceNow card={c} />
          </section>
          {notes.length > 0 && <p className="yx-hold">{notes.join("，")}。对应的读数不能当作正常。</p>}
          <section>
            <h3>本页</h3>
            <ul className="yx-toc">
              {SECTIONS.map(([k, name]) => (
                <li key={k}>
                  <a href={`#sec-${k}`}>{name}</a>
                </li>
              ))}
            </ul>
          </section>
        </article>
      </aside>
    </div>
  );
}
