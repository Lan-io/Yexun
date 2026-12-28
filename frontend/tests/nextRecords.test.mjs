// LAN-247: history, collection and backups of the new cockpit. Pure parts.
import assert from "node:assert/strict";
import { test } from "node:test";
import { askedChange, backupHead, backupLines, baselineText, changeComment, diffLines, diffText, latestChange, ruleHits, squareOf } from "../src/next/lib/backups.ts";
import { aiStage, axisOf, beforeText, byStart, collectFigure, collectHead, deviceRows, stagesOf, stored, ticksOf } from "../src/next/lib/collect.ts";
import { addDays } from "../src/next/lib/dates.ts";
import { buildOverview } from "../src/next/lib/overview.ts";
import { filesOf, heldLevels, historyNights, periodText, rateFloor, recordsOf } from "../src/next/lib/history.ts";
import { clock, durationParts, durationText, secondsBetween, sizeText } from "../src/next/lib/units.ts";

const DAY = "2026-12-23";
const day = (n) => addDays(DAY, n);

test("times, durations and sizes", () => {
  assert.equal(clock("2026-12-23 02:30:04"), "02:30:04");
  assert.equal(clock("2026-12-23T02:30:04"), "02:30:04");
  assert.equal(clock(null), "");
  assert.equal(secondsBetween("2026-12-22 23:59:50", "2026-12-23 00:00:10"), 20, "across midnight");
  assert.equal(secondsBetween("2026-12-23 02:00:00", "2026-12-23 01:00:00"), null, "never negative");
  assert.deepEqual([9, 60, 413, 3000, 3600, 5400].map(durationText), ["9 秒", "1 分", "6 分 53 秒", "50 分", "1 小时", "1 小时 30 分"]);
  // A few seconds before the full hour: carried over, never 「60 分」.
  assert.deepEqual([3599, 3629, 3630, 7169, 7170, 7198, 7200].map(durationText), ["59 分 59 秒", "1 小时", "1 小时 1 分", "1 小时 59 分", "2 小时", "2 小时", "2 小时"]);
  assert.deepEqual(durationParts(463), [{ value: 7, unit: "分" }, { value: 43, unit: "秒", pad: true }]);
  assert.deepEqual(durationParts(425), [{ value: 7, unit: "分" }, { value: 5, unit: "秒", pad: true }]);
  assert.equal(durationText(425), "7 分 05 秒");
  assert.deepEqual(durationParts(60), [{ value: 1, unit: "分" }]);
  assert.deepEqual([0, 512, 2048, 48_640, 2_000_000, null].map(sizeText), ["0 B", "512 B", "2.0 KB", "48 KB", "1.91 MB", "—"]);
});

// ------------------------------------------------------------------ history

const point = (date, more = {}) => ({
  date,
  data_present: true,
  reports_present: true,
  has_analysis: true,
  inspected: 3,
  healthy_devices: 2,
  healthy_rate: 66,
  runs: { basic: { duration_s: 240 }, standard: { duration_s: 400 } },
  ...more,
});
const cell = (date, status = "healthy", risk_level) => ({ date, status, parse_warning: false, risk_level });

function history(points, devices, more = {}) {
  return historyNights({
    timeline: { end: points[points.length - 1].date, series: points, matrix: { end: DAY, days: [], devices } },
    firstDay: points[0].date,
    listed: new Set(devices.map((device) => device.device_id)),
    shownSeconds: null,
    ...more,
  });
}

test("history: the numbers of the report, split by worst level", () => {
  const [night] = history(
    [point(DAY, { inspected: 4, healthy_devices: 1, healthy_rate: 25 })],
    [
      { device_id: "a", cells: [cell(DAY, "critical", "P0")] },
      { device_id: "b", cells: [cell(DAY, "collect_failed", "P1")] },
      { device_id: "c", cells: [cell(DAY, "warning", "P2")] },
      { device_id: "d", cells: [cell(DAY, "info", "P3")] },
    ],
  );
  assert.equal(night.rate, 25);
  assert.equal(night.risky, 3);
  assert.deepEqual(night.levels, [1, 1, 1]);
  assert.deepEqual(night.collected, { ok: 3, total: 4 });
  assert.equal(night.seconds, 640);
  assert.equal(rateFloor([night]), 0, "the scale goes down to 0 when a night was below 50 %");
});

test("history: a night without a report has no rate, but it was collected", () => {
  const points = [point(day(-1)), { date: DAY, data_present: true, reports_present: false, has_analysis: false }];
  const devices = [{ device_id: "a", cells: [cell(day(-1)), cell(DAY)] }];
  const last = history(points, devices, { shownSeconds: 655 })[1];
  assert.deepEqual([last.rate, last.risky, last.levels], [null, null, null]);
  assert.deepEqual(last.collected, { ok: 1, total: 1 });
  assert.equal(last.seconds, 655, "length from the run files of the night on screen");
  assert.equal(history(points, devices)[1].seconds, null, "never made up");
  assert.equal(periodText(history(points, devices)), "12月22日至12月23日，1 夜没有简报");
});

