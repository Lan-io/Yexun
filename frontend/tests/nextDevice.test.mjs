// LAN-245: words and figures of the device page.
import assert from "node:assert/strict";
import test from "node:test";
import {
  alarmView,
  amount,
  backupMarks,
  errorText,
  facts,
  isInterfacePortName,
  lastCollected,
  lastText,
  membersOf,
  missingRiskPorts,
  monthsOf,
  otherWarnings,
  panelNote,
  portRows,
  portsCut,
  portsSummary,
  quietNote,
  riskNights,
  runsSummary,
  temperatureSummary,
  topOf,
  unparsedView,
  uptimeText,
} from "../src/next/lib/device.ts";
import { portCounts } from "../src/next/lib/chassis.ts";
import { riskBand } from "../src/next/lib/nights.ts";
import { buildPanel, portKey } from "../src/next/lib/panel.ts";

const DAY = "2026-12-23";
const row = (name, state = "up") => ({ name, state, line: `${name}   ${state}  0` });
const device = (more = {}, card = {}) => ({
  date: DAY,
  card: { device_id: "dev-01", status: "healthy", tags: [], backup: {}, device_score: 100, uptime_minutes: 521280, ...card },
  environment: { power: { items: [] }, fans: { items: [] } },
  interfaces: { totals: { total: 2, up: 1, down: 1 }, sample: [row("GE1/0/1"), row("GE1/0/2", "down")] },
  stack: null,
  clock: { ntp_synchronized: true },
  alarms: { active_count: 0, active_sample: [], trap_count: 0, log_count: 5, recent_log_last_24h_count: 2, events: [], inputs: { alarms: ["alarm_active"] } },
  commands: { basic: null, standard: null },
  analysis: { present: true, parse_warnings: [] },
  ...more,
});
const point = (date, more = {}) => ({ date, present: true, status: "healthy", backup_bytes: 100, ...more });
const fact = (dev, name, points = []) => Object.fromEntries(facts(dev, "昨夜", points))[name];
const warn = (message) => ({ device_id: "dev-01", code: "command_failed", message });

test("the last success is an earlier night that was really collected", () => {
  const points = [
    point("2026-12-19"),
    point("2026-12-20", { status: "collect_failed" }),
    point("2026-12-21", { status: "no_data", present: false }),
    point(DAY, { status: "collect_failed" }),
  ];
  assert.equal(lastCollected(points, DAY), "2026-12-19");
  assert.equal(lastText("2026-12-19"), "上次成功：12月19日");
  assert.equal(lastText(lastCollected(points.slice(1), DAY)), "近 30 夜没有成功过");
});

test("a failed night names what is missing and shows no older value", () => {
  const none = { environment: null, interfaces: null, clock: null, alarms: null };
  const failed = device(none, { status: "collect_failed", uptime_minutes: null, device_score: 92, backup: { status: "missing_today" } });
  assert.equal(panelNote(failed, "昨夜", "2026-12-22"), "昨夜采集失败，没有端口、电源和风扇数据。上次成功：12月22日。");
  for (const name of ["电源", "风扇", "时钟", "运行时长", "新日志"]) assert.equal(fact(failed, name).text, "—", name);
  assert.deepEqual(fact(failed, "设备分"), { text: "92", more: "扣 8" });
  assert.equal(fact(failed, "配置备份", [point("2026-12-22"), point(DAY)]).text, "昨夜缺失，上次 12月22日");
  assert.equal(alarmView(failed), null);
  assert.equal(portsSummary(failed), "—");
});

test("half a night is said as half: what was collected stays", () => {
  assert.equal(panelNote(device({ environment: null }, { status: "collect_failed" }), "昨夜", null), "昨夜采集失败，没有电源和风扇数据。近 30 夜没有成功过。");
  assert.equal(panelNote(device(), "昨夜", null), "");
});

