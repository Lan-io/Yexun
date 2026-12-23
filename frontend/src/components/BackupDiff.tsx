// LAN-189: redacted line diff of one config backup day against the previous backup day.
// Every text comes from /api/backups/diff (redacted on the server) and is rendered as plain text.
import { api, useResource } from "../api/client";
import type { BackupDiffPayload } from "../api/types";
import { diffCountText, diffEmptyText, hunkLabel, type DiffSelection } from "../lib/backups";
import { shortDate, weekday } from "../lib/format";
import { AssistConfigChange } from "./AssistConfig";
import { ErrorNote, Loader } from "./ui";

const OP_LABEL: Record<string, string> = { "+": "新增", "-": "删除", " ": "" };

export function BackupDiff({
  sel,
  hostname,
  downloadable,
  onClose,
}: {
  sel: DiffSelection;
  hostname: string | null;
  downloadable: boolean;
  onClose: () => void;
}) {
  const url = api.backupDiff(sel.deviceId, sel.date);
  const res = useResource<BackupDiffPayload>(url);
  const data = res.data && res.data.device_id === sel.deviceId && res.data.date === sel.date ? res.data : null;
  const diff = data?.diff ?? null;

  return (
    <section className="panel bk-diff" aria-label={`配置差异 ${sel.deviceId} ${sel.date}`}>
      <div className="bk-diff-hd">
        <div className="bk-diff-title">
          <span className="label">{sel.deviceId}</span>
          <b>{hostname ?? sel.deviceId}</b>
          <span className="mono">
            {shortDate(sel.date)} {weekday(sel.date)}
            {data?.previous_date ? ` 较 ${shortDate(data.previous_date)}` : ""}
          </span>
          {diff && (diff.added || diff.removed) ? <span className="mono signal">{diffCountText(diff)}</span> : null}
          {diff && diff.redacted_lines > 0 ? <span className="muted">遮挡 {diff.redacted_lines} 行</span> : null}
        </div>
        <div className="bk-diff-act">
          {downloadable && (
            <a className="btn" href={api.backupFile(sel.date, sel.deviceId)} download={`${sel.deviceId}_${sel.date}.cfg`}>
              下载当日 .cfg
            </a>
          )}
          <button type="button" className="btn" onClick={onClose} aria-label="关闭配置差异">
            关闭
          </button>
        </div>
      </div>
      <div className="bk-diff-bd">
        {res.error ? (
          <ErrorNote error={res.error} onRetry={res.retry} />
        ) : !data ? (
          <Loader text="计算配置差异" />
        ) : !diff || diff.hunks.length === 0 ? (
          <p className="muted bk-diff-empty">{diffEmptyText(data.status)}</p>
        ) : (
          <>
            <div className="bk-diff-code" role="table" aria-label="逐行差异">
              {diff.hunks.map((h, i) => (
                <div key={i} role="rowgroup" className="bk-hunk">
                  <div role="row" className="bk-hunk-hd mono">
                    <span role="cell">{hunkLabel(h)}</span>
                  </div>
                  {h.lines.map((ln, j) => (
                    <div
                      key={j}
                      role="row"
                      className={`bk-ln mono${ln.op === "+" ? " add" : ln.op === "-" ? " del" : ""}`}
                      aria-label={OP_LABEL[ln.op] || undefined}
                    >
                      <span role="cell" className="bk-no-old">{ln.old_no ?? ""}</span>
                      <span role="cell" className="bk-no-new">{ln.new_no ?? ""}</span>
                      <span role="cell" className="bk-op" aria-hidden>{ln.op}</span>
                      <span role="cell" className="bk-txt">{ln.text}</span>
                    </div>
                  ))}
                </div>
              ))}
            </div>
            {diff.truncated && (
              <p className="signal bk-diff-note">
                差异较长，只显示前 {diff.shown_lines} 行（共 {diff.total_lines} 行）。
                {downloadable ? "完整内容请下载当日 .cfg。" : ""}
              </p>
            )}
          </>
        )}
        <p className="muted bk-diff-note">
          比较时忽略时间戳、横幅与重新加密的密文；密文显示为 &lt;CIPHER&gt;，可能含凭据的行整行隐藏。行号是备份文件中的行号。
          {data?.dataset.mode === "demo" ? " 演示环境的配置是虚构的。" : ""}
        </p>
        {diff && diff.hunks.length > 0 && <AssistConfigChange date={sel.date} deviceId={sel.deviceId} />}
      </div>
    </section>
  );
}