test("history: a device counts from its first night on, and a removed one only while it has records", () => {
  const dates = [day(-3), day(-2), day(-1), DAY];
  const nights = history(
    dates.map((date) => point(date)),
    [
      { device_id: "old", cells: dates.map((date) => cell(date)) },
      { device_id: "new", cells: [cell(day(-3), "not_run"), cell(day(-2), "not_run"), cell(day(-1)), cell(DAY)] },
      { device_id: "gone", cells: [cell(day(-3)), cell(day(-2)), cell(day(-1), "not_run"), cell(DAY, "not_run")] },
      { device_id: "skipped", cells: [cell(day(-3)), cell(day(-2)), cell(day(-1)), cell(DAY, "not_run")] },
    ],
    { listed: new Set(["old", "new", "skipped"]) },
  );
  assert.deepEqual(
    nights.map((night) => `${night.collected.ok}/${night.collected.total}`),
    ["3/3", "3/3", "3/3", "2/3"],
  );
  // Missing on all these nights: new if it never was there, missed if it was before them (LAN-261).
  const away = (seen_before) =>
    history(dates.map((date) => point(date)), [
      { device_id: "old", cells: dates.map((date) => cell(date)) },
      { device_id: "away", seen_before, cells: dates.map((date) => cell(date, "not_run")) },
    ], { listed: new Set(["old", "away"]) }).map((night) => `${night.collected.ok}/${night.collected.total}`);
  assert.deepEqual(away(false), ["1/1", "1/1", "1/1", "1/1"]);
  assert.deepEqual(away(true), ["1/2", "1/2", "1/2", "1/2"]);
});

test("history: nights before the first data are neither drawn nor listed", () => {
  const points = [
    { date: day(-2), data_present: false, reports_present: false, has_analysis: false },
    point(day(-1)),
    { date: DAY, data_present: false, reports_present: false, has_analysis: false },
  ];
  const nights = history(points, [{ device_id: "a", cells: [cell(day(-2), "no_data"), cell(day(-1)), cell(DAY, "no_data")] }], { firstDay: day(-1) });
  assert.deepEqual(nights.map((night) => night.before), [true, false, false]);
  assert.equal(nights[2].collected, null, "nothing ran: no 0/1");
  assert.deepEqual(recordsOf(nights).map((night) => night.date), [DAY, day(-1)]);
  assert.equal(periodText(nights), "12月21日至12月23日，12月22日起有数据，1 夜没有简报");
});

test("history: only a device with every P0–P2 risk on hold counts as held", () => {
  const line = (level, held) => ({ level, held });
  const rows = [
    { level: null, lines: [line("P1", true), line("P2", true)] },
    { level: "P3", lines: [line("P2", true), line("P3", false)] },
    // One of its two is still to be dealt with.
    { level: "P2", lines: [line("P1", true), line("P2", false)] },
    { level: "P1", lines: [line("P1", false)] },
    { level: null, lines: [] },
  ];
  assert.deepEqual(heldLevels(rows), [0, 1, 1]);
});

test("history: files of a night", () => {
  assert.deepEqual(filesOf(undefined), { report: false, register: "no" });
  assert.deepEqual(filesOf({ has_daily_inspection_html: true, has_registration_xlsx: true }), { report: true, register: "yes" });
  assert.equal(filesOf({ has_daily_inspection_html: true, has_registration_xlsx: false, withheld_exports: ["registration.xlsx"] }).register, "withheld");
});

// ------------------------------------------------------------------ collection

const stats = (from, to, more = {}) => ({ success: true, started_at: `${DAY} ${from}`, finished_at: `${DAY} ${to}`, duration_s: null, commands_ok: 7, commands_total: 7, bytes: 1000, ...more });
const run = (from, to, devices, more = {}) => ({
  started_at: `${DAY} ${from}`,
  finished_at: `${DAY} ${to}`,
  duration_s: 100,
  eligible_count: devices.length,
  succeeded_count: devices.filter((device) => device.status === "ok").length,
  devices,
  ...more,
});
const card = (id, basic, standard, more = {}) => ({ device_id: id, hostname: `H-${id}`, collect: { basic, standard }, backup: { collected: true, bytes: 500 }, ...more });
const ok = (id) => ({ device_id: id, status: "ok", message: "ok" });
const fail = (id, message) => ({ device_id: id, status: "fail", message });
const TIMEOUT = "SSH connect timed out";

