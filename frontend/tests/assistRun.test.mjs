import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { accessOf } from "../src/lib/access.ts";
import { AUDIT_LABEL, auditDetail } from "../src/lib/accounts.ts";
import {
  AFTER_CLICK_MS,
  POLL_MS,
  barShown,
  buttonText,
  canPress,
  clockText,
  progressView,
  refetchAfter,
  runView,
  shouldPoll,
  startProblem,
  startSeen,
} from "../src/lib/assistRun.ts";

const run = (over = {}) => ({
  state: "finished",
  started_at: "2026-12-21T13:00:00",
  finished_at: "2026-12-21T13:04:30",
  result: "success",
  reason: "",
  day: "2026-12-21",
  enabled: true,
  can_start: true,
  ...over,
});
const me = (role) => ({ username: "ann", display_name: "小安", role, source: "local", can_ask: false, totp_on: false });

test("the four states read as words and a status colour", () => {
  assert.deepEqual(runView(run()), { label: "成功", tone: "healthy", at: "12-21 13:04" });
  assert.deepEqual(runView(run({ result: "success", reason: "partial" })), { label: "成功（部分）", tone: "healthy", at: "12-21 13:04" });
  assert.deepEqual(runView(run({ result: "skipped", reason: "offline" })), { label: "跳过（模型机离线）", tone: "medium", at: "12-21 13:04" });
  assert.deepEqual(runView(run({ result: "failed", reason: "OSError" })), { label: "失败", tone: "critical", at: "12-21 13:04" });
  assert.equal(runView(run({ result: "failed", reason: "interrupted" })).label, "失败（运行中断）");
  assert.deepEqual(runView(run({ state: "running", finished_at: null, result: null })), { label: "运行中", tone: "info", at: "12-21 13:00" });
  assert.deepEqual(runView(run({ state: "idle", started_at: null, finished_at: null, result: null })), { label: "尚未运行", tone: "notrun", at: "" });
  assert.equal(runView(null).label, "尚未运行");
});

test("a skip says why, and an unknown reason is never shown raw", () => {
  const skipped = (reason) => runView(run({ result: "skipped", reason })).label;
  assert.equal(skipped("batch_not_finished"), "跳过（日批未结束）");
  assert.equal(skipped("pipeline_busy"), "跳过（日批或手动阶段占用）");
  assert.equal(skipped("qa_busy"), "跳过（问答占用模型机）");
  assert.equal(skipped("budget"), "跳过（本轮时间用完）");
  assert.equal(skipped("disabled"), "跳过（未启用）");
  assert.equal(skipped("stopped:no_token"), "跳过（已停止）");
  assert.equal(skipped(""), "跳过");
  assert.equal(skipped("something_new"), "跳过（其他原因）");
});

test("times are the server's own clock, cut to day and minute", () => {
  assert.equal(clockText("2026-12-21T13:05:09"), "12-21 13:05");
  assert.equal(clockText(null), "");
  assert.equal(clockText("garbage"), "");
});

test("the button is pressable only when the server says so and no click is in flight", () => {
  assert.equal(canPress(run(), false), true);
  assert.equal(canPress(run(), true), false);
  assert.equal(canPress(run({ can_start: false }), false), false);
  assert.equal(canPress(run({ state: "running", can_start: false }), false), false);
  assert.equal(canPress(null, false), false);
  assert.equal(buttonText(run(), false), "立即执行");
  assert.equal(buttonText(run(), true), "启动中…");
  assert.equal(buttonText(run({ state: "running", can_start: false }), false), "运行中");
});

test("it polls while running or waiting for a click to show, and not while the tab is hidden", () => {
  assert.equal(shouldPoll(run({ state: "running" }), false, true), true);
  assert.equal(shouldPoll(run(), true, true), true);
  assert.equal(shouldPoll(run(), false, true), false);
  assert.equal(shouldPoll(run({ state: "running" }), true, false), false);
  assert.equal(shouldPoll(null, false, true), false);
  assert.equal(POLL_MS, 5000);
  assert.ok(AFTER_CLICK_MS >= 60_000, "longer than the server's 60-second window");
});

