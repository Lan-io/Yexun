import type { DeviceCard, RiskRow } from "../../api/types";
import { evidence } from "../../lib/evidence";
import { codeLabel, severityRank } from "../../lib/status";
import { useWidth } from "../../lib/useWidth";

const SKY = 146;
const TALL = 112;

/** The device as one house: a window per port. Its problems stand beside it in the sky. */
export function Facade({ card, risks, judged }: { card: DeviceCard; risks: RiskRow[]; judged: boolean }) {
  const [ref, width] = useWidth();
  const p = card.interfaces;
  const total = p?.total ?? 0;
  const dark = !card.data_present || card.status === "collect_failed" || total === 0;
  const sorted = [...risks].sort((a, b) => severityRank(a.severity) - severityRank(b.severity));
  const real = sorted.filter((r) => severityRank(r.severity) < 3);
  const calm = judged && !real.length && (card.status === "healthy" || card.status === "info");
  // As many floors as keep the house taller than wide, down to windows of 4 px.
  const room = Math.max(80, Math.min(width * (width < 500 ? 1 : 0.42), width - (real.length ? 190 : 0)));
  let pitch = 16;
  let rows = 1;
  let cols = 1;
  for (; pitch > 5; pitch -= 1) {
    rows = Math.max(1, Math.floor((TALL - 8) / pitch));
    cols = Math.ceil(Math.max(1, total) / rows);
    if (cols * pitch + 8 <= room && cols >= 5) break;
  }
  if (total && total / cols < rows) rows = Math.ceil(total / cols);
  const w = dark ? 120 : cols * pitch + 8;
  const h = dark ? 64 : rows * pitch + 8;
  const kind = (i: number) => (i < (p?.up ?? 0) ? "up" : i < (p?.up ?? 0) + (p?.down ?? 0) ? "down" : "off");
  const win = Math.max(3, Math.round(pitch * 0.62));
  const named = real.slice(0, 3);
  return (
    <div className="yx-sky-field yx-facade" ref={ref}>
      <svg
        width={Math.max(0, width)}
        height={SKY}
        role="img"
        aria-label={dark ? "这一夜没有端口数据" : `${total} 个端口，up ${p?.up ?? 0}，down ${p?.down ?? 0}，关闭 ${p?.admin_down ?? 0}`}
      >
        {width > 0 && (
          <g className="yx-house" data-dark={dark || undefined} data-calm={calm ? "" : undefined}>
            <rect className="yx-wall" x={dark ? 0.5 : 0} y={SKY - h} width={w} height={h} />
            {!dark &&
              Array.from({ length: total }, (_, i) => (
                <rect
                  key={i}
                  className="yx-window"
                  data-on={kind(i) === "up" || undefined}
                  data-off={kind(i) === "off" || undefined}
                  x={5 + (i % cols) * pitch}
                  y={SKY - pitch - Math.floor(i / cols) * pitch}
                  width={win}
                  height={win}
                />
              ))}
          </g>
        )}
      </svg>
      {width > 0 && (
        <ul className="yx-facade-why" style={{ left: w + (width < 500 ? 18 : 34) }}>
          {named.map((r, i) => (
            <li key={i}>
              <span className="yx-star" data-s={(r.severity ?? "").toUpperCase()} data-dark={dark || undefined}>
                <i />
              </span>
              <a href="#sec-risk">
                <b>{codeLabel(r.code)}</b> {evidence(r)}
              </a>
            </li>
          ))}
          {real.length > named.length && <li className="yx-facade-more">还有 {real.length - named.length} 条</li>}
        </ul>
      )}
    </div>
  );
}