function night(more = {}) {
  return {
    date: DAY,
    day: { exports: { registration_xlsx: true } },
    analysis: { generated_at: `${DAY} 02:41:15` },
    runs: { basic: run("02:30:00", "02:31:40", [ok("a"), fail("b", TIMEOUT)]), standard: run("02:32:00", "02:33:40", [ok("a"), fail("b", TIMEOUT)]) },
    devices: [
      card("a", stats("02:30:00", "02:30:50"), stats("02:32:00", "02:32:50")),
      card("b", stats("02:30:50", "02:31:40", { success: false, error: TIMEOUT }), stats("02:32:50", "02:33:40", { success: false, error: TIMEOUT })),
    ],
    ...more,
  };
}
const stage = (name, state, reason = "", start = null, end = null) => ({
  stage: name,
  due: { basic: "02:30", standard: "03:30", report: "04:00", registration: "04:15" }[name],
  state,
  reason,
  started_at: start && `${DAY}T${start}`,
  finished_at: end && `${DAY}T${end}`,
  exit_code: null,
  skip_count: 0,
  last_skip_at: null,
  lock_wait_s: null,
  wait_started_at: null,
});
const batch = (...stages) => ({ day: DAY, available: true, mode: "sequential", stages });
const DONE = batch(
  stage("basic", "complete", "", "02:30:00", "02:31:40"),
  stage("standard", "complete", "", "02:32:00", "02:33:40"),
  stage("report", "complete", "", "02:33:44", "02:33:50"),
  stage("registration", "complete", "", "02:33:52", "02:34:00"),
);
const NO_AI = { date: DAY, lastNight: true, hasReport: true, assist: null, run: null, today: DAY, minutes: 600 };
const headOf = (fleet, p, more = {}) => {
  const stages = stagesOf(fleet, p, NO_AI);
  return collectHead({ stages, rows: deviceRows(fleet, p), word: "昨夜", runs: fleet.runs, notStarted: "", ...more });
};

test("collection: a device collected again by hand later that day changes nothing of the night", () => {
  // The files of the device are written again, the summary of the round is not.
  const later = (more = {}) => stats("10:15:00", "10:15:40", { duration_s: 40, ...more });
  const fleet = night();
  fleet.devices[0] = card("a", later({ success: false, error: "Authentication failed" }), later());
  fleet.devices[1] = card("b", later(), stats("02:32:50", "02:33:40", { success: false, error: TIMEOUT }));
  const [b, a] = deviceRows(fleet, DONE);
  assert.deepEqual([a.failed, a.sessions.basic.state, a.sessions.basic.bar, a.sessions.basic.seconds, a.sessions.basic.stats], [false, "ok", null, null, null]);
  assert.deepEqual([b.failed, b.sessions.basic.state, b.sessions.basic.bar, b.reason], [true, "failed", null, `两次均为 ${TIMEOUT}`]);
  assert.equal(headOf(fleet, DONE).title, "1 台设备采集失败");
  assert.ok(stagesOf(fleet, DONE, NO_AI)[0].lines.join().includes("失败 1 台") || stagesOf(fleet, DONE, NO_AI)[0].state.includes("失败 1 台"));
  // A round that broke off wrote no summary: its files are all there is.
  const broken = deviceRows(night({ runs: { basic: null, standard: null } }), null);
  assert.deepEqual(broken.map((row) => row.failed), [true, false]);
});

test("collection: a device that both rounds skipped is not collected, as on the overview", () => {
  const skip = (id) => ({ device_id: id, status: "skipped", message: "profile not supported" });
  const devices = (...both) => [ok("a"), ok("b"), ...both];
  const fleet = (rows, second = rows) =>
    night({
      runs: { basic: run("02:30:00", "02:31:40", rows), standard: run("02:32:00", "02:33:40", second) },
      devices: rows.map(({ device_id }) => card(device_id, null, null)),
    });
  const seen = (one) => {
    const { value, total } = collectFigure(stagesOf(one, DONE, NO_AI), deviceRows(one, DONE));
    return [`${value}/${total}`, headOf(one, DONE).title, headOf(one, DONE).text.split("。")[0]];
  };
  assert.deepEqual(seen(fleet(devices(skip("c")))).slice(0, 2), ["2/3", "昨夜采集完成，1 台跳过"]);
  assert.deepEqual(seen(fleet(devices(skip("c")), devices(ok("c")))).slice(0, 2), ["3/3", "昨夜全部采集成功"], "one of the two is enough");
  assert.deepEqual(seen(fleet(devices(skip("c"), fail("d", TIMEOUT)))), ["2/4", "1 台设备采集失败", "另有 1 台跳过"]);
  // The same night on the overview: the status of the device there comes from the same two words.
  const cards = [["a", "healthy"], ["b", "healthy"], ["c", "not_run"], ["d", "collect_failed"]].map(([id, status]) => ({ ...card(id, null, null), status, data_present: true }));
  const view = buildOverview({ date: DAY, day: { counts: {} }, analysis: null, holds: { items: [], errors: [] }, devices: cards }, "昨夜");
  assert.equal(`${view.collected}/${view.total}`, "2/4");
});

