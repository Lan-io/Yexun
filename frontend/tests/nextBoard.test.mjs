// LAN-256: the panels of the overview.
import assert from "node:assert/strict";
import test from "node:test";
import { ageText, batchStages, changedCount, changeText, curveRange, firstRow, highest, isHot, leadText, loadsOf, runOf, stepsOf } from "../src/next/lib/board.ts";

const line = (code, level, extra = {}) => ({ level, held: false, due: false, fresh: false, days: 3, addedPorts: 0, gone: [], hold: null, row: { device_id: "d", code }, ...extra });
const row = (id, extra = {}, card = {}) => ({
  id, name: `SITE-A-${id}`, group: "ok", lines: [], failed: false, measured: true,
  card: { device_id: id, cpu: 12, memory: 40, temperature: { max_c: 41 }, ...card }, ...extra,
});

const at = (time) => `2026-12-23T${time}`;
const stats = (from, to, extra = {}) => ({ started_at: at(from), finished_at: at(to), success: true, commands_total: 9, commands_ok: 9, ...extra });
const summary = (from, to, devices) => ({
  started_at: at(from), finished_at: to && at(to), duration_s: 200, eligible_count: 2, succeeded_count: devices.filter((d) => d.status === "ok").length, devices,
});
const ran = (status) => [{ device_id: "dev-01", status, message: status === "ok" ? "OK" : "SSH connect timed out" }, { device_id: "dev-02", status: "ok", message: "OK" }];
const fleetOf = (over = {}, status = "ok") => ({
  date: "2026-12-23",
  day: { exports: { registration_xlsx: true } },
  analysis: { generated_at: at("02:41:15") },
  runs: { basic: summary("02:30:04", "02:30:40", ran(status)), standard: summary("02:34:12", "02:41:05", ran(status)) },
  devices: [
    { device_id: "dev-01", hostname: "SITE-A-dev-01", collect: { basic: stats("02:30:04", "02:30:14", { success: status === "ok" }), standard: stats("02:34:12", "02:34:30", { success: status === "ok" }) } },
    { device_id: "dev-02", hostname: "SITE-A-dev-02", collect: { basic: stats("02:30:15", "02:30:27"), standard: stats("02:34:31", "02:41:05") } },
  ],
  ...over,
});

test("a load lights up only where the report has a risk about it that is not on hold", () => {
  const loads = loadsOf([
    row("dev-03", { lines: [line("cpu_high", "P2")] }, { cpu: 91 }),
    row("dev-02", { lines: [line("memory_high", "P2", { held: true })] }, { memory: 97 }),
    row("dev-01", {}, { cpu: 99 }),
    row("dev-05", {}, { enabled: false }),
    row("dev-04", { failed: true, measured: false }, { cpu: 12 }),
  ]);
  assert.deepEqual(loads.map((load) => load.id), ["dev-01", "dev-02", "dev-03", "dev-04"], "by number, without a disabled one");
  assert.deepEqual(loads.map((load) => load.hot.cpu), [false, false, true, false], "the page has no thresholds of its own");
  assert.equal(loads[1].hot.memory, false);
  assert.equal(loads[3].values.cpu, null, "no older value of a failed device");
  assert.equal(highest(loads, "memory").id, "dev-02");
  assert.equal(highest(loads.slice(3), "cpu"), null);
});

test("orange is P0 to P2 that is still to be handled", () => {
  assert.deepEqual([line("a", "P1"), line("a", "P2", { held: true }), line("a", "P3"), line("a", "")].map(isHot), [true, false, false, false]);
});

test("how long a risk is there is said once", () => {
  const hold = { reason: "等备件", until: "2027-01-15" };
  assert.equal(ageText(line("a", "P1", { days: 30 }), "昨夜"), "已持续 30 夜");
  assert.equal(ageText(line("a", "P1", { fresh: true, days: 1, gone: ["GE1/0/2"] }), "昨夜"), "昨夜新增，前一夜是 GE1/0/2");
  assert.equal(ageText(line("a", "P1", { hold, held: true }), "昨夜"), "已挂起：等备件，1月15日复核");
  assert.equal(ageText(line("a", "P1", { hold, due: true }), "昨夜"), "挂起已到期：等备件，1月15日复核");
  assert.equal(ageText(line("a", "P2", { days: 4, addedPorts: 2 }), "当夜"), "已持续 4 夜，当夜新增 2 个端口");
  assert.equal(ageText(line("a", "P2", { days: null }), "昨夜"), "");
});

