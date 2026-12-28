import assert from "node:assert/strict";
import test from "node:test";
import { aiView, stampText } from "../src/next/lib/ai.ts";
import { failReason, faultPlace, faultText, faultyParts } from "../src/next/lib/wording.ts";

const TODAY = "2026-12-23";
const run = (extra = {}) => ({
  state: "finished", started_at: `${TODAY}T13:00:00`, finished_at: `${TODAY}T13:04:00`, result: "done", reason: null, day: TODAY,
  enabled: true, can_start: true, ...extra,
});
const DONE = { state: "done", last_error: null, summary: "先处理失联设备。", focus: [], commands: [], finished_at: `${TODAY}T13:06:20` };
const view = (extra = {}) =>
  aiView({
    hasReport: true, open: false, lastNight: true, word: "昨夜", admin: true, today: TODAY, minutes: 15 * 60, run: run(),
    assist: { configured: true, briefing: DONE }, ...extra,
  });
const none = { configured: true, briefing: { state: "none", last_error: null } };

test("an answer is shown with its time and nothing else in its place", () => {
  const got = view();
  assert.equal(got.answer.summary, "先处理失联设备。");
  assert.equal(got.stamp, "今日 13:06");
  assert.equal(got.note, "");
  assert.equal(got.canRun, true);
});

test("each state without an answer is one sentence", () => {
  const note = (extra) => view({ assist: none, ...extra }).note;
  assert.equal(note({ run: run({ state: "never", started_at: null, finished_at: null, result: null }), minutes: 9 * 60 }), "今日 13:00 运行，尚无结果。");
  assert.equal(note({ run: run({ state: "running", finished_at: null, result: null }) }), "运行中，13:00 开始。");
  assert.deepEqual(
    view({ assist: none, run: run({ state: "running", finished_at: null, result: null, progress: { processed: 3, total: 6, done: 3, failed: 0, retried: 0 } }) }).progress,
    { processed: 3, total: 6, percent: 50, ratio: "3 / 6", detail: "完成 3" },
  );
  assert.equal(
    view({ admin: false, run: run({ state: "running", progress: { processed: 3, total: 6, done: 3, failed: 0, retried: 0 } }), assist: none }).progress,
    null,
  );
  assert.match(note({ run: run({ result: "skipped", reason: "host_offline" }) }), /^今日 13:04 跳过，.+。$/);
  assert.equal(note({ run: run({ result: "failed" }) }), "今日 13:04 失败，没有结果。");
  assert.equal(
    view({ assist: { configured: true, briefing: { state: "failed", last_error: "check" } } }).note,
    "今日 13:04 失败，回答未通过检查。",
  );
  assert.equal(note({ hasReport: false }), "昨夜简报未生成，没有解读。");
  assert.equal(note({ hasReport: false, open: true }), "日批进行中，没有解读。");
});

test("a read-only account cannot start a run and does not read run details", () => {
  const got = view({ admin: false, run: null, assist: none });
  assert.equal(got.canRun, false);
  assert.equal(got.note, "今日没有解读。");
  assert.equal(view({ admin: false, run: null, assist: none, minutes: 9 * 60 }).note, "今日 13:00 后显示。");
});

test("the run button is for the newest night with a report only", () => {
  assert.equal(view({ lastNight: false }).canRun, false);
  assert.equal(view({ hasReport: false }).canRun, false);
  assert.equal(view({ run: run({ enabled: false }) }).canRun, false);
});

test("where AI 解读 is not in use there is no box", () => {
  assert.equal(view({ assist: { configured: false, briefing: { state: "none" } }, run: null, admin: false }).show, false);
});

test("a stamp of another day carries its date", () => {
  assert.equal(stampText("2026-12-22T13:06:20", TODAY), "12月22日 13:06");
  assert.equal(stampText(null, TODAY), "");
});

test("a risk reads as part and fault, in the report's own words", () => {
  const text = (problem, code, extra = {}) => faultText({ problem, code, ...extra });
  assert.equal(text("风扇故障（环境表）：1/FAN1", "env_fan_fault"), "1/FAN1 风扇故障");
  assert.equal(text("风扇故障（环境表）：1、2、3、4", "env_fan_fault"), "1、2、3 等 4 个 风扇故障");
  assert.equal(text("CPU 使用率 91%（≥90%）", "cpu_high"), "CPU 使用率 91%，阈值 90%");
  assert.equal(text("NTP 未同步（clock stratum=16）", "ntp_unsync"), "NTP 未同步，stratum=16");
  assert.equal(text("端口近期 Down（1 个）", "alarm_port_down", { ports: ["GE0/0/1"] }), "GE0/0/1 端口 Down");
  assert.equal(text("一句没见过的话", "new_code"), "一句没见过的话", "unknown sentences stay as they are");
});

test("the same reason of two runs is said once", () => {
  assert.equal(failReason("basic：SSH connect timed out；standard：SSH connect timed out"), "SSH connect timed out");
  assert.equal(failReason("basic：认证失败；standard：超时"), "基础巡检 认证失败；标准巡检 超时");
  assert.deepEqual(faultyParts("温度异常 1 项"), []);
});

test("a drawing beside the title names only the part", () => {
  const place = (problem, code, extra = {}) => faultPlace({ problem, code, ...extra });
  assert.equal(place("风扇故障（环境表）：1/FAN1、2/FAN1", "env_fan_fault"), "1/FAN1、2/FAN1");
  assert.equal(place("端口近期 Down（当日 3 次 up/down），GE0/0/9", "alarm_port_down", { ports: ["GE0/0/9"] }), "GE0/0/9");
  assert.equal(place("光模块收光偏低", "alarm_optical_rx_low", { port: "XGE0/0/1" }), "XGE0/0/1");
  assert.deepEqual([place("CPU 使用率 91%（≥90%）", "cpu_critical"), place("内存使用率 92%（≥90%）", "memory_critical")], ["CPU", "内存"]);
  // No place on the device: nothing is pointed at.
  assert.deepEqual([place("NTP 未同步（stratum=16）", "ntp_unsync"), place("采集失败（timeout）", "collect_fail"), place(undefined, undefined)], ["", "", ""]);
});