test("collection: stages of tonight with their real times", () => {
  const stages = stagesOf(night(), DONE, NO_AI);
  assert.deepEqual(stages.map((one) => one.name), ["基础巡检", "标准巡检", "拂晓简报", "登记表与索引", "AI 解读"]);
  assert.deepEqual([stages[0].state, stages[0].dot, stages[0].lines], ["完成，失败 1 台", "part", ["02:30:00 至 02:31:40", "用时 1 分 40 秒"]]);
  assert.deepEqual([stages[2].state, stages[2].dot], ["完成", "done"]);
  assert.deepEqual(collectFigure(stages, deviceRows(night(), DONE)), { value: 1, total: 2, label: "" });
  assert.deepEqual(headOf(night(), DONE), { title: "1 台设备采集失败", text: "基础巡检和标准巡检共用时 3 分 20 秒。" });
  const driftBatch = batch(
    stage("basic", "complete", "", "02:29:58", "02:31:40"),
    stage("standard", "complete", "", "02:31:59", "02:33:40"),
    DONE.stages[2],
    DONE.stages[3],
  );
  assert.deepEqual(stagesOf(night(), driftBatch, NO_AI)[0].lines, ["02:30:00 至 02:31:40", "用时 1 分 40 秒"], "uses run summary clock instead of wrapper timestamps");
});

test("collection: later stages have no clock time of their own", () => {
  const p = batch(DONE.stages[0], stage("standard", "running", "start_without_exit", "02:32:00"), stage("report", "pending", "queued"), stage("registration", "pending", "queued"));
  const fleet = night({ analysis: null, runs: { basic: night().runs.basic, standard: null } });
  const stages = stagesOf(fleet, p, NO_AI);
  assert.deepEqual([stages[1].state, stages[1].dot, stages[1].lines], ["运行中", "go", ["02:32:00 开始"]]);
  assert.deepEqual([stages[2].state, stages[2].dot, stages[2].lines], ["排队中", "wait", []]);
  assert.deepEqual(stages.map((one) => Boolean(one.queued)), [false, false, true, true, false]);
  assert.ok(!JSON.stringify(stages).includes("04:00"));
  assert.equal(headOf(fleet, p).title, "标准巡检运行中");
  assert.deepEqual(collectFigure(stages, deviceRows(fleet, p)), { value: 1, total: 2, label: "标准巡检成功" }, "how far the round is");
});

test("collection: a round says what is missing from it, and nothing when all answered", () => {
  const said = (more) => stagesOf(night({ runs: { ...night().runs, basic: { ...night().runs.basic, eligible_count: 22, ...more } } }), DONE, NO_AI)[0];
  assert.deepEqual([said({ succeeded_count: 22, failed_count: 0 }).state, said({ succeeded_count: 22, failed_count: 0 }).dot], ["完成", "done"]);
  assert.equal(said({ succeeded_count: 18, failed_count: 1, skipped_count: 1, not_attempted_count: 2 }).state, "完成，失败 1 台，跳过 1 台，未采集 2 台");
});

test("collection: failed, timed out, blocked and never started", () => {
  const half = night({ analysis: null, runs: { basic: night().runs.basic, standard: null }, devices: [card("a", stats("02:30:00", "02:30:50"), stats("02:32:00", "02:32:50")), card("b", stats("02:30:50", "02:31:40"), null)] });
  const p = batch(DONE.stages[0], stage("standard", "failed", "timeout", "02:32:00", "03:22:00"), stage("report", "blocked", "collection_incomplete", "03:22:04", "03:22:07"), stage("registration", "blocked", "report_incomplete", "03:22:10", "03:22:12"));
  const stages = stagesOf(half, p, NO_AI);
  assert.deepEqual([stages[1].state, stages[1].dot, stages[1].lines], ["超时", "bad", ["成功 1 台，未采集 1 台", "已终止，锁已释放", "02:32:00 至 03:22:00", "用时 50 分"]]);
  assert.deepEqual([stages[2].state, stages[2].dot, stages[2].lines[0]], ["受阻", "blocked", "上游采集未完成"]);
  assert.equal(headOf(half, p).title, "标准巡检超时");
  assert.deepEqual(collectFigure(stages, deviceRows(half, p)), { value: 1, total: 2, label: "采集成功" }, "as the overview has it; the round says its own");
  assert.match(headOf(half, p).text, /^已终止，锁已释放，后面 2 段受阻。/);
  const { start, end } = axisOf(half, "standard", p);
  assert.equal(end - start, 3000, "the axis is the whole stage, not only the sessions there were");
  assert.equal(deviceRows(half, p).find((row) => row.card.device_id === "b").sessions.standard.state, "none");

  const none = night({ analysis: null, runs: { basic: null, standard: null }, devices: [card("a", null, null), card("b", null, null)] });
  const missing = batch(stage("basic", "missing", "not_run"), stage("standard", "blocked", "collection_incomplete"), stage("report", "blocked", "collection_incomplete"), stage("registration", "blocked", "report_incomplete"));
  assert.deepEqual(stagesOf(none, missing, NO_AI)[0].lines, ["过点未启动", "应在 02:30 启动"]);
  assert.deepEqual(headOf(none, missing), { title: "昨夜日批未运行", text: "过点未启动，后面 3 段受阻。" });
  const early = batch(stage("basic", "pending", "not_due"), stage("standard", "pending", "not_due"), stage("report", "pending", "not_due"), stage("registration", "pending", "not_due"));
  assert.equal(headOf(none, early, { notStarted: "02:30" }).title, "今夜日批尚未开始");
  assert.deepEqual(stagesOf(none, early, NO_AI)[0].lines, ["02:30"]);
});

