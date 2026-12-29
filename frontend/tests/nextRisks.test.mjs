import assert from "node:assert/strict";
import test from "node:test";
import { buildOverview, linesOf } from "../src/next/lib/overview.ts";
import { riskBand } from "../src/next/lib/nights.ts";
import {
  NO_FILTER,
  ageOf,
  endedOn,
  basisFacts,
  codesOf,
  evidence,
  groupTitle,
  historyOf,
  historyText,
  holdLines,
  levelsOf,
  matching,
  portNote,
  reviewDay,
  riskBook,
  riskPath,
} from "../src/next/lib/risks.ts";

const card = (n, extra = {}) => ({
  device_id: `dev-0${n}`,
  hostname: `SITE-A-SW${n}`,
  management_ip: `192.0.2.${n}`,
  vendor: "Huawei",
  role: "access",
  status: "healthy",
  data_present: true,
  backup: { status: "unchanged", collected: true },
  collect: {},
  ...extra,
});
const risk = (n, code, severity, trend, days, problem, extra = {}) => ({
  device_id: `dev-0${n}`, code, severity, trend, consecutive_days: days, problem, ...extra,
});
const hold = (n, code, state = "active", extra = {}) => ({
  device_id: `dev-0${n}`, code, state, reason: "等备件", until: "2027-01-15", note: "", since: "2026-12-01", by: "管理员一", history: [true, null, false], ...extra,
});
const FAN = "env_fan_fault";
const PORT = "alarm_port_down";
const fleetOf = ({ risks, resolved = [], unconfirmed = [], holds = [], devices, available = true } = {}) => ({
  date: "2026-12-23",
  day: { counts: {} },
  devices: devices ?? [1, 2, 3, 4, 5, 6, 7, 8].map((n) => card(n)),
  analysis: {
    risks: risks ?? [
      risk(1, FAN, "P1", "continuing", 30, "风扇故障（环境表）：0/FAN0"),
      risk(1, PORT, "P2", "new", 1, "端口近期 Down（1 个）", { ports: ["GE0/0/9"] }),
      risk(2, "collect_fail", "P1", "new", 1, "采集失败（basic：SSH connect timed out；standard：SSH connect timed out）"),
      risk(3, "cpu_critical", "P2", "continuing", 3, "CPU 使用率 91%（≥90%）"),
      risk(3, "ntp_unsync", "P3", "continuing", 30, "NTP 未同步（stratum=16）"),
      risk(4, FAN, "P1", "continuing", 30, "风扇故障（环境表）：1/FAN1"),
    ],
    healthy_rate: 50,
    trend: { available, new: [], continuing: [], resolved, unconfirmed },
    parse_warnings: [],
  },
  holds: { items: holds, errors: [] },
});
const ids = (book, group) => book.items.filter((item) => item.group === group).map((item) => item.id);

test("four groups hold every row of the report once, as the overview counts them", () => {
  const fleet = fleetOf({
    holds: [hold(4, FAN)],
    resolved: [risk(5, "alarm_optical_rx_low", "P2", undefined, 9, "光模块收光偏低", { port: "XGE0/0/3" }), risk(6, "ntp_unsync", "P3", undefined, 9, "NTP 未同步")],
  });
  const book = riskBook(fleet);
  assert.deepEqual(ids(book, "new"), ["dev-02/collect_fail", "dev-01/alarm_port_down"]);
  assert.deepEqual(ids(book, "open"), ["dev-01/env_fan_fault", "dev-03/cpu_critical", "dev-03/ntp_unsync"]);
  assert.deepEqual(ids(book, "held"), ["dev-04/env_fan_fault"]);
  // P3 too: the overview counts P0 to P2 only, and says so by its number.
  assert.deepEqual(ids(book, "gone"), ["dev-05/alarm_optical_rx_low", "dev-06/ntp_unsync"]);
  assert.equal(book.total, fleet.analysis.risks.length);
  assert.equal(book.total, [...linesOf(fleet).lines.values()].flat().length);
  assert.equal(buildOverview(fleet, "昨夜").recovered, 1);
  assert.equal(new Set(book.items.map((item) => item.id)).size, book.items.length);
});

