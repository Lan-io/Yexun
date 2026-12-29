import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { dayChanges } from "../src/lib/changes.ts";
import {
  FAULT_WORDS,
  blocksOf,
  buildOverview,
  groupName,
  headline,
  inGroup,
  kindsOf,
  nightCaption,
  portsInUse,
  readingsOf,
  remarksOf,
  replacedText,
} from "../src/next/lib/overview.ts";

const card = (device_id, status = "healthy", extra = {}) => ({
  device_id,
  hostname: `SITE-A-${device_id}`,
  management_ip: "192.0.2.1",
  vendor: "Huawei",
  role: "access",
  status,
  data_present: true,
  parse_warning: false,
  cpu: 12.4,
  memory: 40,
  temperature: { max_c: 41 },
  power: { count: 2, states: { Normal: 2 } },
  fans: { count: 4, states: { Normal: 4 } },
  interfaces: { total: 120, up: 60, physical_total: 104, physical_up: 44 },
  backup: { status: "unchanged", collected: true },
  collect: {},
  ...extra,
});
const risk = (device_id, code, severity, trend, consecutive_days, problem, extra = {}) => ({
  device_id, code, severity, trend, consecutive_days, problem, ...extra,
});
const hold = (device_id, code, state = "active", extra = {}) => ({
  device_id, code, state, reason: "等备件", until: "2027-01-15", note: "", since: "2026-12-01", by: "a", history: [], ...extra,
});

const RISKS = [
  risk("dev-01", "env_fan_fault", "P1", "continuing", 30, "风扇故障（环境表）：0/FAN0"),
  risk("dev-01", "alarm_port_down", "P2", "new", 1, "端口近期 Down（1 个）", { ports: ["GE0/0/9"] }),
  risk("dev-02", "collect_failed", "P1", "new", 1, "采集失败（basic：SSH connect timed out；standard：SSH connect timed out）"),
  risk("dev-03", "cpu_high", "P2", "continuing", 3, "CPU 使用率 91%（≥90%）"),
  risk("dev-03", "ntp_unsync", "P3", "continuing", 30, "NTP 未同步（clock unsynchronized stratum=16）"),
  risk("dev-04", "env_fan_fault", "P1", "continuing", 30, "风扇故障（环境表）：1/FAN1"),
  risk("dev-05", "ntp_unsync", "P3", "continuing", 30, "NTP 未同步（stratum=16）"),
];
const RESOLVED = [risk("dev-07", "alarm_optical_low", "P2", undefined, 9, "光模块收光偏低 ×3", { port: "XGE0/0/3" })];

const fleetOf = (over = {}) => ({
  date: "2026-12-23",
  day: { counts: {} },
  devices: [
    card("dev-01", "warning"),
    card("dev-02", "collect_failed", { data_present: false, backup: { status: "missing_today", collected: false } }),
    card("dev-03", "warning", { cpu: 91 }),
    card("dev-04", "warning"),
    card("dev-05", "info"),
    card("dev-06", "parse_warning", { parse_warning: true }),
    card("dev-07", "healthy", { backup: { status: "changed", collected: true } }),
    card("dev-08"),
  ],
  analysis: {
    risks: RISKS,
    healthy_rate: 50,
    trend: { available: true, new: [], continuing: [], resolved: RESOLVED },
    parse_warnings: [{ device_id: "dev-06", code: "alarm_unparsed", message: "告警输出未解析" }],
  },
  holds: { items: [hold("dev-04", "env_fan_fault")], errors: [] },
  ...over,
});
const ids = (view, group) => inGroup(view, group).map((row) => row.id);
const noReport = (extra = {}) => fleetOf({ analysis: null, holds: { items: [], errors: [] }, ...extra });

test("every device is in the table once, in one group", () => {
  const view = buildOverview(fleetOf(), "昨夜");
  assert.deepEqual(ids(view, "hot"), ["dev-02", "dev-01", "dev-03"], "same level: a new risk first, then the longer one");
  assert.deepEqual(ids(view, "held"), ["dev-04"]);
  assert.deepEqual(ids(view, "watch"), ["dev-05", "dev-06"]);
  assert.deepEqual(ids(view, "ok"), ["dev-07", "dev-08"]);
  assert.equal(new Set(view.rows.map((row) => row.id)).size, 8);
});