test("collection: an older night says only what its files hold", () => {
  const p = { ...DONE, day: day(1) };
  const stages = stagesOf(night(), p, { ...NO_AI, lastNight: false });
  assert.deepEqual(stages.map((one) => [one.name, one.state]).slice(2, 4), [["拂晓简报", "已生成"], ["登记表", "已生成"]]);
  assert.deepEqual(stages[2].lines, ["02:41:15"], "one time, no start");
  assert.deepEqual(stages[3].lines, []);
  const bare = night({ analysis: null, runs: { basic: null, standard: null }, day: { exports: { registration_xlsx: false } }, devices: [card("a", null, null)] });
  assert.deepEqual(
    stagesOf(bare, p, { ...NO_AI, lastNight: false }).map((one) => one.state).slice(0, 4),
    ["没有记录", "没有记录", "未生成", "未生成"],
  );
  assert.equal(collectFigure(stagesOf(bare, p, NO_AI), deviceRows(bare, p)), null);
  assert.equal(headOf(bare, null, { word: "当夜" }).title, "当夜没有采集记录");
  assert.ok(stagesOf(bare, p, { ...NO_AI, lastNight: false }).every((one) => !one.fault), "no stage of an old night is called failed");
});

test("collection: AI 解读", () => {
  const assist = (briefing) => ({ day: DAY, configured: true, label: "", briefing });
  const went = (more) => ({ state: "finished", started_at: `${DAY}T13:00:02`, finished_at: `${DAY}T13:06:20`, result: "success", reason: "", day: DAY, enabled: true, can_start: true, ...more });
  const say = (more) => {
    const { state, dot, lines } = aiStage({ ...NO_AI, minutes: 810, ...more });
    return [state, dot, ...lines];
  };
  assert.deepEqual(say({ run: went(), assist: assist({ state: "done" }) }), ["完成", "done", "13:00:02 至 13:06:20", "用时 6 分 18 秒"]);
  assert.deepEqual(say({ run: went({ result: "skipped", reason: "offline" }) }).slice(0, 3), ["跳过", "blocked", "模型机离线"]);
  assert.deepEqual(say({ run: went(), assist: assist({ state: "failed" }) }).slice(0, 3), ["失败", "bad", "回答未通过检查"]);
  assert.deepEqual(say({ run: went(), assist: assist({ state: "none" }), hasReport: false }), ["没有内容可解读", "wait"]);
  assert.deepEqual(say({ run: went({ state: "running", finished_at: null }) }), ["运行中", "go", "13:00:02 开始"]);
  assert.deepEqual(
    say({ run: went({ state: "running", finished_at: null, progress: { processed: 4, total: 10, done: 4, failed: 0, retried: 0 } }) }),
    ["运行中", "go", "13:00:02 开始", "已处理 4 / 10"],
  );
  const before = went({ started_at: `${day(-1)}T13:00:02`, finished_at: `${day(-1)}T13:06:20` });
  assert.deepEqual(say({ run: before, minutes: 600 }), ["未到点", "wait", "13:00"]);
  assert.deepEqual(say({ run: before, minutes: 900 }).slice(0, 2), ["未运行", "bad"]);
  // Everyone else, and older nights: only what the answer file says.
  assert.deepEqual(say({ assist: assist({ state: "done", finished_at: `${DAY}T13:06:20` }) }), ["完成", "done", "13:06:20"]);
  assert.deepEqual(say({ assist: assist({ state: "done", finished_at: `${day(1)}T13:06:20` }), lastNight: false }), ["完成", "done", "12月24日 13:06:20"]);
  assert.deepEqual(say({ assist: assist({ state: "none" }), lastNight: false }), ["没有结果", "wait"]);
  assert.deepEqual(say({ assist: { ...assist({ state: "none" }), configured: false } }), ["未启用", "wait"]);
});

test("collection: devices in order, with place, reason and what came before", () => {
  const rows = deviceRows(night(), DONE);
  assert.deepEqual(rows.map((row) => row.card.device_id), ["b", "a"], "failed first");
  assert.equal(rows[0].reason, `两次均为 ${TIMEOUT}`);
  assert.deepEqual(rows[1].sessions.basic.bar, { left: 0, width: 50 });
  assert.equal(rows[1].sessions.basic.seconds, 50);
  const mixed = night({ runs: { basic: run("02:30:00", "02:31:40", [ok("a"), fail("b", TIMEOUT)]), standard: run("02:32:00", "02:33:40", [ok("a"), fail("b", "auth failed")]) } });
  assert.equal(deviceRows(mixed, DONE)[0].reason, `基础巡检 ${TIMEOUT}；标准巡检 auth failed`);
  const once = night({ runs: { basic: run("02:30:00", "02:31:40", [ok("a"), fail("b", TIMEOUT)]), standard: run("02:32:00", "02:33:40", [ok("a"), ok("b")]) } });
  once.devices[1].collect.standard = stats("02:32:50", "02:33:40");
  assert.equal(deviceRows(once, DONE)[0].reason, `基础巡检 ${TIMEOUT}`);
  const lost = night({ devices: [...night().devices, card("c", null, null), card("d", null, null, { enabled: false })] });
  assert.deepEqual(deviceRows(lost, DONE).map((row) => row.card.device_id), ["b", "c", "a"], "a switched-off device is not missed");

  const cells = (...states) => states.map((status, i) => cell(day(i - states.length), status));
  assert.equal(beforeText(cells("healthy", "warning", "healthy"), DAY), "前 3 夜采集正常");
  assert.equal(beforeText(cells("healthy", "collect_failed", "collect_failed"), DAY), "已连续 3 夜采集失败");
  assert.equal(beforeText(cells("collect_failed", "collect_failed"), DAY), "已连续 3 夜以上采集失败");
  assert.equal(beforeText(cells("healthy", "no_data"), DAY), "");
});

