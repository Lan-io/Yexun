import { useMemo, useState, type ReactNode } from "react";
import { Link } from "react-router";
import type { DevicePayload, MetaDetail, TempItem } from "../../../api/types";
import { bytes, timeOf } from "../../../lib/format";
import { roleLabel, typeLabel } from "../../../lib/status";
import { monthDay } from "../../lib/dates";
import {
  alarmView,
  amount,
  commandName,
  megabytes,
  memberValue,
  missingRiskPorts,
  placeText,
  portRows,
  portsCut,
  portsSummary,
  runsSummary,
  sensorStatus,
  temperatureSummary,
  uptimeText,
  type Members,
  type PortRow,
} from "../../lib/device";
import { portKey, portState, PORT_TEXT, type PortState } from "../../lib/panel";
import { deviceCopyText } from "../../lib/loop";
import { HOME } from "../../lib/sections";
import { faultText } from "../../lib/wording";
import { CopyButton } from "../../parts/CopyButton";
import { Severity } from "../../parts/Severity";
import { Table, type Column } from "../../parts/Table";
import { useNext } from "../../state";

const FIRST = 20;

/**
 * The rest of the page as drawers. A closed one still says in one line whether anything is wrong; one is open at a time.
 * ``open``: the drawer chosen by hand, empty for none, null for the one the night calls for.
 */
export function Sections({
  device,
  before,
  members,
  levelOf,
  more,
  open,
  onOpen,
}: {
  device: DevicePayload;
  /** The last night with an identity, when this one failed. */
  before: DevicePayload | null;
  members: Members | null;
  /** Port name → level of its risk. */
  levelOf: ReadonlyMap<string, string>;
  /** The trends that are looked at less often. */
  more: ReactNode;
  open: string | null;
  onOpen: (next: string) => void;
}) {
  const { word } = useNext();
  const failed = device.card.status === "collect_failed";
  const none = <p className="quiet">{failed ? `${word}采集失败，没有数据。` : `${word}没有数据。`}</p>;
  const levels = useMemo(() => new Map([...levelOf].map(([name, level]) => [portKey(name), level])), [levelOf]);
  const ports = useMemo(() => portRows(device, (name) => levels.get(portKey(name)) ?? ""), [device, levels]);
  const missingPorts = useMemo(() => missingRiskPorts(device, [...levelOf.keys()]), [device, levelOf]);
  const hurt = ports.some((row) => row.level);
  const { interfaces, environment, resources } = device;
  const temps = environment?.temperature?.items ?? [];
  const identity = device.identity ?? before?.identity ?? null;
  const serial = text(identity?.serial_number);

  const drawers: { key: string; name: string; summary: string; body: () => ReactNode }[] = [
    { key: "ports", name: "接口", summary: portsSummary(device), body: () => (interfaces ? <Interfaces rows={ports} cut={portsCut(device)} missingPorts={missingPorts} /> : none) },
    {
      key: "heat",
      name: "温度与内存",
      summary:
        environment || resources
          ? [
              environment ? temperatureSummary(temps, environment.temperature?.max_c) : "温度未取到",
              typeof resources?.memory?.memory_using_percent === "number" ? `内存 ${Math.round(resources.memory.memory_using_percent)}%` : "",
            ]
              .filter(Boolean)
              .join("，")
          : "—",
      body: () => (environment || resources ? <Heat device={device} temps={temps} /> : none),
    },
    ...(members
      ? [
          {
            key: "members",
            name: members.title,
            summary: members.badge.includes("台") ? `${members.rows.length} 台` : members.rows.map((row) => memberValue("role", row.role)).join("、"),
            body: () => (
              <Table
                caption={members.title}
                columns={members.columns.map(({ key, name }) => ({
                  key,
                  head: name,
                  label: name,
                  cell: (row: Record<string, unknown>) => memberValue(key, row[key]),
                }))}
                rows={members.rows}
                rowKey={(row) => JSON.stringify(row)}
              />
            ),
          },
        ]
      : []),
    {
      key: "identity",
      name: "身份与资产",
      summary: serial ? `序列号 ${serial}` : "—",
      body: () => <Identity device={device} identity={identity} from={!device.identity && before ? before.date : null} />,
    },
    { key: "commands", name: "命令执行", summary: runsSummary(device.commands), body: () => <Commands device={device} /> },
    { key: "more", name: "更多趋势", summary: "接口、告警、日志、配置大小", body: () => more },
  ];
  const chosen = open ?? (failed ? "commands" : hurt || portsCut(device) ? "ports" : "");
  const current = drawers.find(({ key }) => key === chosen);
  return (
    <>
      <div className="drawers">
        {drawers.map(({ key, name, summary }) => (
          <button key={key} type="button" className="pane" aria-expanded={key === chosen} aria-controls={key === chosen ? "drawer" : undefined} onClick={() => onOpen(key === chosen ? "" : key)}>
            <b>{name}</b>
            <span>{summary}</span>
          </button>
        ))}
      </div>
      {current && (
        <section className="pane drawer" id="drawer" aria-label={current.name} key={current.key}>
          <h2>{current.name}</h2>
          {current.body()}
        </section>
      )}
    </>
  );
}