test("the device shown first is the most urgent there is something to see of", () => {
  const failed = row("dev-01", { group: "hot", measured: false, failed: true });
  assert.equal(firstRow([failed, row("dev-02", { group: "hot" }), row("dev-03")]).id, "dev-02");
  assert.equal(firstRow([failed, row("dev-03")]).id, "dev-01", "never a healthy one while another needs work");
  assert.equal(firstRow([]), undefined);
});

test("figures: a missing one is not 0, a small step is no jump", () => {
  assert.equal(changeText(72, 68, " 个百分点"), "+4 个百分点，较前一夜");
  assert.equal(changeText(72.4, 72, "%"), "与前一夜持平");
  assert.equal(changeText(null, 72, "%"), "");
  assert.equal(changedCount({ hasReport: false, point: { counts: { backup_changed: 0 } } }), null);
  assert.equal(changedCount({ hasReport: true, point: { counts: { backup_changed: 0 } } }), 0);
  const [low, high] = curveRange([72, null, 72]);
  assert.ok(low < 72 && high > 72);
  assert.deepEqual(curveRange([null]), [0, 1]);
});

test("the run: every session in its order, on the clock of the night", () => {
  const run = runOf(fleetOf({}, "fail"), null);
  assert.deepEqual(run.bars.map((bar) => bar.key), ["basic dev-01", "basic dev-02", "standard dev-01", "standard dev-02"]);
  assert.deepEqual(run.bars.map((bar) => bar.seconds), [10, 12, 18, 394]);
  assert.deepEqual(run.bars.map((bar) => bar.end), [10, 23, 266, 661], "the pause between the rounds counts");
  assert.deepEqual([run.span, run.done, run.slowest.key], [661, "02:41:05", "standard dev-02"]);
  assert.deepEqual(run.failed.map((bar) => [bar.id, bar.why]), [["dev-01", "SSH connect timed out"], ["dev-01", "SSH connect timed out"]]);
  const none = runOf(fleetOf({ runs: { basic: null, standard: null }, devices: [] }), null);
  assert.deepEqual([none.bars.length, none.span, none.done, none.slowest], [0, null, "", null]);
});

test("the sentence on top says what is there and what is not", () => {
  assert.equal(leadText(fleetOf(), null, "昨夜"), "昨夜的巡检 02:41 完成，拂晓简报和登记表已生成。");
  assert.equal(leadText(fleetOf({ analysis: null }), null, "当夜"), "当夜的巡检 02:41 完成，登记表已生成，拂晓简报未生成。");
  assert.equal(leadText(fleetOf({ runs: { basic: null, standard: null } }), null, "当夜").startsWith("当夜没有巡检的结束记录"), true);
});

test("steps: a length only for what was finished, otherwise its state", () => {
  const fleet = fleetOf();
  const past = stepsOf(batchStages(fleet, null), fleet, null);
  assert.deepEqual(past.map((step) => [step.name, step.seconds, step.when]), [
    ["基础巡检", 36, "02:30"],
    ["标准巡检", 413, "02:34 至 02:41"],
    ["拂晓简报", null, "02:41:15"],
    ["登记表", null, ""],
  ]);
  const stage = (name, state, extra) => ({ stage: name, due: "02:30", state, reason: "", started_at: at("02:41:09"), finished_at: at("02:41:12"), exit_code: 0, skip_count: 0, last_skip_at: null, lock_wait_s: null, wait_started_at: null, ...extra });
  const tonight = {
    day: "2026-12-23", now: at("08:00:00"), available: true, total: 4, stages: [
      stage("basic", "complete", { started_at: at("02:30:04"), finished_at: at("02:34:08") }), stage("standard", "complete"),
      stage("report", "failed", { exit_code: 1, reason: "exit_nonzero" }), stage("registration", "blocked", { reason: "report_incomplete" }),
    ],
  };
  const steps = stepsOf(batchStages(fleet, tonight), fleet, tonight);
  assert.deepEqual(steps.map((step) => step.seconds), [244, 3, null, null]);
  assert.deepEqual(steps.slice(2).map((step) => [step.state, step.fault]), [["失败", true], ["受阻", true]]);
});
