import type { DeviceCard, RiskRow } from "../../api/types";
import { evidence } from "../../lib/evidence";
import { codeLabel, severityRank } from "../../lib/status";
import { useWidth } from "../../lib/useWidth";

/** A floor with a problem and its line of text. */
const FLOOR = 24;

/** The device as one house: a window per port, and on top a floor per problem with its name beside it. */
export function Facade({ card, risks, judged }: { card: DeviceCard; risks: RiskRow[]; judged: boolean }) {
  const [ref, width, sky] = useWidth();
  const tall = sky - 14;
  const p = card.interfaces;
  const total = p?.total ?? 0;
  const dark = !card.data_present || card.status === "collect_failed" || total === 0;
  const sorted = [...risks].sort((a, b) => severityRank(a.severity) - severityRank(b.severity));
  const real = sorted.filter((r) => severityRank(r.severity) < 3);
  const calm = judged && !real.length && (card.status === "healthy" || card.status === "info");
  const named = real.slice(0, 3);
  const top = named.length * FLOOR;
  // As many floors of ports as keep the house narrower than its room, down to windows of 4 px.
  const room = Math.max(80, Math.min(width * (width < 500 ? 1 : 0.42), width - (real.length ? 190 : 0)));
  let pitch = 16;
  let rows = 1;
  let cols = 1;
  for (; pitch > 5; pitch -= 1) {
    rows = Math.max(1, Math.floor((tall - top - 8) / pitch));
    cols = Math.ceil(Math.max(1, total) / rows);
    if (cols * pitch + 8 <= room && cols >= 5) break;
  }
  if (total && total / cols < rows) rows = Math.ceil(total / cols);
  const w = dark ? 120 : Math.max(cols * pitch + 8, 56);
  const h = dark ? Math.max(64, top + 12) : top + rows * pitch + 8;
  const roof = sky - h;
  const kind = (i: number) => (i < (p?.up ?? 0) ? "up" : i < (p?.up ?? 0) + (p?.down ?? 0) ? "down" : "off");
  const win = Math.max(3, Math.round(pitch * 0.62));
  return (
    <div className="yx-sky-field yx-facade" ref={ref}>
      <svg
        width={Math.max(0, width)}
        height={sky}
        role="img"
        aria-label={dark ? "这一夜没有端口数据" : `${total} 个端口，up ${p?.up ?? 0}，down ${p?.down ?? 0}，关闭 ${p?.admin_down ?? 0}`}
      >
        <defs>
          <linearGradient id="yx-house-wall" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0" stopColor="#172135" />
            <stop offset="1" stopColor="#0c121d" />
          </linearGradient>
        </defs>
        {width > 0 && (
          <g className="yx-house" data-dark={dark || undefined} data-s={(dark && named[0]?.severity?.toUpperCase()) || undefined} data-calm={calm ? "" : undefined}>
            <rect className="yx-wall" fill="url(#yx-house-wall)" x={dark ? 0.5 : 0} y={roof} width={w} height={h} />
            {!dark && <path className="yx-rim" d={`M0 ${roof}h${w}v1H1V${sky}H0z`} />}
            {!dark &&
              Array.from({ length: total }, (_, i) => (
                <rect
                  key={i}
                  className="yx-window"
                  data-on={kind(i) === "up" || undefined}
                  data-off={kind(i) === "off" || undefined}
                  x={5 + (i % cols) * pitch}
                  y={sky - pitch - Math.floor(i / cols) * pitch}
                  width={win}
                  height={win}
                />
              ))}
          </g>
        )}
        {width > 0 &&
          named.map((r, i) => (
            <g key={i} className="yx-house" data-s={(r.severity ?? "").toUpperCase()}>
              {!dark && <rect className="yx-floor" x="5" y={roof + 6 + i * FLOOR} width={w - 10} height={FLOOR - 8} />}
              <path className="yx-call" d={`M${dark ? w : w - 5} ${roof + 5.5 + (i + 0.5) * FLOOR - 4 + 1}h${dark ? 20 : 25}`} />
            </g>
          ))}
      </svg>
      {width > 0 && (
        <ul className="yx-facade-why" style={{ left: w + 28, top: roof + 2 }}>
          {named.map((r, i) => (
            <li key={i}>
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
