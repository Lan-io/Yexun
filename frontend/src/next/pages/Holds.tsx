import { useCallback, useEffect, useMemo, useState } from "react";
import { Link } from "react-router";
import { api, authCall, QaError, refreshAll, useResource } from "../../api/client";
import type { RiskNightsPayload } from "../../api/types";
import { explained, type HoldsPayload } from "../../lib/holds";
import { monthDay, taipeiToday } from "../lib/dates";
import { HOLD_TEXT, historyOf, historyText, historyWord, holdLines, holdsTitle, reviewDay, riskPath, type HoldLine } from "../lib/risks";
import { HoldDialog, type HoldAsk } from "../parts/HoldDialog";
import { Empty, Loading } from "../parts/Notes";
import { useNext } from "../state";
import { AdminOnly } from "./Building";

const reasonOf = (error: unknown): string =>
  error instanceof QaError ? explained(error.failure.code, error.failure.message, error.failure.errors) : explained("network");

/** LAN-230 in the new cockpit: the hold list. Administrators only; the server checks every request. */
export function Holds() {
  const { access, signIn } = useNext();
  if (access.admin && access.me) return <List />;
  if (signIn === "loading") return <Loading what="挂起清单" />;
  return access.accounts ? <AdminOnly name="挂起" /> : <Empty>这里没有启用个人账号，不能查看和修改挂起清单。</Empty>;
}

function List() {
  const { date, end, fleet, latest } = useNext();
  const [data, setData] = useState<HoldsPayload | null>(null);
  const [failed, setFailed] = useState("");
  const [said, setSaid] = useState("");
  const [ask, setAsk] = useState<HoldAsk | null>(null);
  const [armed, setArmed] = useState("");
  const [busy, setBusy] = useState("");

  const load = useCallback(async () => {
    try {
      setData(await authCall<HoldsPayload>("holds"));
      setFailed("");
    } catch (error) {
      setFailed(reasonOf(error));
    }
  }, []);
  useEffect(() => void load(), [load]);
  useEffect(() => {
    if (!armed) return;
    const timer = window.setTimeout(() => setArmed(""), 5000);
    return () => window.clearTimeout(timer);
  }, [armed]);

  const lines = useMemo(() => (data ? holdLines(data.items, fleet.data) : []), [data, fleet.data]);
  const remove = async (line: HoldLine) => {
    setBusy(line.key);
    setSaid("");
    try {
      await authCall("hold-restore", { device_id: line.row.device_id, code: line.row.code });
      setSaid(line.state === "ended" ? "已移出清单。" : "已提前恢复，这条风险重新列入「待处理」。");
      refreshAll();
      await load();
    } catch (error) {
      setSaid(reasonOf(error));
    } finally {
      setArmed("");
      setBusy("");
    }
  };

  if (!data) {
    if (!failed) return <Loading what="挂起清单" />;
    return (
      <div className="note missing" role="alert">
        <p>
          <b>挂起清单未取到</b>
          <span>{failed}</span>
        </p>
        <button type="button" className="btn" onClick={() => void load()}>
          重试
        </button>
      </div>
    );
  }
  const first = fleet.data?.holds?.items.find((hold) => hold.history?.length)?.history.length ?? 30;
  return (
    <div className="holds-page">
      <header className="page-head">
        <h1>{holdsTitle(lines)}</h1>
        <p>
          挂起只影响显示位置，不改风险等级和健康设备率。
          {date !== latest && "清单是现在的，30 夜到所选的那一夜为止。"}
        </p>
      </header>
      {data.damaged && (
        <p className="hold-warn" role="alert">
          <b>清单文件有问题，现在不能修改，原文件没有动。</b>
          {data.errors.join("；") || "文件无法读取。"}
        </p>
      )}
      {!data.damaged && data.errors.length > 0 && (
        <p className="hold-warn">
          <b>有 {data.errors.length} 条没能核对。</b>
          {data.errors.join("；")}
        </p>
      )}
      {data.legacy_retired && (
        <p className="hold-warn">
          <b>旧文件已停用。</b>清单用的是 config/holds/risk-holds.yaml；config/risk-holds.yaml 还在，但不再读取。
        </p>
      )}
      {failed && (
        <p className="hold-warn" role="alert">
          <b>清单没有刷新。</b>
          {failed}
        </p>
      )}
      <p className="hold-said" role="status">
        {said}
      </p>
      {lines.length === 0 ? (
        <Empty>{data.damaged ? "先在采集机上修好文件，再回来修改。" : "清单是空的。在总览或风险页可以挂起一条风险。"}</Empty>
      ) : (
        <>
          <div className="hold-row hold-head" aria-hidden="true">
            <span>设备与问题</span>
            <span className="nights-axis">
              <span>{date ? monthDay(daysBefore(date, first - 1)) : ""}</span>
              <span>{end}</span>
            </span>
            <span>原因</span>
            <span>复核日期</span>
            <span>操作人</span>
            <span />
          </div>
          <ul>
            {lines.map((line) => (
              <Row
                key={line.key}
                line={line}
                armed={armed === line.key}
                disabled={data.damaged || busy !== ""}
                onArm={(on) => setArmed(on ? line.key : "")}
                onRemove={() => void remove(line)}
                onEdit={() => {
                  setSaid("");
                  setAsk({
                    device_id: line.row.device_id,
                    code: line.row.code,
                    level: line.level,
                    title: `${line.name}${line.ip ? `（${line.ip}）` : " "}${line.text}`,
                    hold: { ...line.row, state: line.state, history: [] },
                  });
                }}
              />
            ))}
          </ul>
          <ul className="legend hold-legend" aria-label="图例">
            <li>
              <i data-on="yes" />
              当夜简报里有这个问题
            </li>
            <li>
              <i data-on="no" />
              没有
            </li>
            <li>
              <i data-on="unknown" />
              没有简报或没读到
            </li>
            <li>到复核日仍未恢复的，回到「待处理」。</li>
          </ul>
        </>
      )}
      {ask && (
        <HoldDialog
          ask={ask}
          onClose={() => setAsk(null)}
          onSaved={() => {
            setSaid("已保存。");
            void load();
          }}
        />
      )}
    </div>
  );
}

