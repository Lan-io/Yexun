/** LAN-230: the hold list. Administrators only; the sign-in service checks every request. */
import { useCallback, useEffect, useMemo, useState } from "react";
import { Link } from "react-router";
import { authCall } from "../api/client";
import { Back, Confirm } from "../components/Form";
import { EditHold, holdProblem } from "../components/HoldDialog";
import { Sheet, useNarrow } from "../components/Sheet";
import { Shell } from "../components/Shell";
import { Sky } from "../components/Sky";
import { localToday, type HoldRow, type HoldsPayload } from "../lib/holds";
import { daysBetween, lanterns } from "../lib/lanterns";
import { splitHost } from "../lib/ledger";
import { codeLabel } from "../lib/status";
import { useWidth } from "../lib/useWidth";
import { useDeck } from "../state";

const ORDER: Record<string, number> = { expired: 0, active: 1, ended: 2 };
const keyOf = (r: HoldRow) => `${r.device_id} ${r.code}`;
const hostOf = (r: HoldRow) => r.hostname || r.device_id;

function due(r: HoldRow, today: string): string {
  if (r.state === "ended") return "已结束";
  const days = daysBetween(today, r.until);
  return days > 0 ? `还有 ${days} 天` : days === 0 ? "今天到期" : `过了 ${-days} 天`;
}

export default function Holds() {
  const { access } = useDeck();
  return (
    <Shell crumbs={[{ label: "挂起清单" }]}>
      {access.admin && access.me ? (
        <List />
      ) : (
        <div className="yx-state">
          <h1>{access.accounts && !access.me ? "正在读取挂起清单" : "这一页只给管理员看"}</h1>
          {!access.accounts && <p>这里没有启用个人账号。</p>}
        </div>
      )}
    </Shell>
  );
}

