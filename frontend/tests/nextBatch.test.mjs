import assert from "node:assert/strict";
import test from "node:test";
import { batchNotice, batchOpen, needsBatch, newestNight, nothingToWaitFor } from "../src/next/lib/batch.ts";

const TODAY = "2026-12-23";
const BEFORE = "2026-12-22";
const stage = (name, state, extra = {}) => ({
  stage: name, due: "02:30", state, reason: "", started_at: null, finished_at: null, exit_code: null,
  skip_count: 0, last_skip_at: null, lock_wait_s: null, wait_started_at: null, ...extra,
});
const batch = (basic, standard, report, registration, open = false) => ({
  day: TODAY, now: `${TODAY}T03:00:00`, runbook: "", total: 4, available: true, reason: null, level: "ok", complete_count: 0,
  stages: [basic, standard, report, registration],
  nightly: { started_at: `${TODAY}T02:30:00`, ended_at: null, open },
});
const day = (date, has_analysis, data_present = true) => ({ date, has_analysis, data_present });

const DONE = batch(stage("basic", "complete"), stage("standard", "complete"), stage("report", "complete"), stage("registration", "complete"));
const RUNNING = batch(
  stage("basic", "complete"),
  stage("standard", "running", { started_at: `${TODAY}T02:34:09` }),
  stage("report", "pending"),
  stage("registration", "pending"),
  true,
);
const FAILED = batch(
  stage("basic", "complete"),
  stage("standard", "complete"),
  stage("report", "failed", { finished_at: `${TODAY}T02:41:12`, exit_code: 1 }),
  stage("registration", "blocked"),
);
const NIGHTS = [day(BEFORE, true), day(TODAY, false)];
const opensOn = (p, nights = NIGHTS) => newestNight(nights, TODAY, nothingToWaitFor(p, TODAY));

test("collected, finished and no report: the page opens on last night", () => {
  assert.equal(needsBatch(NIGHTS, TODAY), true);
  assert.equal(opensOn(FAILED), TODAY);
  assert.equal(batchOpen(FAILED, TODAY), false);
  const notice = batchNotice(FAILED, TODAY, TODAY);
  assert.equal(notice.tone, "bad");
  assert.match(notice.text, /^拂晓简报 02:41:12 失败/);
});

test("the batch is still at work: the page stays on the night before and says so", () => {
  assert.equal(opensOn(RUNNING), BEFORE);
  assert.equal(batchOpen(RUNNING, TODAY), true);
  assert.deepEqual(batchNotice(RUNNING, BEFORE, BEFORE), {
    tone: "go",
    text: "今夜日批进行中：标准巡检运行中，02:34:09 开始。当前显示 12月22日。",
  });
  assert.equal(batchNotice(RUNNING, TODAY, BEFORE).text, "今夜日批进行中：标准巡检运行中，02:34:09 开始。");
});

test("a batch log that cannot be read never hides last night", () => {
  assert.equal(opensOn(null), TODAY);
  assert.equal(opensOn({ ...DONE, available: false, stages: [] }), TODAY);
});

test("with a report the batch state is not asked for", () => {
  const nights = [day(BEFORE, true), day(TODAY, true)];
  assert.equal(needsBatch(nights, TODAY), false);
  assert.equal(opensOn(RUNNING, nights), TODAY);
  assert.equal(batchNotice(DONE, TODAY, TODAY), null);
});

test("an older night without a report is a finished night; empty nights are not", () => {
  assert.equal(newestNight([day("2026-12-21", true), day(BEFORE, false)], TODAY, false), BEFORE);
  assert.equal(newestNight([day(BEFORE, true), day(TODAY, false, false)], TODAY, true), BEFORE);
  assert.equal(newestNight([], TODAY, true), null);
});

test("tonight's state is not shown on older nights", () => {
  assert.equal(batchNotice(FAILED, "2026-12-01", TODAY), null);
  assert.equal(batchNotice(RUNNING, "2026-12-01", BEFORE), null);
});

test("a stage that never started says when it was due", () => {
  const p = batch(stage("basic", "missing", { reason: "not_run" }), stage("standard", "blocked"), stage("report", "blocked"), stage("registration", "blocked"));
  assert.equal(batchNotice(p, BEFORE, BEFORE).text, "基础巡检未运行，过点未启动，应在 02:30 启动。当前显示 12月22日。");
});
