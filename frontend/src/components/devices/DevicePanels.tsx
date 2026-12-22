import { Link } from "react-router";
import type { DeviceCard } from "../../api/types";
import { topDevices } from "../../lib/devices";
import { interfaceErrorSum } from "../../lib/fleet";
import { num, sum, uptimeShort } from "../../lib/format";
import type { LedgerRow } from "../../lib/ledger";
import { codeLabel, roleLabel, typeLabel } from "../../lib/status";
import { evidence } from "../../lib/evidence";
import { Copy } from "../Copy";
import { DeviceNow } from "../today/RiskPanel";

/** Things about a reading that a person must know before trusting it. */
export function doubts(d: DeviceCard): string[] {
  return [
    d.alarms?.outcome === "unevaluated" ? "告警未评估" : "",
    d.clock_unreliable ? "时钟不可靠" : d.ntp_synchronized === false ? "NTP 未同步" : "",
    d.parse_warning ? "有输出没解析出来" : "",
  ].filter(Boolean);
}

export function DevicePanel({
  card,
  risks,
  link,
  onClose,
}: {
  card: DeviceCard;
  risks: LedgerRow[];
  link: (path: string) => string;
  onClose: () => void;
}) {
  const errors = interfaceErrorSum(card.interfaces);
  const more: [string, string][] = [
    ["供电", card.power ? `${card.power.supplying ?? "—"}/${card.power.present ?? "—"} 块` : "—"],
    ["风扇", card.fans ? `${card.fans.present ?? "—"}/${card.fans.count ?? "—"} 个` : "—"],
    ["错误包", errors === null ? "未上报" : num(errors)],
    ["堆叠", (card.stack?.members ?? 0) > 1 ? `${card.stack?.members} 台` : "单机"],
    ["运行", uptimeShort(card.uptime_minutes)],
    ["设备分", typeof card.device_score === "number" ? String(card.device_score) : "—"],
  ];
  const notes = doubts(card);
  return (
    <article className="yx-risk" aria-labelledby="yx-dev-t">
      <header>
        <button type="button" className="yx-back" onClick={onClose}>
          <svg viewBox="0 0 8 12" width="7" height="11" aria-hidden="true">
            <path d="M6.5 1L1.5 6l5 5" fill="none" stroke="currentColor" strokeWidth="1.7" />
          </svg>
          最高读数
        </button>
        <h2 id="yx-dev-t" className="yx-dev-t">
          {card.hostname ?? card.device_id}
        </h2>
        <p className="yx-risk-host">
          {card.management_ip && (
            <span>
              {card.management_ip} <Copy text={card.management_ip} what="地址" />
            </span>
          )}
          <small>{[card.vendor, card.model, typeLabel(card.device_type), roleLabel(card.role)].filter((v) => v && v !== "—").join("　")}</small>
        </p>
      </header>
      {risks.length > 0 && (
        <section>
          <h3>问题</h3>
          <ul className="yx-links">
            {risks.map((r) => (
              <li key={r.key}>
                <Link to={`${link("/deck")}&risk=${encodeURIComponent(r.id)}`}>
                  <span className="yx-sev" data-s={(r.row.severity ?? "").toUpperCase()}>
                    {r.row.severity}
                  </span>
                  <span>
                    {codeLabel(r.row.code)} <small>{evidence(r.row)}</small>
                  </span>
                </Link>
              </li>
            ))}
          </ul>
        </section>
      )}
      <section>
        <h3>当夜读数</h3>
        <DeviceNow card={card} />
        <dl className="yx-facts yx-facts-more">
          {more.map(([k, v]) => (
            <div key={k}>
              <dt>{k}</dt>
              <dd>{v}</dd>
            </div>
          ))}
        </dl>
      </section>
      {notes.length > 0 && <p className="yx-hold">{notes.join("，")}。对应的读数不能当作正常。</p>}
      <footer>
        <Link className="yx-btn" to={link(`/deck/device/${card.device_id}`)}>
          打开设备
        </Link>
      </footer>
    </article>
  );
}

const TOPS = [
  ["cpu", "CPU", "%"],
  ["memory", "内存", "%"],
  ["temp", "温度", "°C"],
  ["errors", "端口错误包", ""],
] as const;

/** What the panel shows while no device is picked: where the fleet runs hottest. */
export function FleetPanel({ devices, onSelect }: { devices: DeviceCard[]; onSelect: (id: string) => void }) {
  const members = devices.filter((d) => (d.stack?.members ?? 0) > 1).length;
  const total = sum(devices.map((d) => d.interfaces?.total));
  const facts: [string, string][] = [
    ["端口 up", total ? `${num(sum(devices.map((d) => d.interfaces?.up)))}/${num(total)}` : "—"],
    ["供电", `${sum(devices.map((d) => d.power?.supplying))}/${sum(devices.map((d) => d.power?.present))} 块`],
    ["风扇", `${sum(devices.map((d) => d.fans?.present))}/${sum(devices.map((d) => d.fans?.count))} 个`],
    ["NTP 未同步", `${devices.filter((d) => d.ntp_synchronized === false).length} 台`],
    ["告警未评估", `${devices.filter((d) => d.alarms?.outcome === "unevaluated").length} 台`],
    ["堆叠", `${members} 组`],
  ];
  return (
    <article className="yx-brief">
      <h2>最高读数</h2>
      {TOPS.map(([key, name, unit]) => {
        const rows = topDevices(devices, key);
        if (!rows.length) return null;
        return (
          <section key={key}>
            <h3>{name}</h3>
            <ol className="yx-top3">
              {rows.map(({ card, value }) => (
                <li key={card.device_id}>
                  <button type="button" className="yx-dev" onClick={() => onSelect(card.device_id)}>
                    {card.hostname ?? card.device_id}
                  </button>
                  <span>
                    {num(value)}
                    {unit}
                  </span>
                </li>
              ))}
            </ol>
          </section>
        );
      })}
      <section>
        <h3>全部 {devices.length} 台合计</h3>
        <dl className="yx-facts">
          {facts.map(([k, v]) => (
            <div key={k}>
              <dt>{k}</dt>
              <dd>{v}</dd>
            </div>
          ))}
        </dl>
      </section>
    </article>
  );
}
