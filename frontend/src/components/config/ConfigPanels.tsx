import { useMore } from "../More";
import { Link } from "react-router";
import { api, useResource } from "../../api/client";
import type { BackupCell, BackupDevice, BackupDiffPayload } from "../../api/types";
import { basisLabel, diffEmptyText, formatBytes, formatDelta, statusText, type DiffSelection } from "../../lib/backups";
import { weekday } from "../../lib/format";
import type { ConfigNight } from "../../lib/months";
import { AssistConfigChange } from "../AssistConfig";

const at = (h: { old_start: number | null; new_start: number | null }) => {
  const [o, n] = [h.old_start, h.new_start];
  return o === n || o === null || n === null ? `第 ${n ?? o ?? "—"} 行起` : `旧第 ${o} 行起，新第 ${n} 行起`;
};

/** One backup: what it is, what it changed, and the files a person may fetch. */
export function BackupPanel({
  sel,
  device,
  cell,
  today,
  files,
  onClose,
  to,
}: {
  sel: DiffSelection;
  device: BackupDevice | null;
  cell: BackupCell | null;
  today: string;
  /** False on a demo and for an account that may not download. */
  files: boolean;
  onClose: () => void;
  to: (id: string) => string;
}) {
  const res = useResource<BackupDiffPayload>(cell && cell.status !== "changed" ? null : api.backupDiff(sel.deviceId, sel.date));
  const data = res.data && res.data.device_id === sel.deviceId && res.data.date === sel.date ? res.data : null;
  const diff = data?.diff ?? null;
  const status = cell?.status ?? data?.status ?? null;
  const before = status === "changed" ? (data?.previous_date ?? cell?.previous_date ?? null) : null;
  const file = (date: string, text: string) => (
    <a className="yx-btn" href={api.backupFile(date, sel.deviceId)} download={`${sel.deviceId}_${date}.cfg`}>
      {text}
    </a>
  );
  return (
    <article className="yx-risk" aria-label={`配置备份 ${sel.deviceId} ${sel.date}`}>
      <header>
        <button type="button" className="yx-back" onClick={onClose}>
          <svg viewBox="0 0 8 12" width="7" height="11" aria-hidden="true">
            <path d="M6.5 1L1.5 6l5 5" fill="none" stroke="currentColor" strokeWidth="1.7" />
          </svg>
          本月改动
        </button>
        <h2 className="yx-dev-t">{device?.hostname ?? sel.deviceId}</h2>
        <p className="yx-risk-host">
          <small>
            {sel.date} {weekday(sel.date)}
          </small>
        </p>
      </header>
      <dl className="yx-facts yx-facts-top">
        {(
          [
            ["状态", cell ? statusText(cell, today) : status === "changed" ? "有变更" : "—"],
            ["大小", formatBytes(cell?.bytes)],
            [before ? `比 ${before.slice(5)}` : "变化", diff ? `+${diff.added}/-${diff.removed} 行` : formatDelta(cell?.delta_bytes)],
          ] as [string, string][]
        ).map(([k, v]) => (
          <div key={k}>
            <dt>{k}</dt>
            <dd>{v}</dd>
          </div>
        ))}
      </dl>
      {cell?.basis === "bytes" && <p className="yx-quiet">{basisLabel(cell)}。</p>}
      {res.error ? (
        <p className="yx-hold">
          差异没有读到：{res.error.message}{" "}
          <button type="button" className="yx-on" onClick={res.retry}>
            重试
          </button>
        </p>
      ) : status === "changed" && !data ? (
        <p className="yx-quiet yx-wait" role="status">
          正在比较两份配置
        </p>
      ) : diff && diff.hunks.length > 0 ? (
        <>
          {diff.hunks.map((h, i) => (
            <section key={i} className="yx-hunk">
              <h3>{at(h)}</h3>
              <ol>
                {h.lines.map((l, j) => (
                  <li key={j} data-op={l.op === " " ? undefined : l.op}>
                    <span>{l.new_no ?? l.old_no ?? ""}</span>
                    <i>{l.op.trim()}</i>
                    <code>
                      {l.op !== " " && <span className="yx-sr">{l.op === "+" ? "新增：" : "删除："}</span>}
                      {l.text}
                    </code>
                  </li>
                ))}
              </ol>
            </section>
          ))}
          {diff.truncated && (
            <p className="yx-hold">
              差异较长，只显示前 {diff.shown_lines} 行，共 {diff.total_lines} 行。
            </p>
          )}
          <p className="yx-fine">
            时间戳、横幅和重新加密的密文不算改动。密文显示为 &lt;CIPHER&gt;，可能带凭据的行整行遮住
            {diff.redacted_lines > 0 && `，这次遮了 ${diff.redacted_lines} 行`}。{data?.dataset.mode === "demo" && "演示环境的配置是虚构的。"}
          </p>
          <AssistConfigChange date={sel.date} deviceId={sel.deviceId} />
        </>
      ) : (
        status && status !== "none" && <p className="yx-quiet yx-gap">{diffEmptyText(status)}</p>
      )}
      <footer>
        {files && cell?.downloadable && file(sel.date, `下载 ${sel.date.slice(5)}`)}
        {files && before && file(before, `下载改动前 ${before.slice(5)}`)}
        <Link className="yx-btn" to={to(sel.deviceId)}>
          打开设备
        </Link>
      </footer>
    </article>
  );
}

/** The month's changes, newest night first. */
export function MonthPanel({
  nights,
  picked,
  onPick,
}: {
  nights: ConfigNight[];
  picked: string | null;
  onPick: (deviceId: string, date: string) => void;
}) {
  const every = [...nights].reverse().filter((n) => (picked ? n.date === picked : n.changed.length + n.missing.length > 0));
  // The newest nights, until they fill a few screens; the rest on request.
  let seen = 0;
  const first = every.filter((n) => (seen += n.changed.length + n.missing.length) - n.changed.length - n.missing.length < 40).length;
  const [shown, more] = useMore(every.length, Math.max(1, first), "夜");
  const rows = every.slice(0, shown);
  return (
    <article className="yx-brief">
      <h2>{picked ? `${picked.slice(5)} 的改动` : "本月改动"}</h2>
      {rows.every((n) => n.changed.length + n.missing.length === 0) && <p className="yx-quiet yx-gap">{picked ? "这一夜没有设备改过配置。" : "这个月没有设备改过配置。"}</p>}
      {rows.map((n) => (
        <section key={n.date}>
          {!picked && (
            <h3>
              {n.date.slice(5)} {weekday(n.date)}
            </h3>
          )}
          <ul className="yx-changes">
            {[...n.missing, ...n.changed].map(({ device, cell }) => (
              <li key={device.device_id}>
                <button type="button" onClick={() => onPick(device.device_id, n.date)}>
                  <b>{device.hostname ?? device.device_id}</b>
                  <span data-missing={cell.status === "missing" || undefined}>
                    {cell.status === "missing" ? "当天没有备份" : (cell.change_summary ?? "").replace(/^较[^：]*：/, "") || formatDelta(cell.delta_bytes)}
                  </span>
                </button>
              </li>
            ))}
          </ul>
        </section>
      ))}
      {more}
    </article>
  );
}