test("unconfirmed risks stay separate from recoveries on both the risk book and overview", () => {
  const resolved = [
    risk(7, FAN, "P1", undefined, 9, "风扇故障（环境表）：0/FAN0", { status: "resolved" }),
  ];
  const unconfirmed = [
    risk(5, FAN, "P1", undefined, 9, "风扇故障（环境表）：0/FAN0", { status: "unconfirmed", reason: "not_evaluated", reason_label: "未评估" }),
    risk(6, "ntp_unsync", "P3", undefined, 9, "NTP 未同步", { status: "unconfirmed", reason: "not_evaluated", reason_label: "未评估" }),
    risk(8, "cpu_high", "P3", undefined, 9, "CPU 使用率 81%", { status: "unconfirmed", reason: "not_collected", reason_label: "未采集" }),
  ];
  const devices = [1, 2, 3, 4, 5, 6, 7].map((n) => card(n)).concat(card(8, { status: "collect_failed" }));
  const fleet = fleetOf({ resolved, unconfirmed, devices });
  const book = riskBook(fleet);
  assert.deepEqual(ids(book, "gone"), ["dev-07/env_fan_fault"]);
  assert.deepEqual(book.unconfirmed.map((item) => item.id), ["dev-05/env_fan_fault", "dev-06/ntp_unsync", "dev-08/cpu_high"]);
  const overview = buildOverview(fleet, "昨夜");
  assert.equal(overview.recovered, 1);
  assert.equal(overview.unconfirmed, 1); // P0–P2 only on overview
  // The night has no level and is not drawn as clear.
  const night = (state, severity = null) => ({ date: "2026-12-23", state, severity, ports: [] });
  assert.deepEqual(riskBand([night("present", "P1"), night("not_evaluated")], ["p1", "ok"], FAN), ["p1", "unrated"]);
  assert.deepEqual(historyOf([night("present"), night("absent"), night("not_evaluated"), night("no_report")]), [true, false, null, null]);
});

test("without a report to compare with nothing is called new or recovered", () => {
  const book = riskBook(fleetOf({ available: false, resolved: [risk(5, FAN, "P1", undefined, 9, "风扇故障")] }));
  assert.deepEqual([ids(book, "new"), ids(book, "gone")], [[], []]);
  assert.equal(book.comparable, false);
  assert.equal(groupTitle("open", "昨夜", false), "未恢复，没有前一夜可比");
  assert.equal(riskBook({ ...fleetOf(), analysis: null }).hasReport, false);
});

test("two rows of one device and code keep an address each", () => {
  const twice = [1, 2].map((n) => risk(1, PORT, "P2", "new", 1, "端口近期 Down（1 个）", { ports: [`GE0/0/${n}`] }));
  assert.deepEqual(riskBook(fleetOf({ risks: twice })).items.map((item) => item.id), ["dev-01/alarm_port_down", "dev-01/alarm_port_down~2"]);
  assert.match(riskPath("dev-01", PORT), /\/risks\/dev-01\/alarm_port_down$/);
});

test("search and filters narrow the list, by device, address, port and level", () => {
  const { items } = riskBook(fleetOf());
  const found = (filter) => matching(items, { ...NO_FILTER, ...filter }).map((item) => item.id);
  assert.equal(found({}).length, 6);
  assert.deepEqual(found({ text: "192.0.2.3 cpu" }), ["dev-03/cpu_critical"]);
  assert.deepEqual(found({ text: "ge0/0/9" }), ["dev-01/alarm_port_down"]);
  assert.deepEqual(found({ text: "sw1 风扇" }), ["dev-01/env_fan_fault"]);
  assert.deepEqual(found({ level: "P3" }), ["dev-03/ntp_unsync"]);
  assert.deepEqual(found({ level: "P1", code: FAN }), ["dev-01/env_fan_fault", "dev-04/env_fan_fault"]);
  assert.deepEqual(found({ text: "没有这个" }), []);
  assert.deepEqual(levelsOf(items), ["P1", "P2", "P3"]);
  assert.deepEqual(codesOf(items).map((kind) => [kind.code, kind.count])[0], [FAN, 2]);
});

test("the age of a risk is the report's, and a recovery says how long it had been there", () => {
  const book = riskBook(fleetOf({ holds: [hold(4, FAN), hold(1, FAN, "expired")], resolved: [risk(5, FAN, "P1", undefined, 9, "风扇故障")] }));
  const at = (id) => book.items.find((item) => item.id === id);
  const age = (id, nights = null) => ageOf(at(id), nights, "昨夜");
  assert.deepEqual(age("dev-02/collect_fail"), { label: "昨夜新增", nights: null, unit: "夜", more: [] });
  assert.deepEqual(age("dev-03/cpu_critical"), { label: "已持续", nights: 3, unit: "夜", more: [] });
  assert.match(age("dev-04/env_fan_fault").more[0], /^已挂起：等备件/);
  assert.match(age("dev-01/env_fan_fault").more[0], /^挂起已到期：等备件/);
  const nights = (text) => [...text].map((c) => ({ date: "", state: c === "1" ? "present" : c === "0" ? "absent" : "no_report", severity: null, ports: [] }));
  const gone = (text) => age("dev-05/env_fan_fault", text && nights(text));
  assert.deepEqual(gone("0011110"), { label: "昨夜恢复", nights: 4, unit: "夜", more: [] });
  assert.deepEqual([gone("1111110").nights, gone("1111110").unit], [6, "夜以上"]);
  assert.deepEqual([gone("111??10").nights, gone("111??10").unit], [1, "夜以上"]);
  assert.equal(gone(null).nights, null);
});