const text = (value: unknown): string => (value === null || value === undefined ? "" : String(value).trim());

/** Alarms on the left, the log on the right. Always open: it is where one looks next. */
export function Alarms({ device }: { device: DevicePayload }) {
  const { link, word } = useNext();
  const [filter, setFilter] = useState("");
  const view = alarmView(device);
  const { alarms, analysis, card } = device;
  if (!view || !alarms) {
    return (
      <section className="pane alarms">
        <div>
          <h2>告警与日志</h2>
          <p className="quiet">{card.status === "collect_failed" ? `${word}采集失败，没有数据。` : `${word}没有数据。`}</p>
        </div>
      </section>
    );
  }
  const words = filter.trim().toLowerCase();
  const events = alarms.events.filter((line) => line.toLowerCase().includes(words));
  const judged = analysis.alarm_lines ?? [];
  return (
    <section className="pane alarms" aria-label="告警与日志">
      <div>
        <h2>活跃告警</h2>
        {view.unrated ? (
          <div className="section-warn">
            <span>活跃告警未评估：告警命令输出未识别，不能当作正常。</span>
            <Link to={link(`${HOME}/risks/parse`)}>查看解析提示</Link>
          </div>
        ) : (
          alarms.active_sample.length === 0 && (
            <p className="quiet">{view.none ? "这个型号没有活跃告警命令，看旁边的日志。" : view.active === "0" ? "无" : `${view.active} 条，没有留下原文`}</p>
          )
        )}
        {alarms.active_sample.length > 0 && (
          <div className="source">
            {alarms.active_sample.map((line, i) => (
              <div key={i}>{line}</div>
            ))}
          </div>
        )}
        <h2>简报判读</h2>
        {!analysis.present && <p className="quiet">没有简报，未判读。</p>}
        {analysis.present && judged.length === 0 && <p className="quiet">简报没有从这台设备判读出告警。</p>}
        {judged.map((row, i) => (
          <div key={i} className="judged">
            <p>
              {row.severity && <Severity level={row.severity} />}
              <span>{faultText(row)}</span>
              <span className="quiet">
                {[row.native_level ? `设备告警级别 ${row.native_level}` : "", row.repeat_count ? `重复 ${row.repeat_count} 次` : ""].filter(Boolean).join("，")}
              </span>
            </p>
            {(row.sample_full ?? row.sample) && <div className="source">{row.sample_full ?? row.sample}</div>}
          </div>
        ))}
        <p className="count">
          {[alarms.max_severity ? `最高级别 ${alarms.max_severity}` : "", `Trap ${view.traps}`, `日志缓冲 ${view.logs}`].filter(Boolean).map((item) => (
            <span key={item}>{item}</span>
          ))}
        </p>
      </div>
      <div>
        <div className="section-line">
          <h2>近期日志</h2>
          <span className="quiet">{view.last24 === "—" ? "未取到" : `近 24 小时 ${view.last24} 条`}</span>
          {card.clock_unreliable && <span className="chip">设备时间不可信</span>}
          {alarms.events.length > 0 && (
            <input type="search" placeholder="过滤日志" aria-label="过滤日志" value={filter} onChange={(event) => setFilter(event.target.value)} />
          )}
        </div>
        {events.length > 0 ? (
          <div className="source log" tabIndex={0} role="region" aria-label="近期日志">
            {events.map((line, i) => (
              <div key={i}>{line}</div>
            ))}
          </div>
        ) : (
          <p className="quiet">{alarms.events.length ? "没有符合的日志。" : view.last24 === "—" ? "近期日志未取到，不能当作没有。" : "近 24 小时没有日志。"}</p>
        )}
        {alarms.events.length > 0 && <p className="count">采集账号自身的登录和命令记录也会出现在日志里。</p>}
      </div>
    </section>
  );
}

