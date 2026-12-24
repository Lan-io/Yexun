import { useMemo } from "react";
import { api, useResource } from "../../../api/client";
import type { AssistPayload, BaselinePayload } from "../../../api/types";
import { lineRef } from "../../../lib/baseline";
import { baselineComment, baselineText, ruleHits, type RuleHits } from "../../lib/backups";
import { monthDay } from "../../lib/dates";
import { vendorName } from "../../lib/find";
import { Loading, Missing } from "../../parts/Notes";
import { Table, type Column } from "../../parts/Table";

const COLUMNS: Column<RuleHits["hits"][number]>[] = [
  { key: "device", head: "设备", cell: (row) => `${row.name} (${row.ip})` },
  { key: "day", head: "备份日期", label: "备份日期", cell: (row) => (row.day ? monthDay(row.day) : "—") },
  {
    key: "lines",
    head: "命中的配置行",
    cell: ({ hit }) => (
      <span className="baseline-lines">
        <span>{lineRef(hit.line_nos)}</span>
        {hit.lines.map((text, i) => (
          <code key={i}>{text}</code>
        ))}
      </span>
    ),
  },
];

/** What a hit means: on the heading, for whoever asks. */
const RULE = "按每台设备最近一份备份检查，只作提示，不定级";

/** The devices that were checked, one brick each; those a rule caught are lit. */
function Bricks({ lit, of }: { lit: number; of: number }) {
  return (
    <span className="rule-bricks" aria-hidden="true">
      {Array.from({ length: Math.max(of, lit) }, (_, i) => (
        <i key={i} data-hit={i < lit || undefined} />
      ))}
    </span>
  );
}

/** LAN-194: the rules decide; the model only explains. A hit is a hint and never a risk level. */
export function Baseline({ date }: { date: string }) {
  const loaded = useResource<BaselinePayload>(api.baseline(date));
  const assist = useResource<AssistPayload>(api.assist(date));
  const data = loaded.data?.date === date ? loaded.data : null;
  const said = assist.data?.day === date ? assist.data : null;
  const rules = useMemo(() => (data && !data.error ? ruleHits(data, said) : []), [data, said]);
  const hit = rules.filter((row) => row.hits.length > 0);
  const clean = rules.filter((row) => row.hits.length === 0);
  const comment = baselineComment(said);
  return (
    <section id="baseline" className="pane baseline">
      <header>
        <h2 title={RULE}>
          基线检查<span className="sr">，{RULE}</span>
        </h2>
        {data && !data.error && <p>{baselineText(data)}</p>}
      </header>
      {loaded.error ? (
        <Missing what="基线检查" error={loaded.error} onRetry={loaded.retry} />
      ) : !data ? (
        <Loading what="基线检查" />
      ) : data.error ? (
        <p className="quiet">基线规则文件无法读取，没有检查。{data.error}</p>
      ) : (
        <>
          {comment && hit.length > 0 && (
            <p className="baseline-ai">
              <b>AI 解读 · 仅供参考</b>
              {comment}
            </p>
          )}
          {hit.length === 0 && <p className="note">没有设备命中基线规则。</p>}
          <div>
            {hit.map((row, i) => (
              <details key={row.rule.id} open={i === 0}>
                <summary>
                  <b>{row.rule.title}</b>
                  <span>{row.rule.category}</span>
                  <Bricks lit={row.hits.length} of={data.summary.checked} />
                  <em>{row.hits.length} 台</em>
                </summary>
                <div>
                  <p>{row.rule.why}</p>
                  <Table caption={`命中「${row.rule.title}」的设备`} columns={COLUMNS} rows={row.hits} rowKey={(one) => one.id} />
                  {row.comment && (
                    <p className="baseline-ai">
                      <b>AI 解读 · 仅供参考</b>
                      {row.comment}
                    </p>
                  )}
                </div>
              </details>
            ))}
            {clean.length > 0 && (
              <details>
                <summary>
                  <b>没有命中的规则</b>
                  <em>{clean.length} 条</em>
                </summary>
                <ul>
                  {clean.map(({ rule }) => (
                    <li key={rule.id}>
                      <b>{rule.title}</b>
                      <span>
                        {rule.category}，适用{rule.vendors.map(vendorName).join("、")}
                      </span>
                      <p>{rule.why}</p>
                    </li>
                  ))}
                </ul>
              </details>
            )}
          </div>
        </>
      )}
    </section>
  );
}