test("the headline counts devices to handle; new, recovered and held are said once", () => {
  assert.deepEqual(headline(buildOverview(fleetOf(), "昨夜"), "昨夜", false), {
    title: "3 台设备待处理",
    text: "昨夜新增 2 项，恢复 1 项，挂起 1 台。",
  });
  const calm = fleetOf({ devices: [card("dev-08")], analysis: { risks: [], healthy_rate: 100, trend: { available: true, resolved: [] }, parse_warnings: [] } });
  assert.deepEqual(headline(buildOverview(calm, "昨夜"), "昨夜", false), { title: "昨夜无待处理设备", text: "昨夜无新增。" });
  const first = fleetOf({ analysis: { ...fleetOf().analysis, trend: { available: false } } });
  assert.match(headline(buildOverview(first, "昨夜"), "昨夜", false).text, /^没有前一夜的简报，新增和恢复未比较，挂起 1 台。$/);
});

test("the numbers are the current overview's numbers for the same night", () => {
  for (const fleet of [
    fleetOf(),
    fleetOf({ holds: undefined }),
    fleetOf({ holds: { items: [hold("dev-04", "env_fan_fault", "expired"), hold("dev-01", "alarm_port_down")], errors: [] } }),
    noReport(),
  ]) {
    const view = buildOverview(fleet, "昨夜");
    const old = dayChanges(fleet.analysis, fleet.devices, fleet.holds?.items);
    assert.equal(view.rows.length, fleet.devices.length);
    assert.equal(view.rate, fleet.analysis?.healthy_rate ?? null);
    assert.equal(view.rows.reduce((sum, row) => sum + row.lines.length, 0), fleet.analysis?.risks.length ?? 0, "risk rows");
    const atRisk = view.rows.filter((row) => row.lines.length).length;
    const expectedAtRisk = fleet.analysis ? new Set(fleet.analysis.risks.map((row) => row.device_id)).size : null;
    assert.equal(fleet.analysis ? atRisk : null, expectedAtRisk, "devices with a risk");
    if (!fleet.analysis) continue;
    assert.equal(ids(view, "hot").length + ids(view, "held").length, old.devices, "devices with P0–P2");
    assert.equal(view.fresh, old.groups.new.length);
    assert.equal(view.recovered, old.resolved.length);
    assert.equal(view.unconfirmed, old.unconfirmed.length);
    assert.equal(view.changed, fleet.devices.filter((d) => d.backup?.status === "changed").length);
  }
});

test("overview headline shows unconfirmed count and never announces unconfirmed ports as recovered", () => {
  const unconfirmed = [
    risk("dev-06", "env_fan_fault", "P1", undefined, 5, "风扇故障（环境表）：0/FAN0", {
      status: "unconfirmed",
      reason: "not_evaluated",
      reason_label: "未评估",
    }),
    risk("dev-08", "alarm_port_down", "P2", undefined, 2, "端口近期 Down，GE1/0/2", {
      port: "GE1/0/2",
      status: "unconfirmed",
      reason: "not_evaluated",
      reason_label: "未评估",
    }),
  ];
  const analysis = {
    ...fleetOf().analysis,
    risks: [
      ...RISKS,
      risk("dev-08", "alarm_port_down", "P2", "new", 1, "端口近期 Down，GE1/0/9", {
        port: "GE1/0/9",
        ports: ["GE1/0/9"],
      }),
    ],
    trend: { available: true, new: [], continuing: [], resolved: RESOLVED, unconfirmed },
  };
  const view = buildOverview(fleetOf({ analysis }), "昨夜");
  assert.equal(view.recovered, 1);
  assert.equal(view.unconfirmed, 1); // dev-08 still has alarm_port_down active; only dev-06 is an unconfirmed P0-P2 disappearance
  assert.equal(headline(view, "昨夜", false).text, "昨夜新增 3 项，恢复 1 项，未确认 1 项，挂起 1 台。");
  // Unconfirmed port GE1/0/2 must not appear in gone / replacedText.
  const dev08 = view.rows.find((row) => row.id === "dev-08");
  assert.deepEqual(dev08.lines[0].gone, []);
  assert.equal(replacedText(dev08.lines[0]), "");
});

