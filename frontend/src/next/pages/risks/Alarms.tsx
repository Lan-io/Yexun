import { Link } from "react-router";
import { api, useResource } from "../../../api/client";
import type { AssistPayload, FleetPayload, RiskRow } from "../../../api/types";
import { logsView } from "../../../lib/assist";
import { codeLabel } from "../../../lib/status";
import { HOME } from "../../lib/sections";
import { Missing } from "../../parts/Notes";
import { Severity } from "../../parts/Severity";
import { Table, type Column } from "../../parts/Table";
import { useNext } from "../../state";

/** The lines the report judged by, as the devices wrote them, and below them the lines no rule knows. */
export function Alarms({ rows, fleet }: { rows: RiskRow[]; fleet: FleetPayload }) {
  const { link, word } = useNext();
  const cards = new Map(fleet.devices.map((card) => [card.device_id, card]));
  const lines = rows.map((row, i) => ({ ...row, key: String(i) }));
  const columns: Column<RiskRow & { key: string }>[] = [
    {
      key: "level",
      head: "等级",
      cell: (row) => (
        <>
          {row.severity ? <Severity level={row.severity} /> : "—"}
          {row.native_level && <small>{row.native_level}</small>}
        </>
      ),
    },
    { key: "kind", head: "类型", cell: (row) => <span className="nowrap">{codeLabel(row.code)}</span> },
    {
      key: "device",
      head: "设备",
      cell: (row) => (
        <>
          <Link to={link(`${HOME}/device/${encodeURIComponent(row.device_id)}`)}>{cards.get(row.device_id)?.hostname ?? row.hostname ?? row.device_id}</Link>
          <small>{cards.get(row.device_id)?.management_ip ?? row.management_ip}</small>
        </>
      ),
    },
    { key: "text", head: "原文", cell: (row) => <span className="mono alarm-text">{row.sample_full || row.sample || row.problem}</span> },
    { key: "repeat", head: "重复", label: "重复", right: true, cell: (row) => (row.repeat_count === undefined ? "—" : <span className="nowrap">{row.repeat_count} 次</span>) },
    {
      key: "at",
      head: "设备时间",
      label: "设备时间",
      cell: (row) => (
        <>
          <span className="mono nowrap">{row.device_recorded_time || "—"}</span>
          {row.clock_unreliable && <small>设备时间不可信</small>}
        </>
      ),
    },
  ];
  return (
    <>
      {lines.length ? (
        <div className="pane risk-tables">
          <Table caption="告警原文" columns={columns} rows={lines} rowKey={(row) => row.key} />
        </div>
      ) : (
        <p className="pane risk-note">{word}没有从告警和日志判读出风险。</p>
      )}
      <Unknown />
    </>
  );
}

/** LAN-193: groups of log lines that no rule knows. Suggestions of the local model; they change nothing. */
function Unknown() {
  const { date } = useNext();
  const assist = useResource<AssistPayload>(date ? api.assist(date) : null);
  const payload = assist.data?.day === date ? assist.data : null;
  const view = logsView(payload);
  if (assist.error) return <Missing what="未识别日志归类" error={assist.error} onRetry={assist.retry} />;
  if (!view.show || !payload?.logs) return null;
  const { groups = [], line_total: total, summary } = payload.logs;
  return (
    <section className="pane risk-tables log-groups">
      <h2>
        未识别日志归类 <span>AI 解读 · 仅供参考</span>
      </h2>
      <p className="quiet">
        {view.note
          ? `${view.note}。`
          : `告警规则没有识别的日志${total != null ? ` ${total} 类` : ""}，下面是归类建议；确认后由人改规则，这里不改告警和风险。`}
      </p>
      {!view.note && (
        <>
          {summary && <p>{summary}</p>}
          {groups.map((group, i) => (
            <section key={`${group.label} ${i}`}>
              <h3>{group.label}</h3>
              <p>
                {group.why}
                {group.keywords.length > 0 && (
                  <>
                    {" "}
                    候选关键词：
                    {group.keywords.map((word) => (
                      <code key={word}>{word}</code>
                    ))}
                  </>
                )}
              </p>
              {group.examples.length > 0 && (
                <div className="source">
                  {group.examples.map((line, k) => (
                    <div key={k}>
                      {line.hostname}  {line.text}
                      {line.count != null && line.count > 1 ? `   ${line.count} 次` : ""}
                    </div>
                  ))}
                </div>
              )}
            </section>
          ))}
        </>
      )}
    </section>
  );
}