test("power and fans: counted without empty slots, never normal when nobody said so", () => {
  const env = (power, fans) => device({ environment: { power: { items: power }, fans: { items: fans } } });
  const psu = (state, online = "Present") => ({ state, online });
  assert.equal(fact(env([psu("Supply"), psu("Supply"), psu("NotSupply"), psu("-", "Absent")], []), "电源").text, "3 个，供电 2 个");
  assert.equal(fact(env([psu("Normal"), psu("Normal")], []), "电源").text, "2 个，全部正常");
  assert.deepEqual(fact(env([], [psu("Fault"), psu("Normal")]), "风扇"), { text: "2 个，故障 1 个", bad: true });
  assert.equal(fact(env([], [psu(null), psu(null)]), "风扇").text, "2 个，没有故障");
  const unread = { ...env([], [psu("Normal")]), analysis: { present: true, parse_warnings: [warn("风扇采集命令全部失败，风扇状态未评估，不得当作正常。")] } };
  assert.equal(fact(unread, "风扇").text, "未评估");
});

test("backup words follow the report, and an unknown state is not good news", () => {
  const say = (backup) => fact(device({}, { backup }), "配置备份", [point("2026-12-20")]).text;
  assert.equal(say({ status: "changed" }), "昨夜已备份，有变化");
  assert.equal(say({ status: "unchanged" }), "昨夜已备份，无变化");
  assert.equal(say({ collected: true }), "昨夜已备份，未和上一次比较");
  assert.equal(say({ collected: false }), "昨夜缺失，上次 12月20日");
  assert.equal(say({}), "—");
});

test("active alarms: none, not rated and not asked are three things", () => {
  const view = (alarms, warnings = []) =>
    alarmView(device({ alarms: { ...device().alarms, ...alarms }, analysis: { present: true, parse_warnings: warnings } }));
  assert.equal(view({}).summary, "无活跃告警，近 24 小时日志 2 条");
  assert.equal(view({ active_count: 3 }).summary, "活跃告警 3 条，近 24 小时日志 2 条");
  for (const odd of [view({ outcome: "unevaluated" }), view({ active_count: null }), view({}, [warn("活跃告警采集命令全部失败，活跃告警状态未评估，不得当作正常。")])]) {
    assert.equal(odd.unrated, true);
    assert.equal(odd.active, "未评估");
    assert.match(odd.summary, /^活跃告警未评估/);
  }
  // DPtech has no command for the active alarm table.
  const without = view({ inputs: { alarms: [] } });
  assert.deepEqual([without.none, without.unrated, without.active], [true, false, "—"]);
  assert.equal(without.summary, "近 24 小时日志 2 条");
  const lost = view({}, [warn("近期日志采集命令全部失败，近期日志状态未评估，不得当作正常。"), warn("Trap 缓冲采集命令全部失败")]);
  assert.deepEqual([lost.logs, lost.last24, lost.traps], ["—", "—", "—"]);
  assert.match(lost.summary, /近期日志未取到/);
});

test("warnings said in the alarm section are not said twice, and total stays aligned", () => {
  const list = [warn("活跃告警未评估"), warn("Trap 缓冲未评估"), warn("近期日志未评估"), warn("NTP状态未评估")];
  const rest = otherWarnings(list);
  assert.deepEqual(rest.map((item) => item.message), ["NTP状态未评估"]);
  const view = unparsedView(list);
  assert.deepEqual([view.total, view.inAlarms, view.shown.length], [4, 3, 1]);
  assert.equal(view.heading, "共 4 项输出未解析，按「未评估」处理，不能当作正常（另 3 项见下方「告警与日志」）。");
  const solo = unparsedView([warn("NTP状态未评估")]);
  assert.equal(solo.heading, "1 项输出未解析，按「未评估」处理，不能当作正常。");
  assert.equal(unparsedView(list.slice(0, 3)).heading, "");
});

test("a night that kept 50 rows counts as before and says so", () => {
  const cut = device({ interfaces: { totals: { total: 232, up: 44, down: 187, admin_down: 1, error_in_sum: 0, error_out_sum: 0 }, sample: [row("GE1/0/1")] } });
  assert.deepEqual(portsCut(cut), { kept: 1, total: 232 });
  assert.equal(portsSummary(cut), "Up 44，Down 187，管理关闭 1，含逻辑口，仅存 1/232 行，误码 0");
  assert.equal(portsCut(device()), null);
});

