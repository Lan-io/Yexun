import { api, useResource } from "../api/client";
import type { PipelinePayload } from "../api/types";
import { PIPELINE_STAGE_NAME, pipelineSummary, stageDue, stageLabel, stageTone } from "../lib/pipeline";

/**
 * LAN-110: tonight's four wrapper stages, computed by the API per request from the
 * wrapper logs and artifacts. Always the local day of the server clock, not the
 * selected date. A stage that is not complete shows a bar that points at the manual
 * recovery runbook; the cockpit itself never starts a stage.
 */
export function PipelineStrip() {
  const res = useResource<PipelinePayload>(api.pipeline());
  if (res.loading && !res.data) return null;
  if (!res.data) {
    return (
      <section className="ov-pipe" data-tone="muted" aria-label="今晚流水线">
        <span className="ov-pipe-k mono">今晚流水线</span>
        <span className="ov-pipe-h">状态读取失败</span>
      </section>
    );
  }
  const p = res.data;
  const s = pipelineSummary(p);
  return (
    <section className="ov-pipe" data-tone={s.tone} aria-label={`今晚流水线 ${s.count}，${s.headline}`}>
      <div className="ov-pipe-row">
        <span className="ov-pipe-k mono">今晚流水线 · {p.day}</span>
        <span className="ov-pipe-n num">{s.count}</span>
        <span className="ov-pipe-h">{s.headline}</span>
        {p.available && (
          <ol className="ov-pipe-stages">
            {p.stages.map((row) => (
              <li key={row.stage} data-tone={stageTone(row)}>
                <i aria-hidden="true" />
                <span className="mono">{stageDue(p, row)}</span> {PIPELINE_STAGE_NAME[row.stage]} <b>{stageLabel(row)}</b>
              </li>
            ))}
          </ol>
        )}
      </div>
      {s.problems.length > 0 && (
        <div className="ov-pipe-alert" role="status">
          <ul>
            {s.problems.map((line) => (
              <li key={line}>{line}</li>
            ))}
          </ul>
          <p>
            驾驶舱不会补跑。按手动恢复 runbook 处置：<code>{p.runbook}</code>「手动恢复」。采集只补当天，且须负责人明确要求。
          </p>
        </div>
      )}
    </section>
  );
}