function daysBefore(day: string, count: number): string {
  return new Date(Date.parse(`${day}T00:00:00Z`) - count * 86_400_000).toISOString().slice(0, 10);
}

function Row({
  line,
  armed,
  disabled,
  onArm,
  onRemove,
  onEdit,
}: {
  line: HoldLine;
  /** The first press was made; the second one does it. */
  armed: boolean;
  disabled: boolean;
  onArm: (on: boolean) => void;
  onRemove: () => void;
  onEdit: () => void;
}) {
  const { link } = useNext();
  const { row, state } = line;
  const ended = state === "ended";
  const what = ended ? "移出清单" : "提前恢复";
  return (
    <li className="hold-row" data-state={state}>
      <div className="hold-what">
        <p>
          <b>{line.name}</b>
          {line.ip && <span>{line.ip}</span>}
        </p>
        <p>{line.level ? <Link to={link(riskPath(row.device_id, row.code))}>{line.text}</Link> : line.text}</p>
        {row.note && <p className="quiet">备注：{row.note}</p>}
      </div>
      <History line={line} />
      <span>{row.reason}</span>
      <span className="hold-day">
        {reviewDay(row.until, taipeiToday())}
        <span data-state={state}>{HOLD_TEXT[state]}</span>
      </span>
      <span className="hold-by">
        {row.by}
        <span>{reviewDay(row.since, taipeiToday())}登记</span>
      </span>
      <span className="hold-acts">
        {!ended && (
          <button type="button" className="btn small" disabled={disabled} onClick={onEdit}>
            修改
          </button>
        )}
        <button type="button" className="btn small" data-armed={armed || undefined} disabled={disabled} onBlur={() => armed && onArm(false)} onClick={() => (armed ? onRemove() : onArm(true))}>
          {armed ? `确认${what}` : what}
        </button>
      </span>
    </li>
  );
}

/** 「有 / 没有这个问题」 per night. A hold made after the night on screen has its nights from the risk itself. */
function History({ line }: { line: HoldLine }) {
  const { date } = useNext();
  const asked = useResource<RiskNightsPayload>(!line.history && date ? api.deviceRisks(line.row.device_id, date, 30) : null);
  const own = asked.data?.end === date ? asked.data.risks.find((risk) => risk.code === line.row.code) : undefined;
  const history = line.history ?? (own ? historyOf(own.nights) : null);
  if (!history || !date) return <span className="hold-nights" />;
  return (
    <span className="hold-nights" role="img" aria-label={historyText(history)}>
      {history.map((known, i) => (
        <i
          key={i}
          data-on={known === null ? "unknown" : known ? "yes" : "no"}
          title={`${monthDay(daysBefore(date, history.length - 1 - i))} ${historyWord(known)}`}
        />
      ))}
    </span>
  );
}
