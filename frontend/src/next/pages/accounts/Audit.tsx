import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import type { DeviceCard } from "../../../api/types";
import { authCall } from "../../../api/client";
import { AUDIT_ALERT, AUDIT_LABEL, auditDetail, auditQuery, personText, type AccountRow, type AuditPayload, type AuditRow } from "../../../lib/accounts";
import { auditTarget, auditTime } from "../../lib/accounts";
import { Empty, Loading, Unread } from "../../parts/Notes";
import { Table, type Column } from "../../parts/Table";
import { useNext } from "../../state";
import { reasonOf } from "./reason";

/** Nothing to say: faint in the table, left out on a phone. */
const NONE = <span className="none">—</span>;

const columnsFor = (devices: readonly DeviceCard[]): Column<AuditRow>[] => [
  { key: "at", head: "时间", label: "时间", cell: (row) => <span className="mono">{auditTime(row.at)}</span> },
  {
    key: "kind",
    head: "事件",
    label: "事件",
    cell: (row) => {
      const text = AUDIT_LABEL[row.kind] ?? row.kind;
      return AUDIT_ALERT.has(row.kind) ? <span className="tone" data-tone="bad">{text}</span> : text;
    },
  },
  { key: "actor", head: "操作人", label: "操作人", cell: (row) => personText(row.actor) || NONE },
  { key: "target", head: "对象", label: "对象", cell: (row) => auditTarget(row, devices) || NONE },
  { key: "ip", head: "地址", label: "地址", cell: (row) => row.ip ? <span className="mono">{row.ip}</span> : NONE },
  { key: "detail", head: "说明", label: "说明", cell: (row) => auditDetail(row) || NONE },
];

export function Audit({ accounts }: { accounts: readonly AccountRow[] }) {
  const { fleet } = useNext();
  const columns = useMemo(() => columnsFor(fleet.data?.devices ?? []), [fleet.data]);
  const [user, setUser] = useState("");
  const [kind, setKind] = useState("");
  const [rows, setRows] = useState<AuditRow[] | null>(null);
  const [more, setMore] = useState(false);
  const [failed, setFailed] = useState("");
  const asked = useRef(0);
  const load = useCallback(
    async (before?: number) => {
      const turn = ++asked.current; // an answer for older filters is dropped
      try {
        const page = await authCall<AuditPayload>(auditQuery(user, kind, before));
        if (turn !== asked.current) return;
        setRows((was) => (before === undefined ? page.rows : [...(was ?? []), ...page.rows]));
        setMore(page.more);
        setFailed("");
      } catch (error) {
        if (turn === asked.current) setFailed(reasonOf(error));
      }
    },
    [user, kind],
  );
  useEffect(() => void load(), [load]);
  return (
    <div className="pane audit">
      <div className="filters">
        <select aria-label="人员" value={user} onChange={(event) => setUser(event.target.value)}>
          <option value="">全部人员</option>
          {accounts.map((row) => (
            <option key={row.username} value={row.username}>
              {row.display_name}（{row.username}）
            </option>
          ))}
          <option value="(unknown)">不存在的用户名</option>
          <option value="(command line)">本机命令行</option>
        </select>
        <select aria-label="事件" value={kind} onChange={(event) => setKind(event.target.value)}>
          <option value="">全部事件</option>
          {Object.entries(AUDIT_LABEL).map(([key, name]) => (
            <option key={key} value={key}>
              {name}
            </option>
          ))}
        </select>
        <button type="button" className="btn" onClick={() => void load()}>
          刷新
        </button>
      </div>
      {failed && <Unread what="审计" reason={failed} onRetry={() => void load()} />}
      {rows === null ? !failed && <Loading what="审计" /> : rows.length === 0 ? <Empty>没有符合条件的记录。</Empty> : <Table caption="审计" columns={columns} rows={rows} rowKey={(row) => String(row.id)} />}
      <p className="audit-foot">
        <span className="quiet">保留最近 180 天。</span>
        {more && rows && (
          <button type="button" className="btn" onClick={() => void load(rows[rows.length - 1].id)}>
            更早的记录
          </button>
        )}
      </p>
    </div>
  );
}
