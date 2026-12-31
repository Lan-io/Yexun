import { useEffect, useMemo, useRef } from "react";
import { Link, useLocation } from "react-router";
import type { DevicePayload, TrendPoint } from "../../../api/types";
import { isHot } from "../../lib/board";
import { facts } from "../../lib/device";
import type { RiskLine } from "../../lib/overview";
import { buildPanel, type Part } from "../../lib/panel";
import { showFocus } from "../../lib/keys";
import { backupDevicePath } from "../../lib/loop";
import { PartIcon } from "../../parts/PartIcon";
import { useNext } from "../../state";

const KIND = { 电源: "power", 风扇: "fan" } as const;
/** Said elsewhere on the page. */
const ELSEWHERE = new Set(["设备分", "新日志"]);

/** Power supplies and fans one by one, then clock, uptime and the last backup. */
export function Hardware({ device, lines, points, ghost }: { device: DevicePayload; lines: readonly RiskLine[]; points: readonly TrendPoint[]; ghost: boolean }) {
  const { link, word } = useNext();
  const { hash } = useLocation();
  const head = useRef<HTMLHeadingElement>(null);
  // A cockpit link only changes the address. The section is mounted after the device loads, so the page brings it up.
  useEffect(() => {
    if (hash !== "#hardware") return;
    const node = head.current;
    if (!node) return;
    node.scrollIntoView({ block: "start" });
    showFocus(node);
  }, [hash]);
  const units = useMemo(
    () => (ghost ? [] : buildPanel(device, new Map()).units.filter((unit) => unit.parts.length || unit.empty.length)),
    [device, ghost],
  );
  const hot = { power: lines.some((line) => isHot(line) && line.row.code === "env_power_fault"), fan: lines.some((line) => isHot(line) && line.row.code === "env_fan_fault") };
  const known = new Set<Part["kind"]>(units.flatMap((unit) => unit.parts.map((part) => part.kind)));
  const version = ghost ? "" : (device.card.software_version ?? "").trim();
  const rows = facts(device, word, points).filter(([name, fact]) => {
    const kind = KIND[name as keyof typeof KIND];
    // The parts below say it themselves, unless they could not be judged.
    return !ELSEWHERE.has(name) && (!kind || !known.has(kind) || fact.text === "未评估");
  });
  return (
    <section className="pane hardware" id="hardware">
      <h2 ref={head} tabIndex={-1}>
        硬件与配置
      </h2>
      {units.map((unit) => (
        <div key={unit.key} className="hardware-unit">
          {unit.label && <h3>{unit.label}</h3>}
          <ul>
            {unit.parts.map((part) => (
              <li key={part.key} data-state={part.state} data-hot={(part.state === "bad" && hot[part.kind]) || undefined} title={part.detail || undefined}>
                <PartIcon part={part} />
                <span>
                  {part.name}
                  <b>{part.text}</b>
                </span>
              </li>
            ))}
          </ul>
          {unit.empty.length > 0 && <p>空槽：{unit.empty.join("、")}</p>}
        </div>
      ))}
      <dl>
        {version && (
          <div>
            <dt>系统版本</dt>
            <dd>{version}</dd>
          </div>
        )}
        {rows.map(([name, fact]) => (
          <div key={name}>
            <dt>{name}</dt>
            <dd data-bad={fact.bad || undefined}>
              {name === "配置备份" ? (
                <Link to={link(backupDevicePath(device.card.device_id, device.date))} title={fact.more}>
                  {fact.text}
                </Link>
              ) : (
                <>
                  {fact.text} {fact.more}
                </>
              )}
            </dd>
          </div>
        ))}
      </dl>
    </section>
  );
}
