import { Link } from "react-router";
import type { AssistPayload, DeviceCard, RiskRow } from "../../api/types";
import { faultGuideKey, faultGuideView } from "../../lib/assist";
import { alarmText, num, pct, shiftDate } from "../../lib/format";
import { showHoldButton, type HoldTarget } from "../../lib/holds";
import type { LedgerRow } from "../../lib/ledger";
import { codeLabel, roleLabel } from "../../lib/status";
import { Commands, Copy } from "../Copy";

/** Possible causes, steps and read-only commands. Model text: labelled, plain, changes nothing. */
function FaultGuide({ payload, row }: { payload: AssistPayload | null; row: RiskRow }) {
  const view = faultGuideView(payload, row.device_id, row.code);
  const g = payload?.fault_guides?.[faultGuideKey(row.device_id, row.code)];
  if (!view.show || !g) return null;
  return (
    <section className="yx-ai" aria-label={`故障指导，${view.head}`}>
      <h3>故障指导</h3>
      <p className="yx-ai-k">
        {view.head}
        {view.since && `，${view.since}`}
      </p>
      {view.note ? (
        <p>{view.note}</p>
      ) : (
        <>
          <h4>可能原因</h4>
          <ul>
            {(g.causes ?? []).map((c) => (
              <li key={c}>{c}</li>
            ))}
          </ul>
          <h4>排查步骤</h4>
          <ol>
            {(g.steps ?? []).map((s) => (
              <li key={s}>{s}</li>
            ))}
          </ol>
          {g.commands && g.commands.length > 0 && (
            <>
              <h4>只读命令</h4>
              <p className="yx-ai-k">请人工登录设备执行，平台不执行。</p>
              <Commands rows={g.commands.map((c) => ({ command: c.command }))} />
            </>
          )}
        </>
      )}
    </section>
  );
}

function when(item: LedgerRow, date: string): string {
  if (item.kind === "new") return "前一晚的简报里没有，这一夜新出现。";
  if (item.kind === "resolved") return "前一夜还在，这一夜的简报里没有了。";
  if (item.kind === "unconfirmed") return "前一夜还在，这一夜设备没采到，不能当作已经恢复。";
  if (item.days === null) return "简报没有给出持续了多久。";
  if (item.days === 1) return "这一夜第一次出现。";
  return `连续第 ${item.days} 夜，从 ${shiftDate(date, 1 - item.days).slice(5)} 开始。`;
}

export function DeviceNow({ card }: { card: DeviceCard }) {
  const i = card.interfaces;
  const facts: [string, string][] = [
    ["CPU", pct(card.cpu)],
    ["内存", pct(card.memory)],
    ["最高温度", typeof card.temperature?.max_c === "number" ? `${num(card.temperature.max_c)}°C` : "—"],
    ["端口 up", i?.total ? `${i.up ?? "—"}/${i.total}` : "—"],
    ["活跃告警", alarmText(card.alarms).replace("N/E", "未评估")],
    ["配置备份", card.backup.label ?? (card.backup.collected ? "已备份" : card.backup.collected === false ? "缺失" : "—")],
  ];
  return (
    <dl className="yx-facts">
      {facts.map(([k, v]) => (
        <div key={k}>
          <dt>{k}</dt>
          <dd>{v}</dd>
        </div>
      ))}
    </dl>
  );
}

