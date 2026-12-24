import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link } from "react-router";
import { api, authCall, QaError, refreshAll, useResource } from "../../api/client";
import type { RiskNightsPayload } from "../../api/types";
import { explained, type HoldsPayload } from "../../lib/holds";
import { addDays, daysBetween, monthDay, taipeiToday } from "../lib/dates";
import { endedOn, HOLD_TEXT, historyOf, historyText, historyWord, holdLines, reviewDay, riskPath, type HoldLine } from "../lib/risks";
import { HoldDialog, type HoldAsk } from "../parts/HoldDialog";
import { Empty, Loading, Missing } from "../parts/Notes";
import { NightsAxis } from "../parts/Nights";
import { Severity } from "../parts/Severity";
import { useEdgeLight } from "../parts/useEdgeLight";
import { useNext } from "../state";
import { AdminOnly } from "./Fallback";

const reasonOf = (error: unknown): string =>
  error instanceof QaError ? explained(error.failure.code, error.failure.message, error.failure.errors) : explained("network");

/** LAN-230 in the new cockpit: the hold list. Administrators only; the server checks every request. */
export function Holds() {
  const { access, signIn, signInState } = useNext();
  if (access.admin && access.me) return <List />;
  if (signIn === "loading") return <Loading what="挂起清单" />;
  if (signIn === "failed" && signInState.error) return <Missing what="登录身份" error={signInState.error} onRetry={signInState.retry} />;
  return access.accounts ? <AdminOnly name="挂起" /> : <Empty>这里没有启用个人账号，不能查看和修改挂起清单。</Empty>;
}

function List() {
  const { date, fleet, latest } = useNext();
  const [data, setData] = useState<HoldsPayload | null>(null);
  const [failed, setFailed] = useState("");
  const [said, setSaid] = useState("");
  const [ask, setAsk] = useState<HoldAsk | null>(null);
  const [armed, setArmed] = useState("");
  const [busy, setBusy] = useState("");

  const page = useRef<HTMLDivElement>(null);
  useEdgeLight(page, data !== null);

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
  const now = lines.filter((line) => line.state !== "ended");
  const over = lines.filter((line) => line.state === "ended");
  const due = now.filter((line) => line.state === "expired").length;
  const open = (line: HoldLine) => {
    setSaid("");
    setAsk({
      device_id: line.row.device_id,
      code: line.row.code,
      level: line.level,
      title: `${line.name}${line.ip ? `（${line.ip}）` : " "}${line.text}`,
      hold: { ...line.row, state: line.state, history: [] },
    });
  };
  const row = (line: HoldLine) => (
    <Row
      key={line.key}
      line={line}
      armed={armed === line.key}
      disabled={data.damaged || busy !== ""}
      onArm={(on) => setArmed(on ? line.key : "")}
      onRemove={() => void remove(line)}
      onEdit={() => open(line)}
    />
  );
  return (
    <div className="board holds-page" ref={page}>
      <section className="pane hold-sum">
        <h1>
          {!data.unread && <strong className="num">{due || now.length}</strong>}
          <span data-hot={due > 0 || undefined}>{data.unread ? "清单没有读到" : due ? "条已到复核日" : "条挂起中"}</span>
        </h1>
        {due > 0 && now.length > due && <p>另有 {now.length - due} 条挂起中</p>}
        {date !== latest && <p>清单是现在的，30 夜到所选的那一夜为止。</p>}
        {fleet.error && <p>设备与风险未取到，管理地址和故障详情暂时没有。</p>}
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
        {lines.length > 0 && (
          <ul className="hold-legend" aria-label="图例">
            <li>
              <i data-on="yes" /> 当夜简报里有这个问题
            </li>
            <li>
              <i data-on="no" /> 没有
            </li>
            <li>
              <i data-on="unknown" /> 没有简报或没读到
            </li>
          </ul>
        )}
      </section>
      <div className="hold-now">
        {now.length > 0 ? (
          <ul>{now.map(row)}</ul>
        ) : (
          <p className="pane risk-note">{data.damaged ? "先在采集机上修好文件，再回来修改。" : lines.length ? "现在没有挂起的风险。" : "清单是空的。在总览或风险页可以挂起一条风险。"}</p>
        )}
      </div>
      {over.length > 0 && (
        <section className="pane hold-over">
          <h2>已结束</h2>
          <ul>{over.map(row)}</ul>
        </section>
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
  const today = taipeiToday();
  const left = daysBetween(today, row.until);
  const { date } = useNext();
  const nights = useHistory(line);
  const over = ended && date ? endedOn(nights.history, date, row.since) : "";
  return (
    <li className={ended ? "hold-row" : "pane hold-row"} data-state={state}>
      <div className="hold-what">
        <h3>
          {line.level && <Severity level={line.level} />}
          {line.level ? <Link to={link(riskPath(row.device_id, row.code))}>{line.text}</Link> : line.text}
        </h3>
        <p>
          <b>{line.name}</b>
          {line.ip && <span> ({line.ip})</span>}
        </p>
      </div>
      <p className="hold-day">
        {state === "active" && left > 0 && (
          <span>
            <strong className="num">{left}</strong> 天后复核
          </span>
        )}
        {ended ? (
          <span title={`原定${reviewDay(row.until, today)}复核`}>{over ? `${reviewDay(over, today)}结束` : HOLD_TEXT.ended}</span>
        ) : (
          <span data-state={state}>
            {state === "active" ? (left > 0 ? "" : "今天复核，") : `${HOLD_TEXT[state]}，`}
            {reviewDay(row.until, today)}
          </span>
        )}
      </p>
      <History {...nights} />
      <p className="hold-why">
        <b>{row.reason}</b>
        {row.note && <span>{row.note}</span>}
        <span className="hold-by">
          {row.by}，{reviewDay(row.since, today)}登记
        </span>
      </p>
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
function useHistory(line: HoldLine) {
  const { date } = useNext();
  const asked = useResource<RiskNightsPayload>(!line.history && date ? api.deviceRisks(line.row.device_id, date, 30) : null);
  const answer = asked.data?.end === date ? asked.data : null;
  const own = answer?.risks.find((risk) => risk.code === line.row.code);
  const missing = asked.error ? "近 30 夜未取到" : answer ? "近 30 夜的简报里没有这个问题" : "";
  return { history: line.history ?? (own ? historyOf(own.nights) : null), missing };
}

function History({ history, missing }: ReturnType<typeof useHistory>) {
  const { date, end } = useNext();
  if (!history || !date) return <p className="hold-run quiet">{missing}</p>;
  return (
    <div className="hold-run">
      <span className="hold-nights" role="img" aria-label={historyText(history)}>
        {history.map((known, i) => (
          <i
            key={i}
            data-on={known === null ? "unknown" : known ? "yes" : "no"}
            title={`${monthDay(addDays(date, i + 1 - history.length))} ${historyWord(known)}`}
          />
        ))}
      </span>
      <NightsAxis dates={[addDays(date, 1 - history.length)]} end={end} />
    </div>
  );
}