const STATES: PortState[] = ["up", "down", "off", "other"];

function Interfaces({
  rows,
  cut,
  missingPorts,
}: {
  rows: readonly PortRow[];
  cut: { kept: number; total: number } | null;
  missingPorts: readonly string[];
}) {
  const [scope, setScope] = useState<"all" | "physical">("all");
  const [state, setState] = useState<PortState | "">("");
  const [find, setFind] = useState("");
  const physicalCount = useMemo(() => rows.filter((row) => row.physical).length, [rows]);
  const hasBoth = !cut && physicalCount > 0 && physicalCount < rows.length;
  const scoped = useMemo(
    () => (hasBoth && scope === "physical" ? rows.filter((row) => row.physical) : rows),
    [hasBoth, scope, rows],
  );
  const words = find.trim().toLowerCase();
  const found = scoped.filter((row) => (!state || portState(row.state) === state) && `${row.name} ${row.line}`.toLowerCase().includes(words));
  const count = (key: PortState) => scoped.filter((row) => portState(row.state) === key).length;
  const columns: Column<PortRow>[] = [
    {
      key: "name",
      head: "接口",
      cell: (row) => (
        <span className="port-name">
          <span className="mono">{row.name}</span>
          {row.level && <Severity level={row.level} />}
        </span>
      ),
    },
    { key: "state", head: "状态", label: "状态", cell: (row) => PORT_TEXT[portState(row.state)] },
    { key: "line", head: "采集原文", label: "采集原文", cell: (row) => <span className="mono raw">{row.line}</span> },
  ];
  return (
    <>
      {cut && missingPorts.length > 0 && (
        <p className="section-warn">
          当夜只存了 {cut.kept}/{cut.total} 行接口，风险涉及的 {missingPorts.join("、")} 未在已存清单中。
        </p>
      )}
      <div className="section-line">
        {hasBoth && (
          <div className="segments" role="group" aria-label="接口范围">
            <button type="button" aria-pressed={scope === "all"} onClick={() => setScope("all")}>
              全部（含逻辑口）<span>{rows.length}</span>
            </button>
            <button type="button" aria-pressed={scope === "physical"} onClick={() => setScope("physical")}>
              仅物理口<span>{physicalCount}</span>
            </button>
          </div>
        )}
        <div className="segments" role="group" aria-label="按状态筛选接口">
          {(["", ...STATES.filter((key) => count(key) > 0)] as const).map((key) => (
            <button key={key} type="button" aria-pressed={state === key} onClick={() => setState(key)}>
              {key ? PORT_TEXT[key] : cut ? "已存" : "全部"}
              <span>{key ? count(key) : cut ? `${cut.kept}/${cut.total}` : scoped.length}</span>
            </button>
          ))}
        </div>
        <input type="search" placeholder="接口名或描述" aria-label="过滤接口" value={find} onChange={(event) => setFind(event.target.value)} />
      </div>
      <Short key={`${scope} ${state} ${words}`} rows={found} what="个接口">
        {(shown) => <Table caption="接口" columns={columns} rows={shown} rowKey={(row) => row.name} />}
      </Short>
      <p className="count">
        {cut && `这一夜只存了 ${cut.kept}/${cut.total} 行接口，上方筛选仅计已存行，按钮摘要为全部 ${cut.total} 个接口（含逻辑口）的合计。`}
        先列有风险的端口，其余按接口名。误码是端口累计计数，只作提示，不定级、不扣分。
      </p>
    </>
  );
}

/** Long lists start with their first rows. */
function Short<T>({ rows, what, children }: { rows: readonly T[]; what: string; children: (rows: readonly T[]) => ReactNode }) {
  const [all, setAll] = useState(false);
  if (!rows.length) return <p className="quiet">没有符合的内容。</p>;
  const short = !all && rows.length > FIRST + 4;
  return (
    <>
      {children(short ? rows.slice(0, FIRST) : rows)}
      {short && (
        <button type="button" className="btn small section-all" onClick={() => setAll(true)}>
          显示全部 {rows.length} {what}
        </button>
      )}
    </>
  );
}