function List() {
  const { link } = useDeck();
  const narrow = useNarrow();
  const [data, setData] = useState<HoldsPayload | null>(null);
  const [failed, setFailed] = useState("");
  const [picked, setPicked] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState("");
  const today = localToday();

  const load = useCallback(async () => {
    try {
      setData(await authCall<HoldsPayload>("holds"));
      setFailed("");
    } catch (error) {
      setFailed(holdProblem(error));
    }
  }, []);
  useEffect(() => {
    void load();
  }, [load]);

  const rows = useMemo(
    () =>
      [...(data?.items ?? [])].sort(
        (a, b) => (ORDER[a.state ?? "ended"] ?? 3) - (ORDER[b.state ?? "ended"] ?? 3) || a.until.localeCompare(b.until) || keyOf(a).localeCompare(keyOf(b)),
      ),
    [data],
  );
  if (!data) {
    return (
      <div className="yx-state" role={failed ? "alert" : "status"}>
        <h1>{failed ? "挂起清单没有读到" : "正在读取挂起清单"}</h1>
        {failed && (
          <>
            <p>{failed}</p>
            <button type="button" className="yx-btn" onClick={() => void load()}>
              重试
            </button>
          </>
        )}
      </div>
    );
  }

  const locked = data.damaged;
  const row = rows.find((r) => keyOf(r) === picked) ?? null;
  const live = rows.filter((r) => r.state !== "ended").length;
  const pick = (key: string | null) => {
    setPicked(key);
    setNote("");
  };
  const restore = async (r: HoldRow) => {
    setBusy(true);
    setNote("");
    try {
      await authCall("hold-restore", { device_id: r.device_id, code: r.code });
      setPicked(null);
      setNote("已提前恢复，“今日”会重新显示这条风险。");
      await load();
    } catch (error) {
      setNote(holdProblem(error));
    } finally {
      setBusy(false);
    }
  };

  const said = note && (
    <p className="yx-done" role="status">
      {note}
    </p>
  );
  const detail = row && (
    <article className="yx-risk" key={`${picked} ${row.until} ${row.note}`} aria-label={codeLabel(row.code)}>
      <header>
        <Back onClick={() => pick(null)}>关闭</Back>
        <h2>{codeLabel(row.code)}</h2>
        <p className="yx-risk-host">
          <Link to={link(`/deck/device/${row.device_id}`)}>{hostOf(row)}</Link>
          <small>{due(row, today)}</small>
        </p>
      </header>
      <dl className="yx-facts yx-facts-top">
        {[
          ["原因", row.reason],
          ["登记", row.since],
          ["登记人", row.by],
        ].map(([k, v]) => (
          <div key={k}>
            <dt>{k}</dt>
            <dd>{v || "—"}</dd>
          </div>
        ))}
      </dl>
      <EditHold
        row={row}
        locked={locked || row.state === "ended"}
        onSaved={() => {
          setNote("已保存。");
          void load();
        }}
      />
      {said}
      {row.state !== "ended" && (
        <section>
          <h3>不再挂起</h3>
          <p className="yx-quiet">这条风险会立刻回到“今日”。</p>
          <Confirm label="提前恢复" ask="确认提前恢复" disabled={locked || busy} onYes={() => void restore(row)} />
        </section>
      )}
    </article>
  );
  const brief = (
    <article className="yx-brief">
      <h2>挂起是什么</h2>
      <p>挂起只改变“今日”怎么显示：这条风险照常判级、照常算进健康设备率，只是不再抢眼。</p>
      <p>到复核日还没恢复，它会重新变得醒目。要挂起一条风险，在“今日”打开它。</p>
      {!row && said}
    </article>
  );

  return (
    <div className="yx-today">
      <div className="yx-left">
        <Sky title={`挂起清单，${live} 条`} state={live ? undefined : "没有挂起的风险"}>
          {live > 0 && <Hung rows={rows} today={today} picked={picked} onPick={pick} />}
        </Sky>
        {(data.legacy_retired || data.errors.length > 0 || failed) && (
          <div className="yx-alerts" role={locked ? "alert" : "note"}>
            {locked && <b>清单文件有问题，没有改原文件。先在采集机上修好再改，下面的条目只能看。</b>}
            {!locked && data.errors.length > 0 && <b>有几条没能核对</b>}
            {data.errors.length > 0 && (
              <ul>
                {data.errors.map((e) => (
                  <li key={e}>{e}</li>
                ))}
              </ul>
            )}
            {data.legacy_retired && (
              <p>
                清单已改用 <code>config/holds/risk-holds.yaml</code>，旧的 <code>config/risk-holds.yaml</code> 还在，但不再读取。
              </p>
            )}
            {failed && <p>{failed}</p>}
          </div>
        )}
        {rows.length > 0 && (
          <table className="yx-table yx-holds">
            <thead>
              <tr>
                <th scope="col">复核日期</th>
                <th scope="col">设备</th>
                <th scope="col">问题</th>
                <th scope="col">原因</th>
                <th scope="col">登记</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((r) => {
                const { lead, tail } = splitHost(hostOf(r));
                return (
                  <tr key={keyOf(r)} data-pick="" data-on={keyOf(r) === picked || undefined} data-ended={r.state === "ended" || undefined} onClick={() => pick(keyOf(r))}>
                    <th scope="row">
                      <button type="button" aria-pressed={keyOf(r) === picked} aria-label={`${codeLabel(r.code)}，${hostOf(r)}，复核日期 ${r.until}`}>
                        {r.until}
                      </button>
                      <small data-due={r.state === "expired" || undefined}>{due(r, today)}</small>
                    </th>
                    <td>
                      <span className="yx-host">
                        <span>{lead}</span>
                        <b>{tail}</b>
                      </span>
                    </td>
                    <td>
                      {codeLabel(r.code)}
                      {r.note && <small>{r.note}</small>}
                    </td>
                    <td>{r.reason}</td>
                    <td>
                      {r.by}
                      <small>{r.since}</small>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        )}
      </div>
      <aside className="yx-side" aria-label={detail && !narrow ? "一条挂起" : "说明"}>
        {narrow ? brief : (detail ?? brief)}
      </aside>
      {narrow && detail && (
        <Sheet label="一条挂起" onClose={() => pick(null)}>
          {detail}
        </Sheet>
      )}
    </div>
  );
}

/** Lanterns on a line of time: each hangs at its review date, a red one is due. */
function Hung({ rows, today, picked, onPick }: { rows: HoldRow[]; today: string; picked: string | null; onPick: (key: string) => void }) {
  const [ref, width] = useWidth();
  const { list, months } = useMemo(() => lanterns(rows, today, width, 32, 3), [rows, today, width]);
  return (
    <>
      <div className="yx-sky-field" ref={ref} aria-hidden="true">
        {width > 0 &&
          list.map(({ rows: held, x, level }) => {
            const at = held.findIndex((r) => keyOf(r) === picked);
            const row = held[Math.max(0, at)];
            // A lantern that stands for several holds goes through them click by click.
            const next = held[(at + 1) % held.length];
            return (
            <button
              key={keyOf(held[0])}
              type="button"
              tabIndex={-1}
              className="yx-lantern"
              data-due={held.some((r) => r.state === "expired") || undefined}
              data-on={at >= 0 || undefined}
              data-side={x > width * 0.6 ? "left" : undefined}
              style={{ left: x, height: 66 + level * 34, zIndex: 9 - level }}
              onClick={() => onPick(keyOf(next))}
            >
              <svg viewBox="0 0 26 36" width="26" height="36">
                <path className="yx-lantern-cap" d="M8 3h10v3H8zM8 25h10v3H8zM13 28v7" />
                <ellipse cx="13" cy="15.5" rx="12" ry="10" />
                <ellipse cx="11" cy="14" rx="5.5" ry="6" />
                {held.length > 1 ? (
                  <text x="13" y="20">
                    {held.length}
                  </text>
                ) : (
                  <path className="yx-lantern-rib" d="M13 5.5v20M10 6C5.5 11 5.5 20 10 25M16 6c4.5 5 4.5 14 0 19" />
                )}
              </svg>
              <span>
                <b>{splitHost(hostOf(row)).tail}</b> {codeLabel(row.code)} {row.until.slice(5)}
                {held.length > 1 && at < 0 && `，共 ${held.length} 条`}
              </span>
            </button>
            );
          })}
      </div>
      <div className="yx-ground yx-months" aria-hidden="true">
        <span style={{ left: 0 }}>今天</span>
        {months.map((m, i) => m.x > 60 && <span key={i} style={{ left: m.x }}>{m.month} 月</span>)}
      </div>
    </>
  );
}