test("collection: bytes the night left, or nothing", () => {
  assert.deepEqual(stored(night()), { raw: 4000, backup: 1000 });
  assert.deepEqual(stored(night({ devices: [card("a", null, null, { backup: { collected: false } })] })), { raw: null, backup: null });
});

test("collection: full minutes under the names of the rounds", () => {
  const at = (time) => Number(time.slice(0, 2)) * 3600 + Number(time.slice(3, 5)) * 60;
  assert.deepEqual(ticksOf({ start: at("02:30") + 4, end: at("02:34") + 4 }).map((tick) => tick.text), ["02:31", "02:32", "02:33"], "none so near the end that it would leave the axis");
  assert.deepEqual(ticksOf({ start: at("02:30"), end: at("03:20") }).map((tick) => tick.text), ["02:40", "02:50", "03:00", "03:10"]);
  assert.deepEqual(ticksOf(null), []);
});

// ------------------------------------------------------------------ backups

const backup = (date, status, more = {}) => ({ date, status, basis: "analysis", present: true, bytes: 1000, previous_date: null, downloadable: true, ...more });
const month = (name, ...devices) => ({ month: name, devices: devices.map(([id, days, more]) => ({ device_id: id, hostname: `H-${id}`, management_ip: "192.0.2.1", enabled: true, days, ...more })) });

test("backups: squares and lines across two months", () => {
  assert.deepEqual(
    [["unchanged"], ["changed"], ["changed", "bytes"], ["first"], ["missing"], ["none", null]].map(([status, basis = "analysis"]) => squareOf({ status, basis })),
    ["same", "changed", "changed-size", "first", "missing", "none"],
  );
  assert.equal(squareOf(undefined), "none");
  const dates = ["2026-11-30", "2026-12-01"];
  const lines = backupLines(
    [
      month("2026-11", ["a", [backup(dates[0], "changed")]], ["b", [backup(dates[0], "unchanged")]]),
      month("2026-12", ["a", [backup(dates[1], "unchanged")]], ["b", [backup(dates[1], "missing", { bytes: null })]], ["c", [backup(dates[1], "none")], { enabled: false }], ["d", [backup(dates[1], "changed", { basis: "bytes" })]]),
    ],
    dates,
  );
  assert.deepEqual(lines.map((line) => [line.id, ...line.squares]), [
    ["b", "same", "missing"],
    ["d", "none", "changed-size"],
    ["a", "changed", "same"],
  ]);
  assert.deepEqual(backupHead(lines, "昨夜"), { title: "昨夜已备份", figure: { done: 2, total: 3 } });
});

test("backups: a device never collected up to that night is not missed there, as on the other pages (LAN-263)", () => {
  const months = [month("2026-12", ["a", [backup("2026-12-03", "unchanged")]], ["b", [backup("2026-12-03", "none")]], ["new", []])];
  const figure = (unborn) => backupHead(backupLines(months, ["2026-12-03"], unborn), "当夜").figure;
  assert.deepEqual(figure(new Set()), { done: 1, total: 3 });
  assert.deepEqual(figure(new Set(["new"])), { done: 1, total: 2 }, "the one that was collected before is still missed");
  assert.deepEqual(figure(new Set(["a", "new"])), { done: 1, total: 2 }, "a backup is never dropped");
});

test("backups: headline without a backup, and with a first one", () => {
  const line = (last) => ({ id: last, name: "", ip: "", squares: [last], cells: [], last, cell: undefined });
  assert.deepEqual(backupHead([line("none")], "当夜"), { title: "当夜没有采集", figure: null });
  assert.deepEqual(backupHead([], "当夜"), { title: "没有设备", figure: null });
  assert.deepEqual(backupHead([line("same"), line("first"), line("none")], "昨夜").figure, { done: 2, total: 3 }, "a first backup is one");
  assert.deepEqual(backupHead([line("missing")], "昨夜").figure, { done: 0, total: 1 });
});