test("a new port in place of an old one says which it was before", () => {
  const port = (name, trend) => ({ device_id: "dev-08", code: "alarm_port_down", severity: "P2", problem: `端口近期 Down，${name}`, port: name, ports: [name], trend });
  const lineOf = (risk, resolved) => {
    const analysis = { ...fleetOf().analysis, risks: [risk], trend: { available: true, new: [], continuing: [], resolved } };
    return buildOverview(fleetOf({ analysis }), "昨夜").rows.find((row) => row.id === "dev-08").lines[0];
  };
  const swapped = lineOf(port("GE1/0/9", "new"), [port("GE1/0/2"), { ...port("GE1/0/3"), code: "alarm_half_duplex" }, { ...port("GE1/0/4"), device_id: "dev-07" }]);
  assert.deepEqual([swapped.fresh, replacedText(swapped)], [true, "前一夜是 GE1/0/2"]);
  assert.equal(replacedText(lineOf(port("GE1/0/9", "new"), [])), "");
  assert.equal(replacedText(lineOf({ ...port("GE1/0/9", "continuing"), consecutive_days: 3 }, [port("GE1/0/2")])), "");
});

test("one of two risks on hold: the device stays, the held line is marked", () => {
  const view = buildOverview(fleetOf({ holds: { items: [hold("dev-01", "alarm_port_down")], errors: [] } }), "昨夜");
  const row = view.rows.find((item) => item.id === "dev-01");
  assert.equal(row.group, "hot");
  assert.deepEqual(row.lines.map((line) => [line.level, line.held]), [["P1", false], ["P2", true]]);
  assert.equal(view.fresh, 1, "a new risk that was put on hold is not counted as new");
  const top = buildOverview(fleetOf({ holds: { items: [hold("dev-01", "env_fan_fault")], errors: [] } }), "昨夜");
  assert.equal(top.rows.find((item) => item.id === "dev-01").level, "P2", "the level of a device leaves held risks out");
});

test("a hold at its review day brings the device back", () => {
  const view = buildOverview(fleetOf({ holds: { items: [hold("dev-04", "env_fan_fault", "expired")], errors: [] } }), "昨夜");
  const row = view.rows.find((item) => item.id === "dev-04");
  assert.equal(row.group, "hot");
  assert.equal(row.lines[0].due, true);
  assert.match(headline(view, "昨夜", false).text, /挂起到期 1 台。$/);
});

test("a failed collection has no values and is never normal, with or without a report", () => {
  const view = buildOverview(fleetOf(), "昨夜");
  const row = view.rows.find((item) => item.id === "dev-02");
  assert.equal(row.lines[0].text, "采集失败，SSH connect timed out");
  assert.deepEqual(readingsOf(row), { cpu: null, memory: null, temperature: null, ports: null });
  assert.equal(view.collected, 7);

  const bare = buildOverview(
    noReport({ runs: { basic: { devices: [{ device_id: "dev-02", status: "fail", message: "SSH connect timed out" }] } } }),
    "昨夜",
  );
  assert.deepEqual(ids(bare, "hot"), ["dev-02"]);
  assert.equal(bare.rows[0].note, "采集失败，SSH connect timed out");
  assert.equal(bare.rows[0].level, null, "no level is made up");
});

test("a night without a report judges nothing", () => {
  const view = buildOverview(noReport(), "昨夜");
  assert.deepEqual(headline(view, "昨夜", false), { title: "昨夜简报未生成", text: "采集成功 7/8，风险未评定。" });
  assert.equal(headline(view, "昨夜", true).title, "日批进行中");
  assert.equal(view.rate, null);
  assert.equal(groupName("ok", view.hasReport), "已采集");
  assert.ok(view.rows.every((row) => row.level === null));
});

