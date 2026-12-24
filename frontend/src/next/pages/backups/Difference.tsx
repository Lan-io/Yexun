import { Link } from "react-router";
import { api, useResource } from "../../../api/client";
import type { AssistPayload, BackupDiffPayload } from "../../../api/types";
import { changeComment, diffLines, diffText, type BackupLine, type Square } from "../../lib/backups";
import { monthDay } from "../../lib/dates";
import { HOME } from "../../lib/sections";
import { Icon } from "../../parts/Icon";
import { Loading, Missing } from "../../parts/Notes";
import { useNext } from "../../state";

const SIGN = { add: "+", del: "-", same: " ", at: "", note: "" };
const SPOKEN = { add: "增加", del: "删除", same: undefined, at: undefined, note: undefined };

/** What changed on one night, line by line. Secrets are already hidden by the server; everything is plain text. */
export function Difference({ line, day, square, canDownload, onBack }: { line: BackupLine; day: string; square: Square; canDownload: boolean; onBack: () => void }) {
  const { link } = useNext();
  const loaded = useResource<BackupDiffPayload>(api.backupDiff(line.id, day));
  const assist = useResource<AssistPayload>(api.assist(day));
  const data = loaded.data && loaded.data.device_id === line.id && loaded.data.date === day ? loaded.data : null;
  const lines = data ? diffLines(data) : [];
  const comment = lines.length && assist.data?.day === day ? changeComment(assist.data, line.id) : null;
  const files = data?.previous_date ? [data.previous_date, day] : [day];
  return (
    <section
      className="pane diff"
      aria-label={`${line.name} ${monthDay(day)} 的配置变化`}
      onKeyDown={(event) => {
        if (event.key === "Escape") onBack();
      }}
    >
      <header>
        <h2>
          {monthDay(day)}
          <Link to={link(`${HOME}/device/${line.id}`)}>
            {line.name} <span>({line.ip})</span>
          </Link>
        </h2>
        <button type="button" className="btn small diff-back" onClick={onBack}>
          回到列表
        </button>
        <p aria-live="polite">{data ? diffText(data, square) : ""}</p>
        {canDownload && data && (
          <div>
            {files.map((date) => (
              <a key={date} className="btn small" href={api.backupFile(date, line.id)} download={`${line.id}_${date}.cfg`} aria-label={`下载 ${monthDay(date)} 的配置`}>
                <Icon name="collect" />
                {monthDay(date)}
              </a>
            ))}
          </div>
        )}
      </header>
      {loaded.error ? (
        <Missing what="配置对比" error={loaded.error} onRetry={loaded.retry} />
      ) : !data ? (
        <Loading what="配置对比" />
      ) : (
        lines.length > 0 && (
          <div className="diff-lines" tabIndex={0} role="group" aria-label="逐行对比">
            {lines.map(({ kind, text }, i) => (
              <div key={i} data-kind={kind}>
                {SPOKEN[kind] && <span className="sr">{SPOKEN[kind]}：</span>}
                <span aria-hidden="true">{SIGN[kind]}</span>
                {text}
              </div>
            ))}
          </div>
        )
      )}
      {comment && (
        <footer>
          <b>AI 解读 · 仅供参考</b>
          <p>{comment.text}</p>
          {comment.items.length > 0 && (
            <ul>
              {comment.items.map((item, i) => (
                <li key={i}>{item}</li>
              ))}
            </ul>
          )}
        </footer>
      )}
    </section>
  );
}