test("backups: the newest change is the one to read", () => {
  const line = (id, ...squares) => ({ id, name: "", ip: "", squares, cells: [], last: squares.at(-1), cell: undefined });
  const lines = [line("a", "changed", "same", "same"), line("b", "same", "changed-size", "same"), line("c", "changed", "changed", "missing")];
  assert.deepEqual([latestChange(lines).line.id, latestChange(lines).at], ["b", 1], "of two in one night the first in the list");
  assert.equal(latestChange([line("a", "same", "missing", "first")]), null);
});

const difference = (more = {}) => ({
  device_id: "a",
  date: DAY,
  previous_date: day(-1),
  status: "changed",
  diff: { added: 1, removed: 0, redacted_lines: 2, shown_lines: 2, total_lines: 9, truncated: true, hunks: [{ old_start: 10, new_start: 12, lines: [{ op: " ", text: "interface 1" }, { op: "+", text: " shutdown" }] }] },
  ...more,
});

test("backups: difference", () => {
  assert.deepEqual(diffLines(difference()), [
    { kind: "at", text: "第 12 行起" },
    { kind: "same", text: "interface 1" },
    { kind: "add", text: " shutdown" },
    { kind: "note", text: "敏感行已隐藏 2 行" },
    { kind: "note", text: "内容较长，只显示前 2 行，共 9 行" },
  ]);
  assert.equal(diffText(difference(), "changed"), "与 12月22日 相比：增加 1 行");
  const same = difference({ status: "unchanged", diff: { ...difference().diff, added: 0, removed: 0, hunks: [] } });
  assert.match(diffText(same, "changed-size"), /配置内容没有变化.*按文件大小判断有变化。$/);
  assert.equal(diffText({ ...difference(), status: "first", diff: null, previous_date: null }, "changed"), "这是该设备最早的一份备份，没有可比较的上一份。");
});

test("backups: the model's comment, or no box at all", () => {
  const p = (change, configured = true) => ({ day: DAY, configured, label: "", briefing: { state: "none" }, config_changes: { a: change } });
  assert.equal(changeComment(p({ state: "none" }), "a"), null);
  assert.equal(changeComment(p({ state: "none" }), "b"), null, "nothing was asked about this device");
  assert.deepEqual(changeComment(p({ state: "done", summary: "放通 VLAN。", changes: [{ what: "放通 VLAN 120", impact: "核对对端。", sections: ["接口"] }] }), "a"), {
    text: "放通 VLAN。",
    items: ["接口：放通 VLAN 120。核对对端。"],
  });
  assert.match(changeComment(p({ state: "failed" }), "a").text, /失败/);
});

test("baseline: by rule, with what was not checked", () => {
  const hit = (rule_id) => ({ rule_id, title: rule_id, category: "", line_nos: [1], lines: ["x"] });
  const data = {
    date: DAY,
    rules: [{ id: "r1" }, { id: "r2" }, { id: "r3" }],
    devices: [
      { device_id: "a", hostname: "A", management_ip: "", vendor: "Huawei", status: "checked", backup_date: DAY, hits: [hit("r2"), hit("r3")] },
      { device_id: "b", hostname: "B", management_ip: "", vendor: "H3C", status: "checked", backup_date: day(-3), hits: [hit("r3")] },
      { device_id: "c", hostname: "C", management_ip: "", vendor: "DPtech", status: "not_covered", backup_date: null, hits: [] },
    ],
    summary: { checked: 2, with_hits: 2, hits: 3, no_backup: 0, not_covered: 1 },
  };
  const assist = { configured: true, label: "", baseline: { state: "done", summary: "先处理 r3。", rules: [{ rule_id: "r3", explanation: "因为。" }] } };
  assert.deepEqual(
    ruleHits(data, assist).map((row) => [row.rule.id, row.hits.map((one) => one.id).join(), row.comment]),
    [["r3", "a,b", "因为。"], ["r2", "a", ""], ["r1", "", ""]],
  );
  assert.equal(baselineText(data), "已检查 2 台，其中 1 台用旧备份，暂不检查 1 台（迪普）");
});

test("collection: a batch log that could not be read is not a night without records", () => {
  const bare = night({ analysis: null, runs: { basic: null, standard: null }, day: { exports: { registration_xlsx: false } }, devices: [card("a", null, null)] });
  const lost = stagesOf(bare, null, NO_AI, "lost");
  assert.deepEqual(lost.slice(0, 2).map((one) => one.state), ["未取到", "未取到"]);
  assert.deepEqual(headOf(bare, null, { log: "lost" }), { title: "昨夜的采集情况未取到", text: "" });
  // What the files do hold stands, with or without the log.
  const half = night({ runs: { basic: night().runs.basic, standard: null } });
  assert.deepEqual(stagesOf(half, null, NO_AI, "lost").slice(0, 2).map((one) => one.state), ["完成，失败 1 台", "未取到"]);
  assert.deepEqual(stagesOf(half, null, NO_AI).slice(0, 2).map((one) => one.state), ["完成，失败 1 台", "没有记录"]);
});