function Heat({ device, temps }: { device: DevicePayload; temps: readonly TempItem[] }) {
  const { resources, card, analysis } = device;
  const degree = (value: number | null | undefined) => (typeof value === "number" ? `${Math.round(value)}` : "—");
  const columns: Column<TempItem>[] = [
    { key: "place", head: "位置", label: "位置", cell: placeText },
    { key: "sensor", head: "传感器", label: "传感器", cell: (row) => row.sensor || "—" },
    { key: "now", head: "当前", label: "当前", right: true, cell: (row) => (typeof row.current_c === "number" ? `${degree(row.current_c)}°C` : "—") },
    {
      key: "limits",
      head: "下限 / 上限",
      label: "下限 / 上限",
      right: true,
      cell: (row) => (typeof row.upper_c === "number" ? `${degree(row.lower_c)} / ${degree(row.upper_c)}°C` : "上限未标"),
    },
    { key: "status", head: "状态", label: "状态", cell: (row) => sensorStatus(row.status) },
  ];
  const memory = resources?.memory;
  const slots = memory?.slots?.length
    ? memory.slots.map((slot, i) => ({
        place: `第 ${i + 1} 组`,
        percent: slot.using_percent,
        used: megabytes(slot.used_kb),
        total: megabytes(slot.total_kb),
      }))
    : memory
      ? [{ place: "整机", percent: memory.memory_using_percent, used: amount(memory.used), total: amount(memory.total) }]
      : [];
  const ranks = [
    typeof card.cpu === "number" && analysis.cpu_rank ? `CPU ${Math.round(card.cpu)}%，全网第 ${analysis.cpu_rank}` : "",
    typeof card.memory === "number" && analysis.memory_rank ? `内存 ${Math.round(card.memory)}%，全网第 ${analysis.memory_rank}` : "",
  ].filter(Boolean);
  return (
    <div className="columns">
      <div>
        <h3>温度传感器</h3>
        {temps.length ? (
          <Short rows={temps} what="个传感器">
            {(shown) => <Table caption="温度传感器" columns={columns} rows={shown} rowKey={(row) => `${temps.indexOf(row)}`} />}
          </Short>
        ) : (
          <p className="quiet">没有传感器数据。</p>
        )}
      </div>
      <div>
        <h3>各槽内存</h3>
        {slots.length ? (
          <Table
            caption="各槽内存"
            columns={[
              { key: "place", head: "槽位", label: "槽位", cell: (row) => row.place },
              {
                key: "percent",
                head: "使用率",
                label: "使用率",
                right: true,
                cell: (row) => (typeof row.percent === "number" ? `${Math.round(row.percent)}%` : "—"),
              },
              { key: "size", head: "已用 / 总量", label: "已用 / 总量", right: true, cell: (row) => `${row.used} / ${row.total}` },
            ]}
            rows={slots}
            rowKey={(row) => row.place}
          />
        ) : (
          <p className="quiet">没有内存数据。</p>
        )}
        {ranks.length > 0 && (
          <p className="count">
            {ranks.map((item) => (
              <span key={item}>{item}</span>
            ))}
          </p>
        )}
      </div>
    </div>
  );
}