test("only a healthy device is 正常; not run, disabled and unknown states are not", () => {
  const view = buildOverview(
    fleetOf({
      devices: [card("dev-11", "not_run", { data_present: false }), card("dev-12", "not_run", { enabled: false, data_present: false }), card("dev-13", "something_new"), card("dev-14")],
      analysis: { risks: [], healthy_rate: 100, trend: { available: true }, parse_warnings: [] },
      holds: undefined,
    }),
    "昨夜",
  );
  assert.deepEqual(ids(view, "ok"), ["dev-14"]);
  assert.deepEqual(inGroup(view, "watch").map((row) => row.note), ["未巡检，没有数据", "已停用巡检", "未评估"]);
  assert.equal(view.total, 3, "a disabled device is not expected to be collected");
});

test("readings are the night's own, with their unit and their share of the scale", () => {
  const view = buildOverview(fleetOf(), "昨夜");
  const { cpu, temperature, ports } = readingsOf(view.rows.find((row) => row.id === "dev-03"));
  assert.deepEqual(cpu, { value: 91, unit: "%", share: 0.91 });
  assert.deepEqual([temperature.value, temperature.unit], [41, "°C"]);
  assert.deepEqual([ports.value, ports.unit], [44, "/104"]);
});

test("power and fans that were not parsed are 未评估, never passed over", () => {
  const warning = [{ device_id: "dev-08", code: "environment_unparsed", message: "风扇输出未解析" }];
  const view = buildOverview(fleetOf(), "昨夜");
  const of = (id) => remarksOf(view.rows.find((row) => row.id === id), "昨夜", warning);
  assert.deepEqual(of("dev-08"), ["电源风扇未评估"]);
  assert.deepEqual(of("dev-07"), ["配置有变化"]);
  assert.deepEqual(of("dev-02"), ["昨夜没有配置备份"]);
  assert.deepEqual(of("dev-01"), []);
});

test("ports: physical ones when the night has them, the old count before", () => {
  const of = (interfaces) => portsInUse({ interfaces });
  assert.deepEqual(of({ total: 120, up: 60, physical_total: 104, physical_up: 44 }), { up: 44, total: 104 });
  assert.deepEqual(of({ total: 120, up: 60 }), { up: 60, total: 120, logical: true });
  assert.deepEqual(of({ total: 120, up: 60, physical_total: 104 }), { up: 60, total: 120, logical: true }, "half a pair is not used");
  assert.equal(of({ physical_total: 0, physical_up: 0 }), null);
  assert.equal(of(null), null);
});

test("fault words are the report's own", () => {
  const source = readFileSync(new URL("../../src/aion/analysis/load_day.py", import.meta.url), "utf-8");
  const tokens = /_ENV_FAULT_TOKENS = \(([^)]*)\)/.exec(source)[1].match(/"([^"]+)"/g).map((word) => word.slice(1, -1));
  assert.deepEqual(FAULT_WORDS, tokens);
});

test("one block per device and night, the worst at the bottom", () => {
  const band = (device_id, ...nights) => ({ device_id, hostname: device_id, nights });
  const dates = ["2026-12-21", "2026-12-22", "2026-12-23"];
  const nights = blocksOf(
    [band("a", "ok", "no-report", "p2"), band("b", "p1", "failed", "failed"), band("c", "p3", "no-report", "p1"), band("d", "absent", "no-report", "unrated")],
    dates,
    new Set(["c"]),
  );
  assert.deepEqual(nights.map((night) => night.blocks), [["p1"], ["failed"], ["failed", "p2", "held"]]);
  assert.equal(nightCaption(nights[0], "12月21日"), "12月21日有 P0–P2 风险的设备 1 台。");
  assert.equal(nightCaption(nights[1], "12月22日"), "12月22日没有简报，采集失败 1 台。");
  assert.equal(nightCaption(blocksOf([band("a", "absent")], ["2026-12-20"], new Set())[0], "12月20日"), "12月20日没有数据。");
});

test("the drop-down lists the kinds of this fleet, core first", () => {
  const view = buildOverview(fleetOf({ devices: [card("dev-31"), card("dev-32", "healthy", { role: "core" })], analysis: null }), "昨夜");
  assert.deepEqual(kindsOf(view.rows), ["核心", "接入"]);
});