test("a click is seen once the run is on, or a new start time shows (a quick skip ends before the next poll)", () => {
  const before = "2026-12-20T13:00:00";
  assert.equal(startSeen(before, run({ state: "running", started_at: null })), true);
  assert.equal(startSeen(before, run({ started_at: "2026-12-21T13:00:00" })), true);
  assert.equal(startSeen(before, run({ started_at: before })), false);
  assert.equal(startSeen(null, run({ state: "idle", started_at: null })), false);
});

test("a refused click says why, without showing a raw code", () => {
  assert.match(startProblem("offline"), /不在线/);
  assert.match(startProblem("busy"), /已在运行/);
  assert.match(startProblem("forbidden"), /管理员/);
  assert.match(startProblem("start_failed"), /计划任务/);
  assert.equal(startProblem("odd"), "没有成功，请刷新页面后重试。");
  assert.equal(refetchAfter("busy"), true);
  assert.equal(refetchAfter("offline"), false);
});

test("only an administrator with a personal account is offered the button", () => {
  assert.equal(barShown(accessOf("accounts", true, me("admin")).admin, run()), true);
  assert.equal(barShown(accessOf("accounts", true, me("viewer")).admin, run()), false);
  assert.equal(barShown(accessOf("accounts", true, null).admin, null), false);
  // Shared gate code, local start and the cloud demo have no accounts at all.
  for (const mode of ["", "1"]) assert.equal(barShown(accessOf(mode, true, me("admin")).admin, run()), false);
  // Where AI 解读 is not switched on there is nothing to run.
  assert.equal(barShown(true, run({ enabled: false, can_start: false })), false);
  assert.equal(barShown(true, null), true, "until the first answer arrives the bar is shown as waiting");
});

test("the component renders only for administrators, with no inline script or raw HTML", () => {
  const hook = readFileSync(new URL("../src/next/parts/useAssistRun.ts", import.meta.url), "utf8");
  assert.doesNotMatch(hook, /dangerouslySetInnerHTML|innerHTML|eval\(|new Function|<script/);
  const box = readFileSync(new URL("../src/next/pages/overview/AiBox.tsx", import.meta.url), "utf8");
  assert.match(box, /useAssistRun\(access\.admin/);
  assert.doesNotMatch(box, /dangerouslySetInnerHTML|innerHTML|eval\(|new Function|<script/);
});

test("the audit page names the kind and says what became of the press", () => {
  assert.equal(AUDIT_LABEL.assist_run, "手动运行 AI 解读");
  const row = (result) => ({ id: 1, at: 0, kind: "assist_run", actor: "boss", target: "AI-OM-assist", ip: "", detail: { result } });
  assert.equal(auditDetail(row("started")), "已触发");
  assert.equal(auditDetail(row("offline")), "模型机离线，未启动");
  assert.equal(auditDetail(row("busy")), "已在运行，未启动");
  assert.equal(auditDetail(row("denied")), "无权限，被拒绝");
  assert.equal(auditDetail(row("new_word")), "结果未知");
});

test("progressView summarises only active runs with a positive queue total", () => {
  assert.equal(progressView(null), null);
  assert.equal(progressView(run({ state: "finished", progress: { processed: 1, total: 2, done: 1, failed: 0, retried: 0 } })), null);
  assert.equal(progressView(run({ state: "running", progress: { processed: 0, total: 0, done: 0, failed: 0, retried: 0 } })), null);
  assert.deepEqual(
    progressView(run({ state: "running", progress: { processed: 0, total: 10, done: 0, failed: 0, retried: 0 } })),
    { processed: 0, total: 10, percent: 0, ratio: "0 / 10", detail: "逐条处理中" },
  );
  assert.deepEqual(
    progressView(run({ state: "running", progress: { processed: 23, total: 29, done: 18, failed: 1, retried: 4 } })),
    { processed: 23, total: 29, percent: 79, ratio: "23 / 29", detail: "完成 18 · 重试 4 · 失败 1" },
  );
  assert.equal(
    progressView(run({ state: "running", progress: { processed: 5, total: 4, done: 4, failed: 0, retried: 0 } })).ratio,
    "4 / 4",
  );
});