function Identity({ device, identity, from }: { device: DevicePayload; identity: Record<string, unknown> | null; from: string | null }) {
  const { card, clock } = device;
  const inventory = device.inventory ?? {};
  const say = (value: unknown) => text(value) || "—";
  const version = text(identity?.software_version);
  const others = ["vrp_version", "comware_version", "conplat_version", "software_release"]
    .map((key) => text(identity?.[key]))
    .filter((value, i, all) => value && value !== version && all.indexOf(value) === i);
  const own: [string, ReactNode][] = [
    ["型号", say(identity?.model ?? card.model_full ?? card.model)],
    ["系统版本", <span className="mono">{say(version || card.software_version)}</span>],
    ...others.map((value): [string, ReactNode] => ["内部版本", <span className="mono">{value}</span>]),
    ["主序列号", <span className="mono">{say(identity?.serial_number)}</span>],
    [
      "设备时间",
      <>
        <span className="mono">{say(clock?.device_time)}</span>
        {card.clock_unreliable && <b>设备时间不可信</b>}
      </>,
    ],
    ["NTP", say(clock?.ntp_detail)],
    ["运行时长", uptimeText(card.uptime_minutes)],
  ];
  const tags = card.tags.join("、");
  const asset: [string, ReactNode][] = [
    [
      "设备编号",
      <span className="id-copy mono">
        {card.device_id}
        <CopyButton text={deviceCopyText(card.device_id)} label={`复制设备编号 ${card.device_id}`} />
      </span>,
    ],
    ["管理地址", <span className="mono">{say(card.management_ip)}</span>],
    ["站点", say(card.site)],
    ["类型和角色", `${typeLabel(card.device_type)}，${roleLabel(card.role)}`],
    ["标签", tags || "无"],
    ["巡检", card.enabled === false ? "已停用" : "启用"],
    ["最近核验", say(inventory.last_verified)],
    ["备注", say(inventory.notes)],
  ];
  const list = (key: string) => (Array.isArray(identity?.[key]) ? (identity[key] as unknown[]).map(text).filter(Boolean) : []);
  const serials = [...new Set([...list("serial_numbers"), ...list("esns")])];
  return (
    <>
      <div className="columns">
        {[own, asset].map((rows, i) => (
          <dl key={i} className="facts">
            {rows.map(([name, value], k) => (
              <div key={`${name}${k}`}>
                <dt>{name}</dt>
                <dd>{value}</dd>
              </div>
            ))}
          </dl>
        ))}
      </div>
      {serials.length > 0 && (
        <>
          <h3>部件序列号</h3>
          <ul className="serials mono">
            {serials.map((serial) => (
              <li key={serial}>{serial}</li>
            ))}
          </ul>
        </>
      )}
      {from && <p className="count">型号、版本和序列号取自 {monthDay(from)} 的数据。</p>}
    </>
  );
}

function Commands({ device }: { device: DevicePayload }) {
  const { basic, standard } = device.commands;
  const runs: [string, MetaDetail | null][] = [
    ["基础巡检", basic],
    ["标准巡检", standard],
  ];
  const told = runs.some(([, meta]) => meta && meta.commands.length > 0);
  if (!told) {
    return (
      <Table
        caption="命令执行"
        columns={[
          { key: "run", head: "巡检", label: "巡检", cell: ([name]) => name },
          { key: "start", head: "开始", label: "开始", cell: ([, meta]) => <span className="mono">{timeOf(meta?.started_at)}</span> },
          { key: "result", head: "结果", label: "结果", cell: ([, meta]) => (!meta ? "没有记录" : meta.success === false ? "失败" : "成功") },
          { key: "why", head: "原因", label: "原因", cell: ([, meta]) => meta?.error || "—" },
        ]}
        rows={runs}
        rowKey={([name]) => name}
      />
    );
  }
  return (
    <div className="columns">
      {runs.map(([name, meta]) => (
        <div key={name}>
          <h3>
            {name}
            {meta?.started_at && (
              <small>
                {timeOf(meta.started_at)} 至 {timeOf(meta.finished_at)}
              </small>
            )}
          </h3>
          {meta?.error && <p className="run-error">{meta.error}</p>}
          {meta?.commands.length ? (
            <Table
              caption={`${name}的命令`}
              columns={[
                { key: "part", head: "分区", label: "分区", cell: (row) => commandName(row.name) },
                {
                  key: "command",
                  head: "命令",
                  label: "命令",
                  cell: (row) => (
                    <span className="command">
                      <span className="mono">{row.command}</span>
                      {row.error && <small>{row.error}</small>}
                    </span>
                  ),
                },
                { key: "ok", head: "结果", label: "结果", cell: (row) => (row.ok ? "成功" : <b>失败</b>) },
                { key: "size", head: "大小", label: "大小", right: true, cell: (row) => bytes(row.bytes) },
              ]}
              rows={meta.commands}
              rowKey={(row) => `${row.name}${row.command}`}
            />
          ) : (
            <p className="quiet">{meta ? "没有命令记录。" : "没有这次巡检的记录。"}</p>
          )}
        </div>
      ))}
    </div>
  );
}
