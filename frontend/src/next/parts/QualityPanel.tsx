import { useMemo, useState } from "react";
import { Link } from "react-router";
import type { FleetPayload, QualityPayload, QualityProfileKey } from "../../api/types";
import {
  capabilityMatrixRows,
  formatQualityRate,
  formatQualityRatio,
  freshnessItems,
  groupsForProfile,
  PROFILE_LABEL,
  QUALITY_DIMS,
  QUALITY_PROFILES,
  qualityDimNote,
  qualityDimState,
  qualityReasonLabel,
  type CapabilityMatrixRow,
} from "../lib/quality";
import { HOME } from "../lib/sections";
import { Loading, Missing } from "./Notes";
import { Table, type Column } from "./Table";
import { useNext } from "../state";

/**
 * LAN-288: read-only 7-dimension parse quality panel (reuses LAN-282 quality.json / SQLite v4).
 * Strictly monochrome — never uses orange (--lamp) and never disguises not_evaluated / raw_expired.
 */
export function QualityPanel({
  quality,
  error,
  loading,
  onRetry,
  fleet,
  mode = "full",
}: {
  quality: QualityPayload | null;
  error: Error | null;
  loading: boolean;
  onRetry: () => void;
  fleet: FleetPayload;
  mode?: "full" | "compact";
}) {
  const { link } = useNext();
  const [profile, setProfile] = useState<QualityProfileKey>("standard");

  const freshness = useMemo(() => (quality ? freshnessItems(quality) : []), [quality]);
  const matrixRows = useMemo(
    () => (quality?.available ? capabilityMatrixRows(quality, profile, fleet.devices) : []),
    [quality, profile, fleet.devices],
  );
  const groupRows = useMemo(
    () => (quality?.available ? groupsForProfile(quality, profile) : []),
    [quality, profile],
  );
  const compactIssues = useMemo(() => {
    if (!quality?.available) return [];
    const basicIssues = capabilityMatrixRows(quality, "basic", fleet.devices)
      .filter((row) => row.hasAttention)
      .map((row) => ({ ...row, profile: "basic" as const }));
    const stdIssues = capabilityMatrixRows(quality, "standard", fleet.devices)
      .filter((row) => row.hasAttention)
      .map((row) => ({ ...row, profile: "standard" as const }));
    return [...stdIssues, ...basicIssues];
  }, [quality, fleet.devices]);

  if (error) {
    return (
      <section className="pane qual-pane" aria-label="采集与解析质量">
        <Missing what="七维解析质量" error={error} onRetry={onRetry} />
      </section>
    );
  }
  if (loading && !quality) {
    return (
      <section className="pane qual-pane" aria-label="采集与解析质量">
        <Loading what="七维解析质量" />
      </section>
    );
  }
  if (!quality || !quality.available || !quality.profiles) {
    return (
      <section className="pane qual-pane" aria-label="采集与解析质量">
        <header className="qual-head">
          <h2>采集与解析质量</h2>
          <span className="qual-tag">not_evaluated</span>
        </header>
        <p className="quiet">
          {qualityReasonLabel(quality?.reason ?? "quality_missing")} ({quality?.reason ?? "quality_missing"})，不按成功或失败计入。
        </p>
        {freshness.length > 0 && <FreshnessBar items={freshness} />}
      </section>
    );
  }

  const activeBlock = quality.profiles[profile];

  return (
    <section className="pane qual-pane" aria-label="采集与解析质量">
      <header className="qual-head">
        <div>
          <h2>{mode === "full" ? "采集与解析质量 (七维指标)" : "七维解析质量概览"}</h2>
        </div>
        <div className="qual-controls">
          <div className="segments" role="group" aria-label="按巡检类型查看质量指标">
            {QUALITY_PROFILES.map((key) => (
              <button key={key} type="button" aria-pressed={profile === key} onClick={() => setProfile(key)}>
                {PROFILE_LABEL[key]}
              </button>
            ))}
          </div>
          {mode === "compact" && (
            <Link className="btn small" to={link(`${HOME}/collect`)}>
              完整能力明细
            </Link>
          )}
        </div>
      </header>

      <FreshnessBar items={freshness} />

      {activeBlock ? (
        <ul className="qual-dims" aria-label={`${PROFILE_LABEL[profile]} 七维质量指标`}>
          {QUALITY_DIMS.map(({ key, name }) => {
            const dim = activeBlock.dimensions[key];
            const state = qualityDimState(dim);
            const note = qualityDimNote(dim);
            return (
              <li key={key} className="qual-dim" data-state={state}>
                <span className="qual-dim-name">{name}</span>
                <strong className="num">{formatQualityRate(dim)}</strong>
                <span className="qual-dim-ratio mono">{formatQualityRatio(dim)}</span>
                {note && <p className="qual-dim-note">{note}</p>}
              </li>
            );
          })}
        </ul>
      ) : (
        <p className="quiet">{PROFILE_LABEL[profile]} 无质量记录 (not_evaluated)。</p>
      )}

      {mode === "full" && (
        <>
          <details className="qual-fold" open>
            <summary>
              设备能力覆盖与解析明细 ({PROFILE_LABEL[profile]}，{matrixRows.length} 台)
            </summary>
            {matrixRows.length > 0 ? (
              <CapabilityTable rows={matrixRows} link={link} />
            ) : (
              <p className="quiet">无设备级质量记录。</p>
            )}
          </details>

          {groupRows.length > 0 && (
            <details className="qual-fold">
              <summary>按机型 / 版本分组汇总 ({groupRows.length} 组，合并口径)</summary>
              <Table
                caption="机型与版本分组质量汇总"
                columns={[
                  {
                    key: "group",
                    head: "厂商 / 型号 / 版本",
                    cell: (g) => (
                      <span>
                        <b>{g.vendor}</b> {g.model} <span className="mono quiet">{g.software_version}</span>
                      </span>
                    ),
                  },
                  { key: "n", head: "台数", label: "台数", right: true, cell: (g) => g.device_count },
                  {
                    key: "cap",
                    head: "能力覆盖",
                    label: "能力覆盖",
                    right: true,
                    cell: (g) => `${formatQualityRate(g.dimensions.capability_coverage)} (${formatQualityRatio(g.dimensions.capability_coverage)})`,
                  },
                  {
                    key: "parse",
                    head: "解析成功",
                    label: "解析成功",
                    right: true,
                    cell: (g) => `${formatQualityRate(g.dimensions.parse_success)} (${formatQualityRatio(g.dimensions.parse_success)})`,
                  },
                  {
                    key: "field",
                    head: "字段覆盖",
                    label: "字段覆盖",
                    right: true,
                    cell: (g) => `${formatQualityRate(g.dimensions.field_coverage)} (${formatQualityRatio(g.dimensions.field_coverage)})`,
                  },
                  {
                    key: "out",
                    head: "输出完整",
                    label: "输出完整",
                    right: true,
                    cell: (g) => formatQualityRate(g.dimensions.output_completeness),
                  },
                ]}
                rows={groupRows}
                rowKey={(g) => `${g.profile}:${g.vendor}:${g.model}:${g.software_version}`}
              />
            </details>
          )}
        </>
      )}

      {mode === "compact" && (
        <div className="qual-issues">
          <h3>不可评估与覆盖缺口设备</h3>
          {compactIssues.length > 0 ? (
            <Table
              caption="质量缺口与不可评估设备"
              columns={[
                {
                  key: "dev",
                  head: "设备",
                  cell: (row) => (
                    <Link to={link(`${HOME}/device/${encodeURIComponent(row.deviceId)}`)}>
                      {row.hostname}
                      {row.ip ? ` (${row.ip})` : ""}
                    </Link>
                  ),
                },
                { key: "profile", head: "巡检", label: "巡检", cell: (row) => <span className="mono">{row.profile}</span> },
                {
                  key: "cap",
                  head: "能力覆盖",
                  label: "能力覆盖",
                  right: true,
                  cell: (row) => `${formatQualityRate(row.capability)} (${formatQualityRatio(row.capability)})`,
                },
                {
                  key: "parse",
                  head: "解析成功",
                  label: "解析成功",
                  right: true,
                  cell: (row) => `${formatQualityRate(row.parse)} (${formatQualityRatio(row.parse)})`,
                },
                { key: "why", head: "原因与状态", label: "原因与状态", cell: (row) => row.notes.join(" · ") || "—" },
              ]}
              rows={compactIssues}
              rowKey={(row) => `${row.profile}:${row.deviceId}`}
            />
          ) : (
            <p className="quiet">当夜已评估设备无未覆盖或解析缺口。</p>
          )}
        </div>
      )}
    </section>
  );
}