export function RiskPanel({
  item,
  date,
  card,
  siblings,
  assist,
  link,
  onSelect,
  onClose,
  onHold,
}: {
  item: LedgerRow;
  date: string;
  card: DeviceCard | undefined;
  /** Other rows of the same device. */
  siblings: LedgerRow[];
  assist: AssistPayload | null;
  link: (path: string) => string;
  onSelect: (id: string) => void;
  onClose: () => void;
  onHold?: (target: HoldTarget) => void;
}) {
  const { row, hold } = item;
  const host = row.hostname ?? card?.hostname ?? row.device_id;
  const ip = row.management_ip ?? card?.management_ip;
  const sev = (row.severity ?? "").toUpperCase();
  const kind = item.kind === "hint" || item.kind === "unconfirmed" ? "resolved" : item.kind;
  const canHold = Boolean(onHold && row.code && showHoldButton(true, kind, sev));
  const clock = row.clock_unreliable ?? card?.clock_unreliable;
  const sample = row.sample_full ?? row.sample;
  // Ports the sentence above already names are not listed a second time.
  const ports = (row.ports ?? []).filter((p) => !(row.problem ?? "").includes(p));
  return (
    <article className="yx-risk" aria-labelledby="yx-risk-t">
      <header>
        <button type="button" className="yx-back" onClick={onClose}>
          <svg viewBox="0 0 8 12" width="7" height="11" aria-hidden="true">
            <path d="M6.5 1L1.5 6l5 5" fill="none" stroke="currentColor" strokeWidth="1.7" />
          </svg>
          当天简报
        </button>
        <h2 id="yx-risk-t">
          <span className="yx-sev" data-s={sev}>
            {row.severity ?? "—"}
          </span>
          {codeLabel(row.code)}
        </h2>
        <p className="yx-risk-host">
          <Link to={link(`/deck/device/${row.device_id}`)}>{host}</Link>
          {ip && (
            <span>
              {ip} <Copy text={ip} what="地址" />
            </span>
          )}
          <small>{[row.vendor ?? card?.vendor, card?.model, roleLabel(row.role ?? card?.role)].filter((v) => v && v !== "—").join("　")}</small>
        </p>
      </header>

      <p className="yx-lead">{row.problem ?? "简报没有写现象。"}</p>
      <p className="yx-quiet">{when(item, date)}</p>

      {hold && (
        <div className="yx-hold">
          <b>{hold.state === "expired" ? "挂起已到复核日，还没恢复" : "已挂起"}</b>
          <p>
            {hold.reason}
            {hold.note && `：${hold.note}`}
          </p>
          <p>
            {hold.until} 复核，{hold.by} 于 {hold.since} 登记
          </p>
        </div>
      )}

      {row.impact && (
        <section>
          <h3>影响</h3>
          <p>{row.impact}</p>
        </section>
      )}
      {row.recommendation && (
        <section>
          <h3>建议</h3>
          <p>{row.recommendation}</p>
        </section>
      )}

      <FaultGuide payload={assist} row={row} />

      {(sample || ports.length > 0 || row.repeat_count !== undefined) && (
        <section>
          <h3>设备原文</h3>
          {ports.length > 0 && <p className="yx-ports">{ports.join("　")}</p>}
          {sample && <pre className="yx-raw">{sample}</pre>}
          <p className="yx-quiet">
            {[
              row.repeat_count !== undefined ? `重复 ${row.repeat_count} 次` : "",
              row.native_level && row.native_level.toUpperCase() !== "UNKNOWN" ? `设备级别 ${row.native_level}` : "",
              row.device_recorded_time ? `设备时间 ${row.device_recorded_time}` : "",
            ]
              .filter(Boolean)
              .join("，")}
          </p>
        </section>
      )}
      {clock && <p className="yx-quiet">这台设备时钟不可靠（NTP 未对齐），不采信设备时间。</p>}

      {siblings.length > 0 && (
        <section>
          <h3>同一台设备</h3>
          <ul className="yx-links">
            {siblings.map((s) => (
              <li key={s.key}>
                <button type="button" onClick={() => onSelect(s.id)}>
                  <span className="yx-sev" data-s={(s.row.severity ?? "").toUpperCase()}>
                    {s.row.severity}
                  </span>
                  {codeLabel(s.row.code)}
                </button>
              </li>
            ))}
          </ul>
        </section>
      )}

      {card && (
        <section>
          <h3>设备当夜读数</h3>
          <DeviceNow card={card} />
        </section>
      )}

      <footer>
        <Link className="yx-btn" to={link(`/deck/device/${row.device_id}`)}>
          打开设备
        </Link>
        {canHold && (
          <button
            type="button"
            className="yx-btn"
            onClick={() => onHold?.({ device_id: row.device_id, code: row.code ?? "", hostname: host, label: codeLabel(row.code) })}
          >
            挂起
          </button>
        )}
        {row.deduction !== undefined && <span className="yx-quiet">设备分扣 {row.deduction} 分</span>}
      </footer>
    </article>
  );
}
