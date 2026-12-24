import { rank, type RiskLine } from "../lib/overview";
import { Severity } from "./Severity";

/** Risks of one device as small buttons; pressing one explains it elsewhere on the page. */
export function RiskLines({ lines, active, onPick }: { lines: readonly RiskLine[]; active?: string; onPick?: (key: string) => void }) {
  if (!lines.length) return null;
  return (
    <ul className="risk-lines" aria-label="风险">
      {lines.map((line) => (
        <li key={line.key}>
          <button type="button" aria-pressed={line.key === active} title={line.source || undefined} onClick={() => onPick?.(line.key)}>
            {rank(line.level) < 4 && <Severity level={line.level} />}
            {line.text}
          </button>
        </li>
      ))}
    </ul>
  );
}