test("missing risk ports are reported only for interface names on truncated samples", () => {
  assert.deepEqual(
    ["GigabitEthernet4/1/2", "40GE1/0/1", "Vlanif522", "CHASSIS 1", "Optical4"].map(isInterfacePortName),
    [true, true, true, false, false],
  );
  const cut = device({
    interfaces: {
      totals: { total: 56, up: 39, down: 16, admin_down: 1 },
      sample: [row("GigabitEthernet4/1/2(10G)"), row("GigabitEthernet4/0/8(10G)"), row("Vlanif522")],
    },
  });
  assert.deepEqual(
    missingRiskPorts(cut, ["GigabitEthernet4/1/2", "GigabitEthernet4/0/8", "40GE1/0/1", "40GE1/0/1", "CHASSIS 1", "Optical4", "Vlanif522"]),
    ["40GE1/0/1"],
  );
  assert.deepEqual(missingRiskPorts(device(), ["40GE1/0/1"]), []);
});

test("the port summary counts what the panel draws", () => {
  const whole = device({ interfaces: { totals: { total: 3, up: 2, down: 1, error_in_sum: 214, error_out_sum: 0 }, sample: [row("GE1/0/1"), row("GE1/0/2", "down"), row("Vlanif10")] } });
  assert.equal(portsSummary(whole), "Up 1，Down 1，另有逻辑口 1 个，误码 入 214，出 0");
  assert.equal(errorText({ error_in_sum: null, error_out_sum: null }), "误码未上报");
});

test("ports with a risk come first; the collected line keeps its words", () => {
  const rows = portRows(device({ interfaces: { totals: {}, sample: [row("Vlanif2"), row("GE1/0/10"), row("GE1/0/2", "down")] } }), (name) => (name === "GE1/0/10" ? "P2" : ""));
  assert.deepEqual(rows.map((item) => item.name), ["GE1/0/10", "GE1/0/2", "Vlanif2"]);
  assert.deepEqual(rows.map((item) => item.physical), [true, true, false]);
  assert.equal(rows[1].line, "down  0");
});

test("heat, memory and uptime in plain words", () => {
  const sensor = (status) => ({ status, current_c: 40 });
  assert.equal(temperatureSummary([sensor("Normal"), sensor("NORMAL")], 54), "最高 54°C，传感器 2 个，状态正常");
  assert.equal(temperatureSummary([sensor("Normal"), sensor("AboveUpper")], 59), "最高 59°C，传感器 2 个，1 个不正常");
  assert.equal(temperatureSummary([sensor(undefined)], 40), "最高 40°C，传感器 1 个");
  assert.equal(temperatureSummary([], null), "没有温度数据");
  assert.equal(amount("2470445056 bytes"), "2,356 MB");
  assert.equal(amount("1118888 kbytes"), "1,093 MB");
  assert.equal(amount("2 GB"), "2 GB");
  assert.deepEqual([uptimeText(521280), uptimeText(2207693), uptimeText(90), uptimeText(null)], ["362 天", "4 年 73 天", "1 小时", "—"]);
});

test("a device on its own has no member section", () => {
  assert.equal(membersOf({ stack: { stack_type: "irf", members: [{ chassis_id: 1 }] } }), null);
  assert.equal(membersOf({ stack: { stack_type: null, members: [] } }), null);
  assert.equal(membersOf({ stack: null }), null);
  const pair = membersOf({ stack: { stack_type: "css", members: [{ priority: 1, chassis_id: 1, role: "Master", mac: null }, { chassis_id: 2, role: "Standby", odd: "x" }] } });
  assert.deepEqual([pair.title, pair.badge, pair.columns.map((c) => c.name)], ["集群成员", "2 台集群", ["成员", "角色", "优先级", "odd"]]);
  assert.equal(membersOf({ stack: { stack_type: "hotbackup", members: [{ role: "Master" }] } }).title, "双机热备");
});

test("runs: both failed, one half done, not recorded", () => {
  const run = (ok, all, success = true) => ({ success, commands: Array.from({ length: all }, (_, i) => ({ ok: i < ok })) });
  assert.equal(runsSummary({ basic: run(6, 6), standard: run(5, 6) }), "基础巡检 6/6，标准巡检 5/6");
  assert.equal(runsSummary({ basic: run(0, 0, false), standard: run(0, 0, false) }), "两次巡检均未成功");
  assert.equal(runsSummary({ basic: run(6, 6), standard: null }), "基础巡检 6/6，标准巡检 没有记录");
});

