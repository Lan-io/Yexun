import assert from "node:assert/strict";
import test from "node:test";
import { evidence, shortPort } from "../src/lib/evidence.ts";
import { axisTicks, healthNights, nightAxis, nightMarks } from "../src/lib/nights.ts";
import { asTheme } from "../src/lib/theme.ts";
import { verdict } from "../src/lib/verdict.ts";

const kinds = (marks) => Object.fromEntries(marks.map((m) => [m.i, m.kind]));

test("the axis is 30 calendar nights ending on the selected day", () => {
  const axis = nightAxis("2026-12-22");
  assert.equal(axis.length, 30);
  assert.equal(axis[0], "2026-11-23");
  assert.equal(axis[29], "2026-12-22");
  assert.deepEqual(axisTicks(axis).map((t) => t.label), ["11-24", "12-01", "12-08", "12-15", "12-22"]);
});

test("a new risk is one mark, a run counts back, a longer run fills the axis", () => {
  const axis = nightAxis("2026-12-22");
  assert.deepEqual(nightMarks(axis, "new", 1), [{ i: 29, kind: "now" }]);
  assert.deepEqual(kinds(nightMarks(axis, "recent", 3)), { 27: "run", 28: "run", 29: "now" });
  assert.equal(nightMarks(axis, "long", 42).length, 30);
});

test("nights without collection are gaps, never left looking healthy", () => {
  const axis = nightAxis("2026-12-22", 5);
  const cell = (date, status) => ({ date, status, parse_warning: false });
  const cells = [cell(axis[0], "healthy"), cell(axis[1], "no_data"), cell(axis[2], "warning"), cell(axis[4], "warning")];
  assert.deepEqual(kinds(nightMarks(axis, "new", 1, cells)), { 1: "gap", 2: "other", 3: "gap", 4: "now" });
});

test("a recovered risk is marked on the night before, not on the selected night", () => {
  const axis = nightAxis("2026-12-22", 5);
  assert.deepEqual(nightMarks(axis, "resolved", null), [{ i: 3, kind: "last" }]);
});

test("a night without a report has no share and a missing night cannot be opened", () => {
  const axis = nightAxis("2026-12-22", 3);
  const nights = healthNights(axis, [
    { date: axis[0], data_present: true, reports_present: true, has_analysis: true, healthy_devices: 11, inspected: 22 },
    { date: axis[1], data_present: true, reports_present: false, has_analysis: false },
  ]);
  assert.deepEqual(nights.map((n) => n.share), [0.5, null, null]);
  assert.deepEqual(nights.map((n) => n.selectable), [true, true, false]);
});

test("evidence keeps the fact and drops what the label already says", () => {
  const of = (code, problem, extra = {}) => evidence({ code, problem, ...extra });
  assert.equal(of("collect_fail", "采集失败（basic：SSH 连接超时（30s）；standard：SSH 连接超时（30s））"), "SSH 连接超时（30s）");
  assert.equal(of("collect_fail", "采集失败（basic：SSH 连接超时（30s））"), "SSH 连接超时（30s）");
  assert.equal(of("mem_critical", "内存使用率 94%（≥90%）"), "94%");
  assert.equal(of("temperature_abnormal", "温度异常 1 项，最高 75°C"), "最高 75°C");
  assert.equal(of("ntp_unsync", "NTP 未同步（unsynchronized; stratum=16）"), "stratum 16");
  assert.equal(of("env_fan_fault", "风扇故障（环境表）：1/FAN1"), "1/FAN1");
  assert.equal(of("backup_missing", "关键设备配置备份未采集，且当日 backups 下无对应 .cfg"), "关键设备");
  assert.equal(of("alarm_port_down", "x", { ports: ["XGigabitEthernet1/0/14"] }), "XGE1/0/14");
  assert.equal(of("alarm_port_down", "x", { ports: ["GigabitEthernet0/0/37", "GigabitEthernet0/0/12"] }), "GE0/0/37 等 2 口");
});

test("a sentence it does not know is shown as the report wrote it", () => {
  assert.equal(evidence({ code: "temperature_abnormal", problem: "温度异常 2 项" }), "温度异常 2 项");
  assert.equal(evidence({ code: "something_new", problem: "Ten-GigabitEthernet1/0/24 出现 X" }), "XGE1/0/24 出现 X");
  assert.equal(shortPort("M-GigabitEthernet0/0/0"), "MGE0/0/0");
});

const base = {
  when: "昨夜", hasData: true, hasReport: true, reportDue: true, done: 21, total: 22,
  comparable: true, fresh: 0, open: 0, worst: 0, held: 0,
};
const text = (over) => {
  const v = verdict({ ...base, ...over });
  return v.lead + v.act + v.tail;
};

test("the verdict names what to look at first", () => {
  assert.equal(text({ fresh: 3, open: 11 }), "昨夜巡完 21/22 台，3 条新问题先看");
  assert.equal(text({ worst: 1, fresh: 3, open: 11 }), "昨夜巡完 21/22 台，1 条 P0 马上处理");
  assert.equal(text({ open: 8 }), "昨夜巡完 21/22 台，没有新问题，还有 8 条没解决");
  assert.equal(text({}), "昨夜巡完 21/22 台，没有 P0 到 P2 的问题");
});

test("no report and no data are never said as all clear", () => {
  assert.equal(text({ hasReport: false }), "昨夜采集了 21/22 台，简报没有生成");
  assert.equal(text({ hasReport: false, reportDue: false }), "昨夜采集了 21/22 台，简报还没生成");
  assert.equal(text({ hasData: false, hasReport: false }), "昨夜没有巡检数据");
  assert.match(text({ comparable: false, open: 4, fresh: 0 }), /分不出新旧/);
});

test("an unknown stored theme falls back to the system", () => {
  assert.equal(asTheme("dark"), "dark");
  assert.equal(asTheme("sepia"), "system");
  assert.equal(asTheme(null), "system");
});
