/** LAN-230: the hold list. Administrators only; the sign-in service checks every request. */
import { useCallback, useEffect, useState } from "react";
import { QaError, authCall } from "../api/client";
import { EditHoldDialog } from "../components/HoldDialog";
import { Shell } from "../components/Shell";
import { Empty, Loader, PageHead } from "../components/ui";
import { explained, type HoldRow, type HoldsPayload } from "../lib/holds";
import { codeLabel } from "../lib/status";
import { useDeck } from "../state";

const STATE_LABEL: Record<string, string> = { active: "挂起中", expired: "已到复核日", ended: "已结束" };
const STATE_ORDER: Record<string, number> = { active: 0, expired: 1, ended: 2 };

function problemOf(error: unknown): string {
  if (!(error instanceof QaError)) return explained("network");
  return explained(error.failure.code, error.failure.message, error.failure.errors);
}

export default function Holds() {
  const { access } = useDeck();
  return (
    <Shell crumbs={[{ label: "挂起清单" }]}>
      <div className="page">
        <PageHead
          code="09 / HOLDS"
          title="挂起清单"
          sub="挂起只改变“今日”怎么显示。到复核日仍未恢复，会重新变得醒目。"
        />
        {access.admin && access.me ? (
          <List />
        ) : access.accounts && !access.me ? (
          <Loader text="读取挂起清单" />
        ) : (
          <div className="note">
            <b>看不到这一页</b>
            <span>{access.accounts ? "只有管理员能查看和修改挂起清单。" : "这里没有启用个人账号。"}</span>
          </div>
        )}
      </div>
    </Shell>
  );
}

function List() {
  const [data, setData] = useState<HoldsPayload | null>(null);
  const [failed, setFailed] = useState("");
  const [editing, setEditing] = useState<HoldRow | null>(null);
  const [armed, setArmed] = useState("");
  const [busy, setBusy] = useState("");
  const [note, setNote] = useState("");

  const load = useCallback(async () => {
    try {
      setData(await authCall<HoldsPayload>("holds"));
      setFailed("");
    } catch (error) {
      setFailed(problemOf(error));
    }
  }, []);
  useEffect(() => {
    void load();
  }, [load]);
  useEffect(() => {
    if (!armed) return;
    const t = window.setTimeout(() => setArmed(""), 5000);
    return () => window.clearTimeout(t);
  }, [armed]);

  const restore = async (row: HoldRow) => {
    const key = `${row.device_id} ${row.code}`;
    setBusy(key);
    setNote("");
    try {
      await authCall("hold-restore", { device_id: row.device_id, code: row.code });
      setArmed("");
      setNote("已提前恢复，“今日”会重新显示这条风险。");
      await load();
    } catch (error) {
      setNote(problemOf(error));
    } finally {
      setBusy("");
    }
  };

  if (!data) {
    return failed ? (
      <div className="note" data-s="critical">
        <b>读取失败</b>
        <span>{failed}</span>
      </div>
    ) : (
      <Loader text="读取挂起清单" />
    );
  }

  const rows = [...data.items].sort(
    (a, b) =>
      (STATE_ORDER[a.state ?? "ended"] ?? 3) - (STATE_ORDER[b.state ?? "ended"] ?? 3) ||
      a.until.localeCompare(b.until) ||
      a.device_id.localeCompare(b.device_id) ||
      a.code.localeCompare(b.code),
  );
  const locked = data.damaged;

  return (
    <>
      {data.legacy_retired && (
        <div className="note" role="status">
          <b>旧文件已停用</b>
          <span>清单已改用 config/holds/risk-holds.yaml。config/risk-holds.yaml 还在，但不再读取。</span>
        </div>
      )}
      {data.damaged && (
        <div className="note" data-s="critical" role="alert">
          <b>清单文件有问题，没有改原文件</b>
          <span>{data.errors.join("；") || "无法读取。能看的条目仅供查看。"}</span>
        </div>
      )}
      {!data.damaged && data.errors.length > 0 && (
        <div className="note" role="note">
          <b>有几条没能核对</b>
          <span>{data.errors.join("；")}</span>
        </div>
      )}
      {failed && (
        <p className="acc-problem" role="alert">
          {failed}
        </p>
      )}
      {note && <p className="acc-done">{note}</p>}
      {rows.length === 0 ? (
        <Empty title="还没有挂起的风险" hint={locked ? "文件有问题，先在采集机上修好再改。" : "在“今日”的风险卡片上挂起。"} />
      ) : (
        <section className="panel">
          <div className="tbl-wrap">
            <table className="tbl holds-tbl">
              <thead>
                <tr>
                  <th>设备</th>
                  <th>问题</th>
                  <th>原因</th>
                  <th>复核日期</th>
                  <th>备注</th>
                  <th>操作人</th>
                  <th>时间</th>
                  <th>状态</th>
                  <th></th>
                </tr>
              </thead>
              <tbody>
                {rows.map((row) => {
                  const key = `${row.device_id} ${row.code}`;
                  const host = row.hostname || row.device_id;
                  return (
                    <tr key={key}>
                      <td data-k="设备">
                        <b>{host}</b>
                        {row.hostname && host !== row.device_id && <span className="sub mono">{row.device_id}</span>}
                      </td>
                      <td data-k="问题">{codeLabel(row.code)}</td>
                      <td data-k="原因">{row.reason}</td>
                      <td className="mono" data-k="复核日期">{row.until}</td>
                      <td className="holds-note" data-k="备注">{row.note || <span className="muted">无</span>}</td>
                      <td data-k="操作人">{row.by}</td>
                      <td className="mono" data-k="时间">{row.since}</td>
                      <td data-k="状态">{STATE_LABEL[row.state ?? ""] ?? row.state}</td>
                      <td className="holds-acts">
                        <button type="button" className="btn" disabled={locked || busy === key} onClick={() => setEditing(row)}>
                          修改
                        </button>
                        <button
                          type="button"
                          className={`btn${armed === key ? " acc-armed" : ""}`}
                          disabled={locked || busy === key}
                          onBlur={() => setArmed("")}
                          onClick={() => {
                            if (armed === key) void restore(row);
                            else setArmed(key);
                          }}
                        >
                          {armed === key ? "确认提前恢复" : "提前恢复"}
                        </button>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </section>
      )}
      <EditHoldDialog
        row={editing}
        onClose={() => setEditing(null)}
        onSaved={() => {
          setEditing(null);
          setNote("已保存。");
          void load();
        }}
      />
    </>
  );
}