test("collection: while the batch log is read or lost, no sentence says that there was nothing", () => {
  const all = (fleet, log) => {
    const stages = stagesOf(fleet, null, NO_AI, log);
    const rows = deviceRows(fleet, null);
    const head = collectHead({ stages, rows, word: "昨夜", runs: fleet.runs, notStarted: "", log });
    return { head, figure: collectFigure(stages, rows), text: [head.title, head.text, ...stages.slice(0, 2).map((one) => one.state)].join(" ") };
  };
  const bare = night({ analysis: null, runs: { basic: null, standard: null }, devices: [card("a", null, null)] });
  const good = run("02:30:00", "02:31:40", [ok("a")]);
  const basicOnly = night({ runs: { basic: good, standard: null }, devices: [card("a", stats("02:30:00", "02:30:50"), null)] });
  const failedOnly = night({ runs: { basic: night().runs.basic, standard: null } });
  for (const fleet of [bare, basicOnly, failedOnly]) for (const log of ["reading", "lost"]) assert.doesNotMatch(all(fleet, log).text, /没有|全部/);
  assert.equal(all(bare, "reading").text, "正在读取昨夜的采集情况  读取中 读取中");
  assert.equal(all(bare, "lost").text, "昨夜的采集情况未取到  未取到 未取到");
  assert.equal(all(basicOnly, "reading").head.title, "正在读取昨夜的标准巡检情况");
  assert.equal(all(basicOnly, "lost").head.title, "昨夜的标准巡检情况未取到");
  assert.deepEqual(all(basicOnly, "lost").figure, { value: 1, total: 1, label: "基础巡检成功" }, "the title does not say what is counted");
  assert.deepEqual(all(failedOnly, "lost").head, { title: "1 台设备采集失败", text: "" });
  // The log is there and has nothing more to say: then the missing end is a fact.
  assert.deepEqual(all(basicOnly, "").head, { title: "昨夜全部采集成功", text: "没有标准巡检的结束记录。" });
  assert.equal(all(bare, "").head.title, "昨夜没有采集记录");
});

test("collection: a round that was stopped ends when the batch log says", () => {
  const p = batch(DONE.stages[0], stage("standard", "failed", "timeout", "02:32:00", "02:51:30"), stage("report", "blocked"), stage("registration", "blocked"));
  const byHand = stats("09:00:00", "09:00:40");
  const fleet = night({ runs: { basic: night().runs.basic, standard: null }, devices: [card("a", stats("02:30:00", "02:30:50"), stats("02:32:00", "02:32:50")), card("b", null, byHand)] });
  const session = (log) => deviceRows(fleet, log).find((row) => row.card.device_id === "b").sessions.standard;
  assert.deepEqual([session(p).state, session(p).bar], ["none", null]);
  assert.ok(stagesOf(fleet, p, NO_AI)[1].lines.includes("成功 1 台，未采集 1 台"));
  // Nobody knows when it ended: the files stand.
  assert.equal(session(null).state, "ok");
  assert.equal(session(batch(DONE.stages[0], stage("standard", "running", "start_without_exit", "02:32:00"))).state, "ok");
  // It never began: a file is from somebody's hand.
  for (const state of ["missing", "skipped"]) assert.equal(session(batch(DONE.stages[0], stage("standard", state))).state, "none", state);
});

test("collection: sessions stand in the order they started, whatever the devices are numbered", () => {
  const rows = deviceRows(
    night({
      devices: [
        card("dev-01", stats("02:31:20", "02:31:30"), null),
        card("dev-02", null, null),
        card("dev-03", stats("02:30:00", "02:30:20"), null),
        card("dev-04", null, stats("02:32:10", "02:32:20")),
        card("dev-05", stats("02:30:20", "02:31:00"), stats("02:32:00", "02:32:10")),
        card("dev-06", stats("02:30:20", "02:31:00"), null),
      ],
    }),
    null,
  );
  assert.deepEqual(byStart(rows).map((row) => row.card.device_id), ["dev-03", "dev-05", "dev-06", "dev-01", "dev-04", "dev-02"]);
});

test("backups: an address whose change is not there says so and shows no other", () => {
  const dates = [day(-2), day(-1), DAY];
  const line = (id, ...squares) => ({ id, name: id.toUpperCase(), squares });
  const lines = [line("dev-01", "same", "changed", "same"), line("dev-03", "changed-size", "missing", "same")];
  const asked = (raw) => askedChange(raw, lines, dates);
  assert.equal(asked(null), null, "no address, no question");
  assert.deepEqual(asked(`dev-01@${day(-1)}`), { line: lines[0], at: 1 });
  assert.equal(asked(`dev-03@${day(-2)}`).at, 0);
  assert.equal(asked("dev-01@2026-10-01").why, "DEV-01：2026-10-01 不在这 3 夜里。");
  assert.equal(asked(`dev-03@${DAY}`).why, "DEV-03：12月23日配置没有变化。");
  assert.equal(asked(`dev-03@${day(-1)}`).why, "DEV-03：12月22日备份缺失。");
  assert.equal(asked(`dev-99@${DAY}`).why, "备份清单里没有设备 dev-99。");
  for (const raw of ["", "dev-01", "dev-01@yesterday"]) assert.match(asked(raw).why, /^链接不完整/, raw);
});
