import { useMemo } from "react";
import type { DevicePayload } from "../../../api/types";
import { gapsOf, panelNote, portsCut } from "../../lib/device";
import { buildPanel, PORT_TEXT, type Panel as PanelData, type Part, type Port } from "../../lib/panel";
import { useNext } from "../../state";

/** Ports, power and fans of the night on the night ground. Only a part with a fault carries the lamp. */
export function Panel({ device, faults, last }: { device: DevicePayload; faults: ReadonlyMap<string, string>; last: string | null }) {
  const { word } = useNext();
  const panel = useMemo(() => buildPanel(device, faults), [device, faults]);
  const gaps = gapsOf(device);
  const cut = portsCut(device);
  const drawn = panel.up + panel.down + panel.off + panel.other;
  const showPorts = !gaps.ports && !cut && drawn > 0;
  const notes = [
    panelNote(device, word, last),
    cut ? `这一夜只存了 ${cut.total} 个接口里的前 ${cut.kept} 个，画不全，请看下面「接口」里的清单。` : "",
    !gaps.ports && !cut && drawn === 0 ? "没有认出物理端口，请看下面「接口」里的清单。" : "",
  ].filter(Boolean);
  const units = panel.units.filter((unit) => unit.parts.length || unit.empty.length || (showPorts && unit.slots.length));
  return (
    <section className="panel" aria-label="设备面板">
      {units.map((unit) => (
        <div key={unit.key} className="unit">
          {unit.label && <h2>{unit.label}</h2>}
          {showPorts && (
            <div className="slots">
              {unit.slots.map((slot) => (
                <div key={slot.key} className="slot">
                  {slot.label && <b>{slot.label}</b>}
                  <div>
                    {slot.groups.map((group) => (
                      <div key={group.key} className="ports" data-wide={group.wide || undefined}>
                        <span>{group.label}</span>
                        <div role="img" aria-label={groupText(group.label, group.ports)}>
                          {group.ports.map((port) => (
                            <i key={port.name} data-port={port.state} data-fault={port.fault ? "" : undefined} title={portText(port)} />
                          ))}
                        </div>
                      </div>
                    ))}
                  </div>
                </div>
              ))}
            </div>
          )}
          {(unit.parts.length > 0 || unit.empty.length > 0) && (
            <div className="parts">
              <ul>
                {unit.parts.map((part) => (
                  <li key={part.key} data-state={part.state} title={part.detail || undefined}>
                    <PartIcon part={part} />
                    <span>{part.name}</span>
                    <span>{part.text}</span>
                  </li>
                ))}
              </ul>
              {unit.empty.length > 0 && <p>空槽：{unit.empty.join("、")}</p>}
            </div>
          )}
        </div>
      ))}
      {notes.map((note) => (
        <p key={note} className="panel-note">
          {note}
        </p>
      ))}
      {showPorts && <PanelLegend panel={panel} />}
    </section>
  );
}

const portText = (port: Port): string => `${port.name} ${port.fault ? `${PORT_TEXT[port.state]}，${port.fault}` : PORT_TEXT[port.state]}`;

function groupText(label: string, ports: readonly Port[]): string {
  const up = ports.filter((port) => port.state === "up").length;
  const bad = ports.filter((port) => port.fault).map(portText);
  return `${label}，${ports.length} 口，Up ${up} 口${bad.length ? `；${bad.join("；")}` : ""}`;
}

function PanelLegend({ panel }: { panel: PanelData }) {
  const ports = panel.units.flatMap((unit) => unit.slots.flatMap((slot) => slot.groups.flatMap((group) => group.ports)));
  const faults = [...new Set(ports.filter((port) => port.fault).map((port) => port.fault))];
  return (
    <footer>
      <span>
        <i data-port="up" />
        Up {panel.up} 口
      </span>
      <span>
        <i data-port="down" />
        Down {panel.down} 口
      </span>
      {panel.off > 0 && (
        <span>
          <i data-port="off" />
          管理关闭 {panel.off} 口
        </span>
      )}
      {panel.other > 0 && (
        <span>
          <i data-port="other" />
          状态未知 {panel.other} 口
        </span>
      )}
      {faults.map((text) => (
        <span key={text} className="panel-fault">
          <i data-port="down" data-fault="" />
          {text}
        </span>
      ))}
      <span>按接口名排列，不是实物位置</span>
    </footer>
  );
}

const BLADES = [0, 72, 144, 216, 288];

function PartIcon({ part }: { part: Part }) {
  if (part.kind === "fan") {
    return (
      <svg viewBox="0 0 40 40" aria-hidden="true">
        <circle className="ring" cx="20" cy="20" r="18" />
        {BLADES.map((turn) => (
          <path key={turn} className="blade" transform={`rotate(${turn} 20 20)`} d="M22 18C24 11 29 7 32 10 34 14 30 19 23 21Z" />
        ))}
        <circle className="hub" cx="20" cy="20" r="4" />
      </svg>
    );
  }
  return (
    <svg viewBox="0 0 40 40" aria-hidden="true">
      <rect className="ring" x="3" y="5" width="34" height="30" rx="4" />
      <path className="bars" d="M14 16v8M20 13v11M26 16v8" />
      <circle className="light" cx="31" cy="30" r="2.5" />
    </svg>
  );
}