function FreshnessBar({ items }: { items: readonly { label: string; value: string; muted?: boolean }[] }) {
  return (
    <dl className="qual-fresh" aria-label="数据时效">
      {items.map((item) => (
        <div key={item.label} data-muted={item.muted || undefined}>
          <dt>{item.label}</dt>
          <dd className="mono">{item.value}</dd>
        </div>
      ))}
    </dl>
  );
}

function CapabilityTable({ rows, link }: { rows: readonly CapabilityMatrixRow[]; link: (path: string) => string }) {
  const columns: Column<CapabilityMatrixRow>[] = [
    {
      key: "device",
      head: "设备",
      cell: (row) => (
        <Link to={link(`${HOME}/device/${encodeURIComponent(row.deviceId)}`)}>
          {row.hostname}
          {row.ip ? <small className="mono quiet"> {row.ip}</small> : null}
        </Link>
      ),
    },
    {
      key: "model",
      head: "机型 / 版本",
      label: "机型",
      cell: (row) => (
        <span>
          {row.vendor} {row.model}
          <small className="mono quiet"> {row.softwareVersion}</small>
        </span>
      ),
    },
    {
      key: "cap",
      head: "能力覆盖",
      label: "能力覆盖",
      right: true,
      cell: (row) => (
        <span className="mono" data-state={qualityDimState(row.capability)}>
          {formatQualityRate(row.capability)} ({formatQualityRatio(row.capability)})
        </span>
      ),
    },
    {
      key: "parse",
      head: "解析成功",
      label: "解析成功",
      right: true,
      cell: (row) => (
        <span className="mono" data-state={qualityDimState(row.parse)}>
          {formatQualityRate(row.parse)} ({formatQualityRatio(row.parse)})
        </span>
      ),
    },
    {
      key: "field",
      head: "字段覆盖",
      label: "字段覆盖",
      right: true,
      cell: (row) => (
        <span className="mono" data-state={qualityDimState(row.field)}>
          {formatQualityRate(row.field)} ({formatQualityRatio(row.field)})
        </span>
      ),
    },
    {
      key: "output",
      head: "输出完整",
      label: "输出完整",
      right: true,
      cell: (row) => (
        <span className="mono" data-state={qualityDimState(row.output)}>
          {formatQualityRate(row.output)}
        </span>
      ),
    },
    {
      key: "notes",
      head: "状态与不可评估原因",
      label: "说明",
      cell: (row) => (row.notes.length ? row.notes.join(" · ") : "—"),
    },
  ];
  return <Table caption="设备能力覆盖与解析明细" columns={columns} rows={rows} rowKey={(row) => row.deviceId} />;
}