test("another port in place of the old one is said, so is a port that came or went", () => {
  const down = (trend, ports) => risk(1, PORT, "P2", trend, 1, "端口近期 Down", { ports });
  const gone = [risk(1, PORT, "P2", undefined, 9, "端口近期 Down", { port: "GE0/0/2" })];
  const line = (risks) => riskBook(fleetOf({ risks, resolved: gone })).items[0].line;
  assert.equal(portNote(line([down("new", ["GE0/0/9"])]), "昨夜"), "前一夜是 GE0/0/2");
  assert.equal(portNote(line([down("continuing", ["GE0/0/9"])]), "昨夜"), "GE0/0/2 已恢复");
});

test("what a risk was judged by is the report's text and figures", () => {
  assert.deepEqual(evidence({ device_id: "x", problem: "风扇故障（环境表）：0/FAN0" }), ["风扇故障（环境表）：0/FAN0"]);
  const alarm = { device_id: "x", problem: "端口近期 Down（当日 3 次 up/down），GE0/0/9", sample_full: "%IFM-4-LINKDOWN: GE0/0/9", native_level: "WARNING", repeat_count: 3, sample_count: 7, ports: ["GE0/0/9", "GE0/0/8"], device_recorded_time: "12-23 01:42:10", clock_unreliable: true, deduction: 3 };
  assert.deepEqual(evidence(alarm), [alarm.problem, alarm.sample_full]);
  assert.deepEqual(basisFacts(alarm), [
    ["设备告警级别", "WARNING"],
    ["重复次数", "3 次，这台设备同类日志共 7 次"],
    ["涉及端口", "GE0/0/9、GE0/0/8"],
    ["设备记录时间", "12-23 01:42:10，设备时间不可信"],
    ["扣分", "3"],
  ]);
  assert.deepEqual(basisFacts({ device_id: "x" }), []);
});

test("a hold ended on the first night since it was made without the problem, and only if that night is known", () => {
  const nights = (text) => [...text].map((c) => (c === "?" ? null : c === "1"));
  assert.equal(endedOn(nights("0011110"), "2026-12-23", "2026-12-20"), "2026-12-23", "quiet nights before it was made do not count");
  assert.equal(endedOn(nights("11?0010"), "2026-12-23", "2026-12-17"), "2026-12-20", "it does not come back to life");
  assert.equal(endedOn(nights("0000000"), "2026-12-23", "2026-12-01"), "", "it may have ended before these nights");
  assert.equal(endedOn(nights("1111"), "2026-12-19", "2026-12-18"), "", "an older night on screen");
  assert.equal(endedOn(null, "2026-12-23", "2026-12-20"), "");
});

test("the hold list puts what is due first and what has ended last", () => {
  const rows = [
    hold(7, FAN, "ended", { until: "2026-12-20" }),
    hold(4, FAN, "active", { until: "2027-01-15" }),
    hold(3, "cpu_critical", "active", { until: "2026-12-30" }),
    hold(1, FAN, "expired", { until: "2026-12-23" }),
  ];
  const lines = holdLines(rows, fleetOf({ holds: rows }));
  assert.deepEqual(lines.map((line) => line.row.device_id), ["dev-01", "dev-03", "dev-04", "dev-07"]);
  assert.deepEqual(lines.map((line) => line.text), ["0/FAN0 风扇故障", "CPU 使用率 91%，阈值 90%", "1/FAN1 风扇故障", "风扇故障"]);
  assert.deepEqual([lines[3].level, lines[0].level, lines[0].ip], ["", "P1", "192.0.2.1"]);
  assert.deepEqual(lines[0].history, [true, null, false]);
  // The list is shown even when the night on screen is not there.
  assert.deepEqual(holdLines(rows, null).map((line) => [line.name, line.history])[0], ["dev-01", null]);
  assert.equal(historyText([true, true, null, false]), "近 4 夜，2 夜有这个问题，1 夜不知道");
});

test("a review date has its year only when the month could be read as another year's", () => {
  assert.equal(reviewDay("2027-01-15", "2026-12-23"), "1月15日");
  assert.equal(reviewDay("2027-12-20", "2026-12-23"), "2027年12月20日");
});