test("30 nights at a turn of the year, and configuration marks", () => {
  assert.deepEqual(monthsOf(["2026-12-31", "2027-01-01", "2027-01-30"]), ["2026-12", "2027-01"]);
  assert.deepEqual(
    backupMarks(["d1", "d2", "d3", "d4"], [{ date: "d1", status: "changed" }, { date: "d2", status: "unchanged" }, { date: "d3", status: "missing" }]),
    ["changed", "same", "missing", "none"],
  );
});

test("the band of one risk never turns an unknown night into a quiet one", () => {
  const night = (state, severity = null, ports = []) => ({ date: "d", state, severity, ports });
  const band = (code, nights, own) => riskBand(nights, own, code);
  assert.deepEqual(
    band(
      "env_fan_fault",
      [night("not_collected"), night("no_report"), night("not_collected"), night("not_collected"), night("absent"), night("present", "P1"), night("present", null)],
      ["absent", "no-report", "failed-p0", "unrated", "p2", "p1", "p1"],
    ),
    ["absent", "no-report", "failed", "unrated", "ok", "p1", "unrated"],
  );
  assert.deepEqual(band("collect_fail", [night("present", "P1"), night("present", "P0")], ["failed", "failed-p0"]), ["failed", "failed-p0"]);
  // One row per device and code: another port last week is not this port's problem.
  const down = [night("present", "P2", ["ge1/0/1"]), night("present", "P2", ["ge1/0/1", "ge1/0/9"]), night("present", "P2"), night("present", "P2", ["ge1/0/9"])];
  assert.deepEqual(band("alarm_port_down", down, ["p2", "p2", "p2", "p2"]), ["ok", "p2", "p2", "p2"]);
});

test("a night with nothing to say about the device says so, and not what the device is", () => {
  const row = { card: {}, lines: [], failed: false, measured: false, note: "华为核心", unparsed: 0, group: "none" };
  assert.equal(quietNote(row, false, "昨夜", false), "当夜没有巡检这台设备，风险未评定。");
  assert.equal(quietNote({ ...row, card: { enabled: false }, note: "已停用巡检" }, false, "昨夜", false), "已停用巡检。");
  assert.equal(quietNote({ ...row, note: "昨夜未巡检" }, true, "昨夜", false), "昨夜未巡检。");
  assert.equal(quietNote({ ...row, measured: true }, false, "昨夜", false), "没有简报，暂无风险评定。");
  assert.equal(quietNote({ ...row, measured: true, group: "ok" }, true, "昨夜", false), "昨夜无风险。");
  assert.equal(quietNote({ ...row, failed: true }, false, "昨夜", false), "");
  assert.equal(quietNote(undefined, false, "昨夜", false), "");
});

test("nights with a risk are counted out of those that were judged", () => {
  assert.deepEqual(riskNights(["ok", "p1", "p3", "failed", "no-report", "unrated", "absent"]), { risky: 3, judged: 4 });
  assert.deepEqual(riskNights(["no-report", "absent"]), { risky: 0, judged: 0 });
});

test("a scale without a fixed top leaves room over the highest value, and has one with no value at all", () => {
  assert.equal(topOf([40, null, 60]), 75);
  assert.ok(topOf([]) > 0 && topOf([0, null]) > 0);
});

test("the counts under the drawing include management ports; management ports are also listed by name", () => {
  const sample = [row("GE1/0/1"), row("GE1/0/2", "down"), row("GE1/0/3", "down"), row("Vlanif10"), row("MEth0/0/1")];
  const panel = buildPanel(device({ interfaces: { totals: { total: 5 }, sample } }), new Map());
  const { all, management } = portCounts(panel, new Set([portKey("GE1/0/3")]));
  assert.deepEqual(all, { up: 2, down: 2, off: 0, other: 0, hot: 1 });
  assert.deepEqual(management.map((port) => port.name), ["MEth0/0/1"]);
});
