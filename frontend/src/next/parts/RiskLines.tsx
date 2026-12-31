import { Link } from "react-router";
import { rank, type RiskLine } from "../lib/overview";
import { riskDetailPath } from "../lib/loop";
import { useNext } from "../state";
import { Severity } from "./Severity";

/** Risks of one device as small buttons; pressing one explains it elsewhere on the page. */
export function RiskLines({ lines, active, onPick }: { lines: readonly RiskLine[]; active?: string; onPick?: (key: string) => void }) {
  const { link } = useNext();
  if (!lines.length) return null;
  return (
    <ul className="risk-lines" aria-label="风险">
      {lines.map((line) => {
        const code = line.row.code;
        return (
          <li key={line.key}>
            <button type="button" aria-pressed={line.key === active} title={line.source || undefined} onClick={() => onPick?.(line.key)}>
              {rank(line.level) < 4 && <Severity level={line.level} />}
              {line.text}
            </button>
            {code && (
              <Link className="risk-jump" to={link(riskDetailPath(line.row.device_id, code))}>
                风险详情
              </Link>
            )}
          </li>
        );
      })}
    </ul>
  );
}
